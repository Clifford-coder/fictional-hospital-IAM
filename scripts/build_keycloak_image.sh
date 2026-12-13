#!/usr/bin/env bash
# Part 2, Phase 5: build the Keycloak image that versions.env describes and load it into the
# kind cluster.
# Run from the repository root:  bash scripts/build_keycloak_image.sh
# It builds keycloak/Dockerfile with KEYCLOAK_IMAGE as the base, tags the result
# KEYCLOAK_LOCAL_IMAGE, checks that the server inside reports KEYCLOAK_VERSION, and loads the
# image into the cluster node (nothing is deployed). Older images stay in Docker and in the
# node, which is what makes a rollback possible. Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
NODE="${KIND_CLUSTER_NAME}-control-plane"

if ! docker info >/dev/null 2>&1; then echo "The Docker daemon is not running."; exit 1; fi
default=$(grep -E '^ARG KEYCLOAK_IMAGE=' keycloak/Dockerfile | head -1 | sed 's/^ARG KEYCLOAK_IMAGE=//')
if [ "$default" != "$KEYCLOAK_IMAGE" ]; then
  echo "WARNING: the Dockerfile default ($default) differs from KEYCLOAK_IMAGE in versions.env."
  echo "The build uses versions.env; run scripts/set_keycloak_version.sh to bring the Dockerfile in line."
fi

echo "Building $KEYCLOAK_LOCAL_IMAGE from $KEYCLOAK_IMAGE ..."
docker build --build-arg "KEYCLOAK_IMAGE=$KEYCLOAK_IMAGE" -t "$KEYCLOAK_LOCAL_IMAGE" keycloak/ || { echo "The build failed."; exit 1; }

reported=$(docker run --rm --entrypoint /opt/keycloak/bin/kc.sh "$KEYCLOAK_LOCAL_IMAGE" --version 2>/dev/null | grep -i '^Keycloak' | head -1)
echo "The image reports: ${reported:-nothing}"
case "$reported" in *"$KEYCLOAK_VERSION"*) ;; *) echo "The image does not report version $KEYCLOAK_VERSION. Stopping."; exit 1;; esac

echo "Loading $KEYCLOAK_LOCAL_IMAGE into the cluster node ..."
if ! kind load docker-image "$KEYCLOAK_LOCAL_IMAGE" --name "$KIND_CLUSTER_NAME"; then
  # Known issue with multi-platform images in Docker 25 and later: load a single-platform archive.
  echo "kind load docker-image failed; trying a single-platform archive."
  arch=arm64; [ "$(uname -m)" = "x86_64" ] && arch=amd64
  tmpd=$(mktemp -d)
  archive="$tmpd/keycloak-image.tar"
  docker save --platform "linux/$arch" -o "$archive" "$KEYCLOAK_LOCAL_IMAGE" && kind load image-archive "$archive" --name "$KIND_CLUSTER_NAME"
  rc=$?
  rm -rf "${tmpd:?}"
  [ "$rc" -eq 0 ] || { echo "Loading the image failed."; exit 1; }
fi
if docker exec "$NODE" crictl images 2>/dev/null | grep -q "${KEYCLOAK_LOCAL_IMAGE%%:*}.*${KEYCLOAK_LOCAL_IMAGE##*:}"; then
  echo "The node has $KEYCLOAK_LOCAL_IMAGE."
else
  echo "Could not confirm that the node has $KEYCLOAK_LOCAL_IMAGE (docker exec $NODE crictl images)."; exit 1
fi
