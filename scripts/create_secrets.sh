#!/usr/bin/env bash
# Part 2, Phase 2: create the cluster's Secrets from the git-ignored .env.
# Run from the repository root:  bash scripts/create_secrets.sh
# One Secret per consumer, so each pod can mount only what it needs. Safe to re-run: existing
# Secrets are updated in place. Values are read from .env and never printed.
# Written for bash 3.2 (macOS) and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ] || [ ! -f .env ]; then echo "versions.env and .env must both exist in the repository root."; exit 1; fi
set -a; . ./versions.env; . ./.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"
NS="${NAMESPACE}"
KEYCLOAK_DB_USER=keycloak

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi
if ! kubectl --context "$CTX" get namespace "$NS" >/dev/null 2>&1; then
  echo "Namespace $NS does not exist. Apply k8s/base first."; exit 1
fi

# Every value must be present and limited to letters, digits, '.', '_' and '-'.
# (The shell and docker/kubectl read other characters differently; see the Phase 0 notes.)
BAD=0
for v in KC_BOOTSTRAP_ADMIN_USERNAME KC_BOOTSTRAP_ADMIN_PASSWORD KEYCLOAK_DB_PASSWORD POSTGRES_PASSWORD \
         EHR_CLIENT_SECRET WIKI_CLIENT_SECRET DASHBOARD_CLIENT_SECRET APP_SECRET_KEY DEMO_USER_PASSWORD; do
  eval "val=\${$v:-}"
  if [ -z "$val" ]; then echo ".env: $v is empty."; BAD=1
  else case "$val" in *[!A-Za-z0-9._-]*) echo ".env: $v contains a character other than letters, digits, '.', '_' or '-'."; BAD=1;; esac; fi
done
[ "$BAD" -eq 0 ] || { echo "Nothing was created."; exit 1; }

# mk NAME KEY=VARIABLE ...   (the secret's KEY gets the value of the shell VARIABLE)
mk() {
  local name="$1"; shift
  local args=() pair key var val
  for pair in "$@"; do
    key=${pair%%=*}; var=${pair#*=}
    eval "val=\${$var}"
    args+=("--from-literal=$key=$val")
  done
  if kubectl --context "$CTX" -n "$NS" create secret generic "$name" "${args[@]}" --dry-run=client -o yaml \
       | kubectl --context "$CTX" -n "$NS" apply -f - >/dev/null; then
    echo "  secret/$name  ($# key(s))"
  else
    echo "  FAILED: secret/$name"; FAILED=1
  fi
}
FAILED=0
echo "Creating Secrets in namespace $NS (context $CTX):"
mk keycloak-admin     KC_BOOTSTRAP_ADMIN_USERNAME=KC_BOOTSTRAP_ADMIN_USERNAME KC_BOOTSTRAP_ADMIN_PASSWORD=KC_BOOTSTRAP_ADMIN_PASSWORD
mk keycloak-db        KC_DB_USERNAME=KEYCLOAK_DB_USER KC_DB_PASSWORD=KEYCLOAK_DB_PASSWORD
mk postgres-superuser POSTGRES_PASSWORD=POSTGRES_PASSWORD
mk client-secrets     EHR_CLIENT_SECRET=EHR_CLIENT_SECRET WIKI_CLIENT_SECRET=WIKI_CLIENT_SECRET DASHBOARD_CLIENT_SECRET=DASHBOARD_CLIENT_SECRET
mk app-session        APP_SECRET_KEY=APP_SECRET_KEY
mk demo-users         DEMO_USER_PASSWORD=DEMO_USER_PASSWORD
[ "$FAILED" -eq 0 ]
