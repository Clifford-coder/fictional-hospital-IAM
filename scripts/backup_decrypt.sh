#!/usr/bin/env bash
# Part 2, Phase 5: decrypt a backup file with the private key (GnuPG inside the pinned image).
# Run from the repository root:  bash scripts/backup_decrypt.sh backups/keycloak-STAMP.dump.gpg OUT.dump
# The output is a plaintext PostgreSQL dump containing password hashes and authenticator
# secrets. Key location: $BACKUP_KEY_DIR (default ~/.hospital-iam-backup).
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
IN="${1:-}"; OUT="${2:-}"
KEY="${BACKUP_KEY_DIR:-$HOME/.hospital-iam-backup}/backup-private.key"
if [ -z "$IN" ] || [ -z "$OUT" ]; then echo "usage: bash scripts/backup_decrypt.sh BACKUP.dump.gpg OUT.dump"; exit 1; fi
[ -f "$IN" ] || { echo "$IN not found."; exit 1; }
[ -f "$KEY" ] || { echo "Private key $KEY not found (scripts/backup_keygen.sh creates it)."; exit 1; }
umask 077
if ! docker run --rm -i -v "$KEY:/keys/private.key:ro" --entrypoint bash "$POSTGRES_IMAGE" -c '
      set -e
      export GNUPGHOME=$(mktemp -d); chmod 700 "$GNUPGHOME"
      gpg --batch --quiet --import /keys/private.key
      gpg --batch --quiet --decrypt' < "$IN" > "$OUT"; then
  rm -f "${OUT:?}"; echo "Decryption failed (wrong key for this file, or the file is damaged)."; exit 1
fi
# A custom-format dump starts with the letters PGDMP.
if [ "$(head -c 5 "$OUT")" != "PGDMP" ]; then rm -f "${OUT:?}"; echo "The decrypted file is not a PostgreSQL custom-format dump."; exit 1; fi
echo "Decrypted to $OUT ($(wc -c < "$OUT" | tr -d ' ') bytes)."
