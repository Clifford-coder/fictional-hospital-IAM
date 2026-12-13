#!/usr/bin/env bash
# Part 2, Phase 5: create the key pair that protects the database backups, and give the
# cluster the PUBLIC half.
# Run from the repository root:  bash scripts/backup_keygen.sh
#
# The backup Job encrypts every dump to the public key (Secret backup-gpg-public). The private
# key stays outside the cluster, in $BACKUP_KEY_DIR (default ~/.hospital-iam-backup), so
# nothing running in the namespace can read a backup. It is needed only to restore.
#   backup-private.key   the private key (mode 600): whoever holds it can read every backup
#   backup-public.asc    the public key (not secret)
# Safe to re-run: an existing key pair is kept and only the Secret is refreshed. --force
# makes a new pair (backups made with the old one stay readable only with the old private key).
# GnuPG runs inside the pinned PostgreSQL image, the same one that makes the backups, so no
# tool needs to be installed on the workstation beyond Docker. Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"
NS="${NAMESPACE}"
KEY_DIR="${BACKUP_KEY_DIR:-$HOME/.hospital-iam-backup}"
PRIV="$KEY_DIR/backup-private.key"
PUB="$KEY_DIR/backup-public.asc"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

if ! docker info >/dev/null 2>&1; then echo "The Docker daemon is not running."; exit 1; fi
if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi

mkdir -p "$KEY_DIR" && chmod 700 "$KEY_DIR" || exit 1

if [ -f "$PRIV" ] && [ -f "$PUB" ] && [ "$FORCE" -eq 0 ]; then
  echo "A key pair already exists in $KEY_DIR; keeping it."
else
  if [ -f "$PRIV" ] && [ "$FORCE" -eq 1 ]; then
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    mv "$PRIV" "$PRIV.$stamp" && mv "$PUB" "$PUB.$stamp"
    echo "The old key pair was renamed to *.$stamp. Keep it: it is the only way to read older backups."
  fi
  echo "Generating a 4096-bit RSA key pair inside $POSTGRES_IMAGE ..."
  docker run --rm -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" -v "$KEY_DIR:/out" \
      --entrypoint bash "$POSTGRES_IMAGE" -c '
    set -euo pipefail
    # The tools the backup Job needs must exist in this image; find out now, not at 02:30.
    for t in gpg pg_dump pg_restore sha256sum awk find sort head mktemp stat grep; do
      command -v "$t" >/dev/null || { echo "The image has no $t."; exit 1; }
    done
    export GNUPGHOME=$(mktemp -d); chmod 700 "$GNUPGHOME"
    gpg --batch --quiet --pinentry-mode loopback --passphrase "" \
        --quick-generate-key "Hospital IAM backup <backup@hospital.test>" rsa4096 encrypt never
    fpr=$(gpg --batch --with-colons --list-keys | awk -F: "\$1 == \"fpr\" {print \$10; exit}")
    gpg --batch --armor --export "$fpr" > /out/backup-public.asc
    gpg --batch --pinentry-mode loopback --passphrase "" --armor --export-secret-keys "$fpr" > /out/backup-private.key
    chmod 600 /out/backup-private.key; chmod 644 /out/backup-public.asc
    chown "$HOST_UID:$HOST_GID" /out/backup-private.key /out/backup-public.asc
    echo "fingerprint: $fpr"
  ' || { echo "Key generation failed."; exit 1; }
fi

# Refuse to publish anything that is not a public key.
if grep -q 'PRIVATE KEY' "$PUB"; then echo "$PUB contains private key material; not sending it to the cluster."; exit 1; fi
if ! grep -q 'BEGIN PGP PUBLIC KEY BLOCK' "$PUB"; then echo "$PUB is not a public key."; exit 1; fi

if kubectl --context "$CTX" -n "$NS" create secret generic backup-gpg-public \
     --from-file=public.asc="$PUB" --dry-run=client -o yaml \
   | kubectl --context "$CTX" -n "$NS" apply -f - >/dev/null; then
  echo "secret/backup-gpg-public updated in namespace $NS (public key only)."
else
  echo "Could not create the Secret."; exit 1
fi
echo "Private key: $PRIV  (mode 600; keep a copy somewhere that is not this computer)"
