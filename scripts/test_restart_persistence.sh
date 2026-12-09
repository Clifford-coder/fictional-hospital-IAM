#!/usr/bin/env bash
# Part 2, Phase 3: prove that data survives a pod restart, and that the pod returns on its own.
# Run from the repository root:  bash scripts/test_restart_persistence.sh [postgres|keycloak|all]
#   postgres  write a row to a scratch database, delete pod postgres-0, check the row is there
#             when the replacement is Ready, then drop the scratch database
#   keycloak  create a scratch user through the admin API, delete the Keycloak pod, check the
#             user is there when the replacement is Ready, then delete the user
#   all       both, PostgreSQL first (the default)
# The scratch objects never touch the hospital realm's real data and are removed at the end.
# Exit status 1 if any check fails. Written for bash 3.2 (macOS) and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ] || [ ! -f .env ]; then echo "versions.env and .env must both exist in the repository root."; exit 1; fi
set -a; . ./versions.env; . ./.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
WHAT="${1:-all}"
case "$WHAT" in postgres|keycloak|all) ;; *) echo "Usage: bash scripts/test_restart_persistence.sh [postgres|keycloak|all]"; exit 1;; esac
P_HTTP=28081; P_MGMT=29001      # local ports for this script's own port-forward
PASS=0; FAILS=0
ok()  { printf '[ OK ] %s\n' "$1"; PASS=$((PASS+1)); }
bad() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
kc()  { kubectl --context "$CTX" "$@"; }
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
PF_PID=""

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi

pf_stop() { if [ -n "$PF_PID" ]; then kill "$PF_PID" 2>/dev/null; wait "$PF_PID" 2>/dev/null; PF_PID=""; fi; }
cleanup() {
  pf_stop
  kc -n "$NS" exec postgres-0 -c postgres -- psql -U postgres -qc "drop database if exists persistence_test" >/dev/null 2>&1
}
trap cleanup EXIT

# pod_uid_and_ready SELECTOR  ->  "<uid> <Ready status>" of the first matching pod, or nothing
pod_state() {
  kc -n "$NS" get pods -l "$1" -o jsonpath='{.items[0].metadata.uid} {.items[0].status.conditions[?(@.type=="Ready")].status}' 2>/dev/null
}
# wait_replaced SELECTOR OLD_UID SECONDS: wait for a pod with a different uid to be Ready
wait_replaced() {
  local sel="$1" old="$2" limit="$3" waited=0 state
  while [ "$waited" -lt "$limit" ]; do
    state=$(pod_state "$sel")
    if [ -n "$state" ] && [ "${state%% *}" != "$old" ] && [ "${state#* }" = "True" ]; then return 0; fi
    sleep 3; waited=$((waited+3))
  done
  return 1
}
# wait_ready SELECTOR SECONDS: wait until the first matching pod is Ready (it may be returning
# from an earlier restart, for example Keycloak reconnecting after the database restarted)
wait_ready() {
  local waited=0 state
  while [ "$waited" -lt "$2" ]; do
    state=$(pod_state "$1")
    if [ "${state#* }" = "True" ]; then return 0; fi
    sleep 3; waited=$((waited+3))
  done
  return 1
}
psql_pg() { kc -n "$NS" exec postgres-0 -c postgres -- psql -U postgres -v ON_ERROR_STOP=1 "$@"; }

pf_start() {
  kc -n "$NS" port-forward deploy/keycloak "$P_HTTP:8080" "$P_MGMT:9000" >/dev/null 2>&1 &
  PF_PID=$!
  local i=0
  while [ "$i" -lt 60 ]; do
    if curl -fs "http://localhost:$P_MGMT/health/ready" >/dev/null 2>&1; then return 0; fi
    sleep 2; i=$((i+1))
  done
  return 1
}
admin_token() {
  curl -fs -d client_id=admin-cli -d grant_type=password \
       --data-urlencode "username=$KC_BOOTSTRAP_ADMIN_USERNAME" --data-urlencode "password=$KC_BOOTSTRAP_ADMIN_PASSWORD" \
       "http://localhost:$P_HTTP/realms/master/protocol/openid-connect/token" 2>/dev/null \
    | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])' 2>/dev/null
}

