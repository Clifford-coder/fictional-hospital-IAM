#!/usr/bin/env bash
# Reads the live hospital realm settings back from a running Keycloak (default http://localhost:8080).
# Needs an admin credential in the environment (scripts/kc_auth.py): KC_AUTOMATION_CLIENT_SECRET,
# or, before Phase 6 retired it, KC_BOOTSTRAP_ADMIN_USERNAME and KC_BOOTSTRAP_ADMIN_PASSWORD:
#   . scripts/k8s_env.sh; KEYCLOAK_URL=http://localhost:18080 bash scripts/verify_realm.sh
set -uo pipefail
KC="${KEYCLOAK_URL:-http://localhost:8080}"
cd "$(dirname "$0")/.." || exit 1

TOKEN=$(python3 scripts/kc_auth.py token "$KC") || {
  echo "Could not sign in to the Keycloak admin API at $KC (see the message above)."
  echo "  Is the port-forward running, and is KC_AUTOMATION_CLIENT_SECRET (or the bootstrap pair) in the environment?"
  exit 1; }
curl -fsS -H "Authorization: Bearer $TOKEN" "$KC/admin/realms/hospital" |
python3 -c '
import sys, json
r = json.load(sys.stdin)
for k in ("ssoSessionIdleTimeout", "ssoSessionMaxLifespan", "accessTokenLifespan", "passwordPolicy", "browserFlow"):
    print(f"{k:24} {r[k]}")'
