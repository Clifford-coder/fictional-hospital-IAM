# Sourced by the backup scripts (not run). Provides a short-lived pod that mounts the backup
# volume read-only, so backups can be listed and copied out. The pod is removed when the
# calling script ends.
#   reader_up    start the pod and wait for it
#   reader_down  remove it
#   reader       run a command in it:  reader ls -1 /backup
# Needs CTX, NS and POSTGRES_IMAGE (from versions.env) to be set by the caller.

READER=backup-reader

reader_up() {
  kubectl --context "$CTX" -n "$NS" delete pod "$READER" --ignore-not-found --wait=true >/dev/null 2>&1
  kubectl --context "$CTX" -n "$NS" apply -f - >/dev/null <<YAML || return 1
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
    runAsUser: 999
    runAsGroup: 999
    fsGroup: 999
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
        - name: backup
          mountPath: /backup
          readOnly: true
  volumes:
    - name: backup
      persistentVolumeClaim:
        claimName: backup-data
        readOnly: true
YAML
  kubectl --context "$CTX" -n "$NS" wait --for=condition=Ready "pod/$READER" --timeout=120s >/dev/null 2>&1
}

reader_down() {
  kubectl --context "$CTX" -n "$NS" delete pod "$READER" --ignore-not-found --wait=false >/dev/null 2>&1
}

reader() {
  kubectl --context "$CTX" -n "$NS" exec "$READER" -c reader -- "$@"
}

# sha256 of a local file, on macOS or Linux
sha256_local() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'; else sha256sum "$1" | awk '{print $1}'; fi
}
