#!/usr/bin/env bash
# Part 2, Phase 5: restore the identity database from an encrypted backup.
# Run from the repository root:
#     bash scripts/restore_db.sh backups/keycloak-STAMP.dump.gpg [--rebuild-volume] [--yes]
#
# What it does, in order (each step prints its time, in UTC):
#   1. decrypts the backup with the private key into a private temporary folder
#   2. stops Keycloak (scales the Deployment to zero) so nothing writes during the restore
#   3. empties the database
#        default            DROP DATABASE keycloak, then CREATE DATABASE keycloak OWNER keycloak.
#                           Restoring into a freshly created database is the only way to be sure
#                           nothing from the newer schema survives, which a rollback needs.
#        --rebuild-volume   deletes the PostgreSQL StatefulSet and its volume, then recreates
#                           both from k8s/base/postgres.yaml: the "database server lost" case.
#   4. loads the dump with pg_restore (one transaction: it applies completely or not at all)
#   5. starts Keycloak again from the repository's manifests (the image the repository says) and
#      waits until it is ready
# Everything written to the database after the backup is lost. --yes skips the confirmation.
# The decrypted dump exists only in a temporary folder and in the PostgreSQL pod's /tmp; both
# are removed at the end. Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
kc() { kubectl --context "$CTX" "$@"; }

FILE=""; REBUILD=0; YES=0
for a in "$@"; do
  case "$a" in
    --rebuild-volume) REBUILD=1;;
    --yes) YES=1;;
    -*) echo "unknown option $a"; exit 1;;
    *) FILE="$a";;
  esac
done
if [ -z "$FILE" ]; then echo "usage: bash scripts/restore_db.sh BACKUP.dump.gpg [--rebuild-volume] [--yes]"; exit 1; fi
[ -f "$FILE" ] || { echo "$FILE not found."; exit 1; }
if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi

stamp() { date -u +%H:%M:%S; }
say() { printf '[%s] %s\n' "$(stamp)" "$1"; }
sha256_local() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'; else sha256sum "$1" | awk '{print $1}'; fi; }

# The image Keycloak will run afterwards is the one in the repository; say so, and compare it.
manifest_image=$(grep -E '^[[:space:]]+image:' k8s/base/keycloak.yaml | awk '{print $2}' | grep -v '^postgres:')
say "Keycloak will start with the image in k8s/base/keycloak.yaml: $manifest_image"
if [ "$manifest_image" != "$KEYCLOAK_LOCAL_IMAGE" ]; then
  echo "WARNING: versions.env says KEYCLOAK_LOCAL_IMAGE=$KEYCLOAK_LOCAL_IMAGE. The two should agree."
fi

if [ -f "$FILE.sha256" ]; then
  want=$(awk '{print $1}' "$FILE.sha256")
  if [ "$want" != "$(sha256_local "$FILE")" ]; then echo "The SHA-256 of $FILE does not match $FILE.sha256. Not restoring from a damaged file."; exit 1; fi
  say "SHA-256 of the backup file matches the recorded value."
fi

if [ "$YES" -ne 1 ]; then
  echo
  echo "This REPLACES the contents of the Keycloak database in namespace $NS with $(basename "$FILE")."
  [ "$REBUILD" -eq 1 ] && echo "The PostgreSQL StatefulSet and its volume will be deleted and created again."
  echo "Anything written after the backup was taken (new users, changes, sign-ins) is lost, and"
  echo "Keycloak is stopped until the restore is finished."
  printf 'Type RESTORE to continue: '
  read -r answer
  [ "$answer" = "RESTORE" ] || { echo "Cancelled."; exit 1; }
fi

TMP=$(mktemp -d) || exit 1
chmod 700 "$TMP"
cleanup() {
  rm -rf "${TMP:?}"
  kc -n "$NS" exec postgres-0 -c postgres -- rm -f /tmp/restore.dump >/dev/null 2>&1
}
trap cleanup EXIT

T_START=$(date +%s)
say "Decrypting the backup."
bash scripts/backup_decrypt.sh "$FILE" "$TMP/restore.dump" || exit 1

say "Stopping Keycloak."
T_DOWN=$(date +%s)
kc -n "$NS" scale deploy/keycloak --replicas=0 >/dev/null || exit 1
for _ in $(seq 1 60); do
  [ -z "$(kc -n "$NS" get pods -l app.kubernetes.io/name=keycloak -o name 2>/dev/null)" ] && break
  sleep 3
done
if [ -n "$(kc -n "$NS" get pods -l app.kubernetes.io/name=keycloak -o name 2>/dev/null)" ]; then echo "Keycloak did not stop."; exit 1; fi

if [ "$REBUILD" -eq 1 ]; then
  say "Deleting the PostgreSQL StatefulSet and its volume."
  kc -n "$NS" delete statefulset postgres --cascade=foreground --wait=true >/dev/null || exit 1
  kc -n "$NS" delete pvc data-postgres-0 --wait=true >/dev/null || exit 1
  say "Creating PostgreSQL again from k8s/base/postgres.yaml (empty volume, the init script creates the role and database)."
  kc -n "$NS" apply -f k8s/base/postgres.yaml >/dev/null || exit 1
  kc -n "$NS" rollout status statefulset/postgres --timeout=300s >/dev/null || { echo "PostgreSQL did not become ready."; exit 1; }
else
  say "Dropping and recreating the keycloak database."
  kc -n "$NS" exec postgres-0 -c postgres -- psql -U postgres -d postgres -v ON_ERROR_STOP=1 \
     -c "DROP DATABASE IF EXISTS keycloak WITH (FORCE)" \
     -c "CREATE DATABASE keycloak OWNER keycloak" >/dev/null || { echo "Could not recreate the database."; exit 1; }
fi

say "Copying the dump into the PostgreSQL pod."
kc -n "$NS" exec -i postgres-0 -c postgres -- sh -c 'umask 077; cat > /tmp/restore.dump' < "$TMP/restore.dump" || exit 1
say "Running pg_restore (single transaction)."
if ! kc -n "$NS" exec postgres-0 -c postgres -- pg_restore --no-owner --exit-on-error --single-transaction \
       --username keycloak --dbname keycloak /tmp/restore.dump; then
  echo "pg_restore failed. The database is empty and Keycloak is stopped. Fix the cause and run this script again."
  exit 1
fi
users=$(kc -n "$NS" exec postgres-0 -c postgres -- psql -U keycloak -d keycloak -Atc "select count(*) from user_entity" 2>/dev/null)
say "Restore finished: $users user row(s) in the database (including service accounts and the administrator)."
T_DB=$(date +%s)

say "Starting Keycloak from the repository's manifests (kubectl apply -k k8s/base)."
# Not the Keycloak file on its own: the password blocklist ConfigMap it mounts has a hash in its
# name that only kustomize adds, so the file alone points at a ConfigMap that does not exist.
kc -n "$NS" apply -k k8s/base >/dev/null || exit 1
if ! kc -n "$NS" rollout status deployment/keycloak --timeout=420s >/dev/null; then
  echo "Keycloak did not become ready: kubectl -n $NS logs deploy/keycloak"; exit 1
fi
T_END=$(date +%s)
say "Keycloak is ready."
echo
echo "Elapsed times (seconds):"
echo "  decrypting and preparing   $((T_DOWN - T_START))"
echo "  Keycloak stopped -> database restored   $((T_DB - T_DOWN))"
echo "  database restored -> Keycloak ready     $((T_END - T_DB))"
echo "  Keycloak out of service in total        $((T_END - T_DOWN))"
echo "  whole script                            $((T_END - T_START))"
