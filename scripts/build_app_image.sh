#!/usr/bin/env bash
# Part 2, Phase 6: build the sample application image that versions.env names and load it into the
# kind cluster (nothing is deployed). Run from the repository root:  bash scripts/build_app_image.sh
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
if ! docker info >/dev/null 2>&1; then echo "The Docker daemon is not running."; exit 1; fi

echo "Building $APP_LOCAL_IMAGE ..."
docker build -t "$APP_LOCAL_IMAGE" app/ || { echo "The build failed."; exit 1; }
echo "Loading $APP_LOCAL_IMAGE into the cluster node ..."
if ! kind load docker-image "$APP_LOCAL_IMAGE" --name "$KIND_CLUSTER_NAME"; then
  echo "kind load docker-image failed; trying a single-platform archive."
  arch=arm64; [ "$(uname -m)" = "x86_64" ] && arch=amd64
  tmpd=$(mktemp -d)
  archive="$tmpd/app-image.tar"
  docker save --platform "linux/$arch" -o "$archive" "$APP_LOCAL_IMAGE" && kind load image-archive "$archive" --name "$KIND_CLUSTER_NAME"
  rc=$?
  rm -rf "${tmpd:?}"
  [ "$rc" -eq 0 ] || { echo "Loading the image failed."; exit 1; }
fi
echo "Done: $APP_LOCAL_IMAGE is on the node."
