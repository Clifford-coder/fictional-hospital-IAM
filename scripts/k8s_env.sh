#!/usr/bin/env bash
# Source this file at the start of every terminal session (do not run it):
#     . scripts/k8s_env.sh
# It loads the pinned versions and the secrets, and defines  k , a kubectl that always
# talks to the hospital-iam kind cluster, whatever kubectl's current context is.
# Run it from the repository root.

if [ ! -f versions.env ] || [ ! -f .env ]; then
  echo "k8s_env.sh: versions.env and .env must both exist in the current directory (run from the repository root)."
  return 1 2>/dev/null || exit 1
fi
set -a; . ./versions.env; . ./.env; set +a
KCTX="kind-${KIND_CLUSTER_NAME}"
k() { kubectl --context "$KCTX" "$@"; }
echo "Loaded versions.env and .env. k = kubectl --context $KCTX"
