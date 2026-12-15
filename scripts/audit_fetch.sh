#!/usr/bin/env bash
# Part 2, Phase 6: list the audit archive on the cluster, or copy it to this computer.
# Run from the repository root:
#     bash scripts/audit_fetch.sh --list              the days on the volume, with file counts and sizes
#     bash scripts/audit_fetch.sh [DIR]               copy the whole archive to DIR (default ./audit-archive/)
# Every copied file is checked against the SHA-256 recorded next to it when it was written.
# ./audit-archive/ is git-ignored; its content is log data and is not to be committed.
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
READER=audit-reader
kc() { kubectl --context "$CTX" "$@"; }

if ! kc -n "$NS" get pvc audit-archive >/dev/null 2>&1; then echo "PVC audit-archive does not exist. Apply k8s/base first."; exit 1; fi
down() { kc -n "$NS" delete pod "$READER" --ignore-not-found --wait=false >/dev/null 2>&1; }
trap down EXIT
kc -n "$NS" delete pod "$READER" --ignore-not-found --wait=true >/dev/null 2>&1
kc -n "$NS" apply -f - >/dev/null <<YAML || exit 1
apiVersion: v1
kind: Pod
metadata:
  name: $READER
  namespace: $NS
  labels:
    app.kubernetes.io/name: $READER
    app.kubernetes.io/part-of: hospital-iam
spec:
  automountServiceAccountToken: false
  restartPolicy: Never
  terminationGracePeriodSeconds: 0
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    runAsGroup: 10001
    fsGroup: 10001
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: reader
      image: $POSTGRES_IMAGE
      imagePullPolicy: IfNotPresent
      command: ["sleep", "900"]
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities:
          drop: ["ALL"]
      resources:
        requests: {cpu: 10m, memory: 16Mi}
        limits: {cpu: 200m, memory: 128Mi}
      volumeMounts:
        - name: archive
          mountPath: /archive
          readOnly: true
  volumes:
    - name: archive
      persistentVolumeClaim:
        claimName: audit-archive
        readOnly: true
YAML
if ! kc -n "$NS" wait --for=condition=Ready "pod/$READER" --timeout=120s >/dev/null 2>&1; then echo "The reader pod did not start: kubectl describe pod/$READER -n $NS"; exit 1; fi
reader() { kc -n "$NS" exec "$READER" -c reader -- "$@"; }

if [ "${1:-}" = "--list" ]; then
  reader sh -c 'cd /archive && for d in $(ls -1d 20*-*-* 2>/dev/null | sort); do printf "%s  %s file(s)  %s bytes\n" "$d" "$(ls -1 "$d"/*.jsonl.gz 2>/dev/null | wc -l)" "$(cat "$d"/*.jsonl.gz 2>/dev/null | wc -c)"; done; if [ -f state.json ]; then echo; echo "last export: $(grep last_run state.json)"; fi'
  exit 0
fi
dest="${1:-audit-archive}"
mkdir -p "$dest" && chmod 700 "$dest"
if ! reader tar cf - -C /archive . | tar xf - -C "$dest"; then echo "Copy failed."; exit 1; fi
sha() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'; else sha256sum "$1" | awk '{print $1}'; fi; }
files=0; bad=0
for s in "$dest"/20*/*.sha256; do
  [ -f "$s" ] || continue
  f=${s%.sha256}
  want=$(awk '{print $1}' "$s"); have=$(sha "$f")
  files=$((files+1))
  if [ "$want" != "$have" ]; then echo "SHA-256 mismatch: $f"; bad=$((bad+1)); fi
done
if [ "$bad" -eq 0 ]; then echo "Copied the archive to $dest/ ($files file(s)); every SHA-256 matches the value recorded when the file was written."; else echo "$bad file(s) do not match their recorded SHA-256. Do not use this copy."; exit 1; fi