test_postgres() {
  echo "== PostgreSQL: delete the pod, keep the data"
  if ! wait_ready app.kubernetes.io/name=postgres 120; then bad "pod postgres-0 is not Ready; apply k8s/base/postgres.yaml first"; return; fi
  psql_pg -qc "drop database if exists persistence_test" -c "create database persistence_test" >/dev/null 2>&1 \
    && psql_pg -d persistence_test -qc "create table marker (note text)" -c "insert into marker values ('written before the restart $STAMP')" >/dev/null 2>&1
  if [ "$(psql_pg -d persistence_test -Atc "select count(*) from marker" 2>/dev/null)" = "1" ]; then ok "a row was written to a scratch database"; else bad "could not write the test row"; return; fi
  local old; old=$(pod_state app.kubernetes.io/name=postgres); old="${old%% *}"
  kc -n "$NS" delete pod postgres-0 --wait=true >/dev/null 2>&1
  if wait_replaced app.kubernetes.io/name=postgres "$old" 240; then ok "a replacement pod became Ready on its own"; else bad "no Ready replacement pod within 240 seconds"; return; fi
  local got; got=$(psql_pg -d persistence_test -Atc "select note from marker" 2>/dev/null)
  if [ "$got" = "written before the restart $STAMP" ]; then ok "the row is still there after the restart"; else bad "the row is missing after the restart (got: '${got:-nothing}')"; fi
  psql_pg -qc "drop database if exists persistence_test" >/dev/null 2>&1 && ok "the scratch database was removed"
}

test_keycloak() {
  echo "== Keycloak: delete the pod, keep the data"
  if ! wait_ready app.kubernetes.io/name=keycloak 180; then bad "the Keycloak pod is not Ready; apply k8s/base/keycloak.yaml first"; return; fi
  if pf_start; then ok "port-forward to Keycloak works"; else bad "could not reach Keycloak through a port-forward"; pf_stop; return; fi
  local tok; tok=$(admin_token)
  if [ -z "$tok" ]; then bad "the administrator sign-in failed (values in .env must match the Secret keycloak-admin)"; pf_stop; return; fi
  local api="http://localhost:$P_HTTP/admin/realms/hospital/users" code
  # remove a leftover from an earlier interrupted run, then create the scratch user
  local id; id=$(curl -fs -H "Authorization: Bearer $tok" "$api?username=restart.check&exact=true" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d[0]["id"] if d else "")' 2>/dev/null)
  [ -n "$id" ] && curl -fs -X DELETE -H "Authorization: Bearer $tok" "$api/$id" >/dev/null 2>&1
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Authorization: Bearer $tok" -H 'Content-Type: application/json' \
         -d '{"username":"restart.check","email":"restart.check@example.org","enabled":true}' "$api")
  if [ "$code" = "201" ]; then ok "a scratch user was created in the hospital realm"; else bad "creating the scratch user returned HTTP $code"; pf_stop; return; fi
  local old; old=$(pod_state app.kubernetes.io/name=keycloak); old="${old%% *}"
  pf_stop
  kc -n "$NS" delete pod -l app.kubernetes.io/name=keycloak --wait=true >/dev/null 2>&1
  if wait_replaced app.kubernetes.io/name=keycloak "$old" 420; then ok "a replacement Keycloak pod became Ready on its own"; else bad "no Ready replacement pod within 420 seconds"; return; fi
  if ! pf_start; then bad "could not reach the replacement pod through a port-forward"; pf_stop; return; fi
  tok=$(admin_token)
  id=$(curl -fs -H "Authorization: Bearer $tok" "$api?username=restart.check&exact=true" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d[0]["id"] if d else "")' 2>/dev/null)
  if [ -n "$id" ]; then ok "the scratch user is still there after the restart"; else bad "the scratch user is missing after the restart"; fi
  if [ -n "$id" ]; then curl -fs -X DELETE -H "Authorization: Bearer $tok" "$api/$id" >/dev/null 2>&1 && ok "the scratch user was removed"; fi
  pf_stop
}

case "$WHAT" in
  postgres) test_postgres;;
  keycloak) test_keycloak;;
  all) test_postgres; test_keycloak;;
esac
echo; echo "$PASS passed, $FAILS failed."
[ "$FAILS" -eq 0 ]
