#!/usr/bin/env bash
# Part 2, Phase 5: check the backup system and the Keycloak version in the cluster.
# Run from the repository root:  bash scripts/verify_phase5.sh
# Read-only apart from two short-lived helpers: a pod that mounts the backup volume read-only
# (removed at the end) and, when the private key is present, a decrypted copy of the newest
# backup that is deleted before the script ends. Nothing is restarted or changed.
# Exit status 1 if any check FAILs (WARNs do not fail it). Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ] || [ ! -f .env ]; then echo "versions.env and .env must both exist in the repository root."; exit 1; fi
set -a; . ./versions.env; . ./.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
FAILS=0; WARNS=0
ok()   { printf '[ OK ] %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; WARNS=$((WARNS+1)); }
fail() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
kc()   { kubectl --context "$CTX" "$@"; }
. ./scripts/backup_lib.sh
TMP=$(mktemp -d); chmod 700 "$TMP"
cleanup() { reader_down; rm -rf "${TMP:?}"; }
trap cleanup EXIT

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi

echo "== Manifests and pinned versions"
bi=$(grep -E '^[[:space:]]+image:' k8s/base/backup.yaml | awk '{print $2}')
if [ "$bi" = "$POSTGRES_IMAGE" ]; then ok "backup.yaml runs the same PostgreSQL image as the server (POSTGRES_IMAGE, pinned by digest)"; else fail "backup.yaml image '$bi' differs from POSTGRES_IMAGE '$POSTGRES_IMAGE'"; fi
mk=$(grep -E '^[[:space:]]+image:' k8s/base/keycloak.yaml | awk '{print $2}' | grep -v '^postgres:')
if [ "$mk" = "$KEYCLOAK_LOCAL_IMAGE" ]; then ok "keycloak.yaml uses KEYCLOAK_LOCAL_IMAGE ($mk)"; else fail "keycloak.yaml image '$mk' differs from KEYCLOAK_LOCAL_IMAGE '$KEYCLOAK_LOCAL_IMAGE'"; fi
df=$(grep -E '^ARG KEYCLOAK_IMAGE=' keycloak/Dockerfile | head -1 | sed 's/^ARG KEYCLOAK_IMAGE=//')
if [ "$df" = "$KEYCLOAK_IMAGE" ]; then ok "the Dockerfile default base image equals KEYCLOAK_IMAGE ($KEYCLOAK_VERSION)"; else warn "the Dockerfile default base image differs from KEYCLOAK_IMAGE (scripts/set_keycloak_version.sh aligns them)"; fi
case "$KEYCLOAK_IMAGE" in *":$KEYCLOAK_VERSION@sha256:"*) ok "KEYCLOAK_IMAGE is pinned by digest and matches KEYCLOAK_VERSION";; *) fail "KEYCLOAK_IMAGE does not match KEYCLOAK_VERSION $KEYCLOAK_VERSION";; esac
warnings=$(kc apply --dry-run=server -f k8s/base/backup.yaml -f k8s/base/networkpolicies.yaml 2>&1 | grep -c 'would violate')
if [ "$warnings" = "0" ]; then ok "the backup Job meets the 'restricted' Pod Security level (no admission warnings)"; else fail "the API server warns that the backup Job misses the 'restricted' level"; fi

echo "== Backup objects"
cj=$(kc -n "$NS" get cronjob postgres-backup -o jsonpath='{.spec.schedule} {.spec.concurrencyPolicy} {.spec.suspend}' 2>/dev/null)
if [ "$cj" = "30 2 * * * Forbid false" ]; then ok "CronJob postgres-backup: 02:30 UTC daily, concurrencyPolicy Forbid, not suspended"; else fail "CronJob postgres-backup reads '${cj:-not found}'"; fi
am=$(kc -n "$NS" get serviceaccount postgres-backup -o jsonpath='{.automountServiceAccountToken}' 2>/dev/null)
if [ "$am" = "false" ]; then ok "ServiceAccount postgres-backup mounts no API token"; else fail "ServiceAccount postgres-backup automountServiceAccountToken reads '${am:-not found}'"; fi
pvc=$(kc -n "$NS" get pvc backup-data -o jsonpath='{.status.phase} {.spec.resources.requests.storage}' 2>/dev/null)
if [ "$pvc" = "Bound 2Gi" ]; then ok "volume claim backup-data is Bound, 2Gi (separate from data-postgres-0)"; else fail "volume claim backup-data reads '${pvc:-not found}' (expected: Bound 2Gi; it binds when the first backup runs)"; fi
pub=$(kc -n "$NS" get secret backup-gpg-public -o jsonpath='{.data.public\.asc}' 2>/dev/null | python3 -c 'import sys, base64; sys.stdout.write(base64.b64decode(sys.stdin.read()).decode("utf-8", "replace"))' 2>/dev/null)
if printf '%s' "$pub" | grep -q 'BEGIN PGP PUBLIC KEY BLOCK'; then ok "Secret backup-gpg-public holds a public key"; else fail "Secret backup-gpg-public is missing or holds no public key (scripts/backup_keygen.sh)"; fi
if printf '%s' "$pub" | grep -q 'PRIVATE KEY'; then fail "Secret backup-gpg-public contains PRIVATE key material"; else ok "no private key is stored in the cluster"; fi
if kc -n "$NS" get networkpolicy allow-postgres-from-backup >/dev/null 2>&1; then ok "NetworkPolicy allow-postgres-from-backup exists"; else fail "NetworkPolicy allow-postgres-from-backup is missing"; fi

