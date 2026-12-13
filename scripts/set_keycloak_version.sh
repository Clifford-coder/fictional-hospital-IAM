#!/usr/bin/env bash
# Part 2, Phase 5: point the repository at a different Keycloak release.
# Run from the repository root:
#     bash scripts/set_keycloak_version.sh 26.7.5 0.7.1
#     bash scripts/set_keycloak_version.sh 26.7.5 0.7.1 quay.io/keycloak/keycloak:26.7.5@sha256:...
# Arguments: the Keycloak version, the tag for the locally built image, and optionally the full
# pinned reference (otherwise the image is pulled and its digest is read from Docker).
#
# It changes exactly five lines, in three files, and nothing else:
#     versions.env          KEYCLOAK_VERSION, KEYCLOAK_IMAGE, KEYCLOAK_LOCAL_IMAGE
#     keycloak/Dockerfile   the default of ARG KEYCLOAK_IMAGE
#     k8s/base/keycloak.yaml  the image of the Keycloak container
# Nothing is built or deployed.
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
VERSION="${1:-}"; TAG="${2:-}"; REF="${3:-}"
if [ -z "$VERSION" ] || [ -z "$TAG" ]; then echo "usage: bash scripts/set_keycloak_version.sh VERSION LOCAL_TAG [PINNED_REFERENCE]"; exit 1; fi
case "$VERSION" in [0-9]*.[0-9]*.[0-9]*) ;; *) echo "VERSION must look like 26.7.5."; exit 1;; esac
case "$TAG" in *[!A-Za-z0-9._-]*|"") echo "LOCAL_TAG may contain only letters, digits, '.', '_' and '-'."; exit 1;; esac

if [ -z "$REF" ]; then
  if ! docker pull "quay.io/keycloak/keycloak:$VERSION" >/dev/null; then echo "Could not pull quay.io/keycloak/keycloak:$VERSION."; exit 1; fi
  digest=$(docker inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "quay.io/keycloak/keycloak:$VERSION" | grep '^quay.io/keycloak/keycloak@' | head -1 | sed 's/.*@//')
  [ -n "$digest" ] || { echo "Docker reports no digest for quay.io/keycloak/keycloak:$VERSION."; exit 1; }
  REF="quay.io/keycloak/keycloak:$VERSION@$digest"
fi
case "$REF" in "quay.io/keycloak/keycloak:$VERSION@sha256:"*) ;; *) echo "The pinned reference must be quay.io/keycloak/keycloak:$VERSION@sha256:<digest>."; exit 1;; esac

python3 - "$VERSION" "$TAG" "$REF" <<'PY' || exit 1
import os, re, sys
version, tag, ref = sys.argv[1:4]
local = "hospital-iam-keycloak:" + tag

# Check every file first, so a problem leaves all three untouched.
targets = ["versions.env", "keycloak/Dockerfile", "k8s/base/keycloak.yaml"]
blocked = [t for t in targets if not os.access(t, os.W_OK)]
if blocked:
    sys.exit("Cannot write: %s. Nothing was changed. Check them with: ls -lO %s\n"
             "Make them writable with chmod u+w (and chflags nouchg if ls shows uchg), then run this again."
             % (", ".join(blocked), " ".join(blocked)))

def edit(path, pattern, replacement, expect=1):
    text = open(path).read()
    new, n = re.subn(pattern, replacement, text, flags=re.M)
    if n != expect:
        sys.exit("%s: expected %d match(es) for %r, found %d. Nothing was changed in this file." % (path, expect, pattern, n))
    open(path, "w").write(new)

edit("versions.env", r"^KEYCLOAK_VERSION=.*$", "KEYCLOAK_VERSION=" + version)
edit("versions.env", r"^KEYCLOAK_IMAGE=.*$", "KEYCLOAK_IMAGE=" + ref)
edit("versions.env", r"^KEYCLOAK_LOCAL_IMAGE=.*$", "KEYCLOAK_LOCAL_IMAGE=" + local)
edit("keycloak/Dockerfile", r"^ARG KEYCLOAK_IMAGE=.*$", "ARG KEYCLOAK_IMAGE=" + ref)
edit("k8s/base/keycloak.yaml", r"^(\s+image:\s+)hospital-iam-keycloak:\S+$", r"\g<1>" + local)
print("versions.env           KEYCLOAK_VERSION=%s" % version)
print("versions.env           KEYCLOAK_IMAGE=%s" % ref)
print("versions.env           KEYCLOAK_LOCAL_IMAGE=%s" % local)
print("keycloak/Dockerfile    ARG KEYCLOAK_IMAGE=%s" % ref)
print("k8s/base/keycloak.yaml image: %s" % local)
PY
echo "Done. Review with: git diff --stat"
