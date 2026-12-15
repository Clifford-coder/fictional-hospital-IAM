#!/usr/bin/env bash
# Part 2, Phase 6: pull an image and record its digest in versions.env.
# Run from the repository root:
#     bash scripts/pin_image.sh TRIVY_IMAGE aquasec/trivy:0.69.3
# VARIABLE must already be a line  VARIABLE=...  in versions.env. The line is rewritten to
# VARIABLE=<image>@sha256:<digest>, where the digest is the one Docker reports after the pull: what the
# registry served for that tag at this moment. From then on the digest, not the tag, decides what runs.
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ $# -ne 2 ]; then echo "Usage: bash scripts/pin_image.sh VARIABLE repository:tag"; exit 1; fi
VAR="$1"; IMG="$2"
case "$VAR" in *[!A-Z0-9_]*|"") echo "VARIABLE must be upper-case letters, digits and underscores."; exit 1;; esac
case "$IMG" in *@*) echo "Give the image as repository:tag, without a digest."; exit 1;; esac
if ! grep -q "^${VAR}=" versions.env; then echo "versions.env has no line ${VAR}=."; exit 1; fi
if [ ! -w versions.env ]; then echo "versions.env is not writable. Check it with: ls -lO versions.env"; exit 1; fi
if ! docker info >/dev/null 2>&1; then echo "The Docker daemon is not running."; exit 1; fi

docker pull "$IMG" >/dev/null || { echo "Could not pull $IMG."; exit 1; }
repo=${IMG%:*}
digest=$(docker inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$IMG" | grep "^${repo}@" | head -1 | sed 's/.*@//')
case "$digest" in sha256:*) ;; *) echo "Docker reports no digest for $IMG."; exit 1;; esac
python3 - "$VAR" "$IMG@$digest" <<'PY' || exit 1
import re, sys
var, ref = sys.argv[1:3]
text = open("versions.env").read()
new, n = re.subn(r"^%s=.*$" % re.escape(var), "%s=%s" % (var, ref), text, flags=re.M)
if n != 1:
    sys.exit("versions.env: expected one %s= line, found %d. Nothing was changed." % (var, n))
open("versions.env", "w").write(new)
print("versions.env  %s=%s" % (var, ref))
PY