echo "== Backups on the volume"
if ! reader_up; then
  fail "the reader pod did not start (kubectl describe pod/$READER -n $NS)"
else
  files=$(reader sh -c 'cd /backup && ls -1 keycloak-*.dump.gpg 2>/dev/null | sort')
  count=$(printf '%s' "$files" | grep -c .)
  if [ "$count" -ge 1 ]; then ok "$count backup file(s) on the volume"; else fail "no backup on the volume: run bash scripts/backup_now.sh"; fi
  if [ "$count" -ge 1 ]; then
    newest=$(printf '%s\n' "$files" | tail -1)
    age=$(python3 - "$newest" <<'PY'
import sys, time, calendar
stamp = sys.argv[1].split("-")[1].split(".")[0]
t = calendar.timegm(time.strptime(stamp, "%Y%m%dT%H%M%SZ"))
print(int((time.time() - t) // 3600))
PY
)
    if [ "${age:-999}" -le 36 ]; then ok "the newest backup ($newest) is $age hour(s) old"; else warn "the newest backup ($newest) is ${age} hours old; a nightly schedule should keep it under 26"; fi
    magic=$(reader sh -c "head -c 5 /backup/$newest" 2>/dev/null)
    if [ "$magic" = "PGDMP" ]; then fail "the newest backup is NOT encrypted (it starts with the PostgreSQL dump signature)"; else ok "the newest backup is encrypted (no PostgreSQL dump signature)"; fi
    if reader sh -c "cd /backup && sha256sum -c $newest.sha256" >/dev/null 2>&1; then ok "its SHA-256 matches the recorded value"; else fail "its SHA-256 does not match $newest.sha256"; fi
    mode=$(reader sh -c "stat -c %a /backup/$newest" 2>/dev/null)
    if [ "$mode" = "600" ]; then ok "the file is readable by its owner only (mode 600)"; else warn "the file mode is ${mode:-unknown}, expected 600"; fi

    echo "== Restorability of the newest backup (decrypted on this computer, never in the cluster)"
    KEY="${BACKUP_KEY_DIR:-$HOME/.hospital-iam-backup}/backup-private.key"
    if [ ! -f "$KEY" ]; then
      warn "the private key $KEY is not on this computer: decryption was not tested"
    elif bash scripts/backup_fetch.sh "$newest" "$TMP" >/dev/null 2>&1 && bash scripts/backup_decrypt.sh "$TMP/$newest" "$TMP/check.dump" >/dev/null 2>&1; then
      ok "the newest backup decrypts with the private key and is a PostgreSQL archive"
      tables=$(docker run --rm -i --entrypoint pg_restore "$POSTGRES_IMAGE" --list < "$TMP/check.dump" 2>/dev/null | grep -c 'TABLE DATA')
      if [ "${tables:-0}" -gt 50 ]; then ok "pg_restore reads the archive: $tables tables with data"; else fail "pg_restore found only ${tables:-0} tables with data in the archive"; fi
    else
      fail "the newest backup could not be copied and decrypted (see scripts/backup_fetch.sh and scripts/backup_decrypt.sh)"
    fi
  fi
fi
reader_down

echo "== Keycloak version"
live=$(kc -n "$NS" get deployment keycloak -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null)
if [ "$live" = "$KEYCLOAK_LOCAL_IMAGE" ]; then ok "the running Deployment uses $live"; else fail "the running Deployment uses '${live:-none}', versions.env says $KEYCLOAK_LOCAL_IMAGE"; fi
if kc -n "$NS" logs deploy/keycloak --tail=-1 2>/dev/null | grep -q "Keycloak $KEYCLOAK_VERSION on JVM"; then ok "the server log reports Keycloak $KEYCLOAK_VERSION"; else fail "the server log does not report Keycloak $KEYCLOAK_VERSION"; fi
dbv=$(kc -n "$NS" exec postgres-0 -c postgres -- psql -U keycloak -d keycloak -Atc "select version from migration_model order by update_time desc limit 1" 2>/dev/null)
if [ "$dbv" = "$KEYCLOAK_VERSION" ]; then ok "the database schema has been migrated to $dbv"; else fail "the database reports migration version '${dbv:-none}', expected $KEYCLOAK_VERSION"; fi
ready=$(kc -n "$NS" get deployment keycloak -o jsonpath='{.status.readyReplicas}/{.spec.replicas}' 2>/dev/null)
if [ "$ready" = "1/1" ]; then ok "Deployment keycloak is ready (1/1)"; else fail "Deployment keycloak reads '${ready:-not found}'"; fi

echo
echo "$FAILS failure(s), $WARNS warning(s)."
[ "$FAILS" -eq 0 ]
