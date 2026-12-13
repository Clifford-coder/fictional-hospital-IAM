#!/usr/bin/env bash
# Part 2, Phase 5: list the backups on the backup volume, or copy one to this computer.
# Run from the repository root:
#     bash scripts/backup_fetch.sh --list             list the files on the volume
#     bash scripts/backup_fetch.sh                    copy the newest backup to ./backups/
#     bash scripts/backup_fetch.sh NAME [DIR]         copy NAME (a file name from --list) to DIR
# The copy is encrypted (it is the same file that is on the volume) and is checked against the
# SHA-256 value the backup Job recorded. ./backups/ is git-ignored. Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
. ./scripts/backup_lib.sh

if ! kubectl --context "$CTX" -n "$NS" get pvc backup-data >/dev/null 2>&1; then echo "PVC backup-data does not exist. Apply k8s/base first."; exit 1; fi
trap reader_down EXIT
if ! reader_up; then echo "The reader pod did not start: kubectl describe pod/$READER -n $NS"; exit 1; fi

files=$(reader sh -c 'cd /backup && ls -1 keycloak-*.dump.gpg 2>/dev/null | sort')
if [ "${1:-}" = "--list" ]; then
  if [ -z "$files" ]; then echo "(no backups on the volume)"; exit 0; fi
  reader sh -c 'cd /backup && ls -l keycloak-*.dump.gpg' 2>&1 | awk '{print $5, $9}' | sed 's/^/  /'
  exit 0
fi
[ -n "$files" ] || { echo "There are no backups on the volume."; exit 1; }
name="${1:-$(printf '%s\n' "$files" | tail -1)}"
dest="${2:-backups}"
printf '%s\n' "$files" | grep -qx "$name" || { echo "No backup named $name. Use --list."; exit 1; }
mkdir -p "$dest" && chmod 700 "$dest"
if ! reader cat "/backup/$name" > "${dest:?}/${name:?}"; then echo "Copy failed."; rm -f "${dest:?}/${name:?}"; exit 1; fi
reader cat "/backup/$name.sha256" > "${dest:?}/${name:?}.sha256" 2>/dev/null
want=$(awk '{print $1}' "$dest/$name.sha256")
have=$(sha256_local "$dest/$name")
if [ -n "$want" ] && [ "$want" = "$have" ]; then
  echo "Copied $dest/$name ($(wc -c < "$dest/$name" | tr -d ' ') bytes); SHA-256 matches the value recorded at backup time."
else
  echo "SHA-256 mismatch for $dest/$name (recorded ${want:-none}, copy $have). Do not use this copy."; exit 1
fi
