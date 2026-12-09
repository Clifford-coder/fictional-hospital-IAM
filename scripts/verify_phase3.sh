#!/usr/bin/env bash
# Part 2, Phase 3: check that PostgreSQL and Keycloak run correctly in the cluster.
# Run from the repository root:  bash scripts/verify_phase3.sh
# Read-only: it uses server-side dry runs, one temporary port-forward to Keycloak, and read
# queries. It does not restart anything (see scripts/test_restart_persistence.sh for that).
# Exit status 1 if any check FAILs (WARNs do not fail it). Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ] || [ ! -f .env ]; then echo "versions.env and .env must both exist in the repository root."; exit 1; fi
set -a; . ./versions.env; . ./.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
P_HTTP=28080; P_MGMT=29000      # local ports for this script's own port-forward
FAILS=0; WARNS=0; PF_PID=""
ok()   { printf '[ OK ] %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; WARNS=$((WARNS+1)); }
fail() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
kc()   { kubectl --context "$CTX" "$@"; }
trap '[ -n "$PF_PID" ] && kill "$PF_PID" 2>/dev/null' EXIT
psql_pg() { kc -n "$NS" exec postgres-0 -c postgres -- psql -U postgres -Atq "$@" 2>/dev/null; }

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi

echo "== Manifests and pinned images"
mi=$(grep -E '^[[:space:]]+image:' k8s/base/postgres.yaml | awk '{print $2}')
if [ "$mi" = "$POSTGRES_IMAGE" ]; then ok "postgres.yaml uses POSTGRES_IMAGE from versions.env (pinned by digest)"; else fail "postgres.yaml image '$mi' differs from POSTGRES_IMAGE '$POSTGRES_IMAGE'"; fi
mk=$(grep -E '^[[:space:]]+image:' k8s/base/keycloak.yaml | awk '{print $2}')
if [ -n "${KEYCLOAK_LOCAL_IMAGE:-}" ] && [ "$mk" = "$KEYCLOAK_LOCAL_IMAGE" ]; then ok "keycloak.yaml uses KEYCLOAK_LOCAL_IMAGE from versions.env ($mk)"; else fail "keycloak.yaml image '$mk' differs from KEYCLOAK_LOCAL_IMAGE '${KEYCLOAK_LOCAL_IMAGE:-unset}'"; fi
warnings=$(kc apply --dry-run=server -f k8s/base/postgres.yaml -f k8s/base/keycloak.yaml 2>&1 | grep -c 'would violate')
if [ "$warnings" = "0" ]; then ok "both workloads meet the 'restricted' Pod Security level (no admission warnings)"; else fail "the API server warns that a workload misses the 'restricted' level"; fi

echo "== PostgreSQL"
sts=$(kc -n "$NS" get statefulset postgres -o jsonpath='{.status.readyReplicas}/{.spec.replicas}' 2>/dev/null)
if [ "$sts" = "1/1" ]; then ok "StatefulSet postgres is ready (1/1)"; else fail "StatefulSet postgres is not ready (${sts:-not found})"; fi
pvc=$(kc -n "$NS" get pvc data-postgres-0 -o jsonpath='{.status.phase} {.spec.resources.requests.storage}' 2>/dev/null)
if [ "$pvc" = "Bound 5Gi" ]; then ok "volume claim data-postgres-0 is Bound, 5Gi"; else fail "volume claim data-postgres-0 reads '${pvc:-not found}' (expected: Bound 5Gi)"; fi
svc=$(kc -n "$NS" get svc postgres -o jsonpath='{.spec.type} {.spec.ports[*].port}' 2>/dev/null)
if [ "$svc" = "ClusterIP 5432" ]; then ok "Service postgres is a ClusterIP on 5432"; else fail "Service postgres reads '${svc:-not found}'"; fi
rl=$(psql_pg -c "select concat(rolsuper::int, rolcreatedb::int, rolcreaterole::int, rolreplication::int) from pg_roles where rolname='keycloak'")
if [ "$rl" = "0000" ]; then ok "role keycloak is not a superuser and cannot create databases, roles or replication"; else fail "role keycloak reads '${rl:-missing}' (expected 0000)"; fi
ow=$(psql_pg -c "select pg_get_userbyid(datdba) from pg_database where datname='keycloak'")
if [ "$ow" = "keycloak" ]; then ok "database keycloak is owned by role keycloak"; else fail "database keycloak is owned by '${ow:-nobody}'"; fi
lim=$(kc -n "$NS" get statefulset postgres -o jsonpath='{.spec.template.spec.containers[0].resources.limits.memory}' 2>/dev/null)
if [ -n "$lim" ]; then ok "resource limits are set (memory $lim)"; else fail "no memory limit on the PostgreSQL container"; fi

echo "== Keycloak workload"
st=$(kc -n "$NS" get deployment keycloak -o jsonpath='{.spec.strategy.type} {.status.readyReplicas}/{.spec.replicas}' 2>/dev/null)
if [ "$st" = "Recreate 1/1" ]; then ok "Deployment keycloak: strategy Recreate, 1/1 ready"; else fail "Deployment keycloak reads '${st:-not found}' (expected: Recreate 1/1)"; fi
ports=$(kc -n "$NS" get svc keycloak -o jsonpath='{.spec.ports[*].port}' 2>/dev/null)
if [ "$ports" = "8080" ]; then ok "Service keycloak exposes only port 8080 (management port 9000 is not in the Service)"; else fail "Service keycloak ports read '${ports:-not found}'"; fi
rs=$(kc -n "$NS" get pods -l app.kubernetes.io/name=keycloak -o jsonpath='{.items[0].status.containerStatuses[0].restartCount}' 2>/dev/null)
oom=$(kc -n "$NS" get pods -l app.kubernetes.io/name=keycloak -o jsonpath='{.items[0].status.containerStatuses[0].lastState.terminated.reason}' 2>/dev/null)
if [ "$oom" = "OOMKilled" ]; then fail "the Keycloak container was OOMKilled: raise the memory limit in keycloak.yaml"
elif [ "${rs:-x}" = "0" ]; then ok "the Keycloak container has not restarted"
else warn "the Keycloak container restarted ${rs:-?} time(s) (last reason: ${oom:-none}); see kubectl logs --previous"; fi
if docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images 2>/dev/null | grep -q "${KEYCLOAK_LOCAL_IMAGE%%:*}"; then ok "the node has image ${KEYCLOAK_LOCAL_IMAGE}"; else warn "could not confirm that the node holds ${KEYCLOAK_LOCAL_IMAGE} (docker exec ... crictl images)"; fi
logs=$(kc -n "$NS" logs deploy/keycloak --tail=-1 2>/dev/null)
if printf '%s' "$logs" | grep -q "Updating the configuration"; then fail "the log shows 'Updating the configuration': the server rebuilt itself at start (not optimized)"; else ok "no rebuild at start: the server started with --optimized"; fi
if printf '%s' "$logs" | grep -q "Realm 'hospital' imported"; then ok "the log shows: Realm 'hospital' imported"
elif printf '%s' "$logs" | grep -qiE "hospital.*(already exists|Skipping import)|Skipping import"; then ok "the log shows the realm already existed and the import was skipped"
else warn "no realm import message in the current log"; fi

echo "== Keycloak through a temporary port-forward"
kc -n "$NS" port-forward deploy/keycloak "$P_HTTP:8080" "$P_MGMT:9000" >/dev/null 2>&1 &
PF_PID=$!
i=0; up=0
while [ "$i" -lt 30 ]; do
  if curl -fs "http://localhost:$P_MGMT/health/ready" >/dev/null 2>&1; then up=1; break; fi
  sleep 2; i=$((i+1))
done
if [ "$up" = 1 ]; then
  for h in started ready live; do
    if curl -fs "http://localhost:$P_MGMT/health/$h" | grep -q '"UP"'; then ok "/health/$h reports UP (management port 9000)"; else fail "/health/$h does not report UP"; fi
  done
  iss=$(curl -fs "http://localhost:$P_HTTP/realms/hospital/.well-known/openid-configuration" | python3 -c 'import sys,json; print(json.load(sys.stdin)["issuer"])' 2>/dev/null)
  if [ "$iss" = "https://iam.hospital.test/realms/hospital" ]; then ok "the discovery document reports the public issuer $iss"; else fail "the discovery document's issuer is '${iss:-unreadable}'"; fi
  realm_out=$(python3 - "$P_HTTP" <<'PY'
import json, os, sys, urllib.request, urllib.parse
KC = "http://localhost:%s" % sys.argv[1]
def call(path, token=None, form=None):
    data = urllib.parse.urlencode(form).encode() if form else None
    req = urllib.request.Request(KC + path, data=data)
    if token: req.add_header("Authorization", "Bearer " + token)
    return json.load(urllib.request.urlopen(req, timeout=30))
try:
    tok = call("/realms/master/protocol/openid-connect/token", form={"client_id": "admin-cli", "grant_type": "password",
              "username": os.environ["KC_BOOTSTRAP_ADMIN_USERNAME"], "password": os.environ["KC_BOOTSTRAP_ADMIN_PASSWORD"]})["access_token"]
except Exception as e:
    print("[FAIL] the administrator sign-in failed (%s)" % e); sys.exit(0)
print("[ OK ] the administrator can sign in with the values from .env")
want_roles = {"nurse", "physician", "scheduler", "report-analyst", "compliance-auditor", "it-admin"}
want_groups = {"Nursing", "Medicine", "Front Desk", "Analytics", "Compliance", "IT"}
want_clients = {"ehr-demo", "wiki-demo", "dashboard-demo"}
roles = {r["name"] for r in call("/admin/realms/hospital/roles", tok)}
groups = {g["name"] for g in call("/admin/realms/hospital/groups", tok)}
clients = {c["clientId"]: c for c in call("/admin/realms/hospital/clients", tok)}
def report(label, want, have):
    miss = sorted(want - have)
    print("[ OK ] realm has all %d %s" % (len(want), label) if not miss else "[FAIL] realm is missing %s: %s" % (label, ", ".join(miss)))
report("roles", want_roles, roles); report("groups", want_groups, groups); report("clients", want_clients, set(clients))
bad = []
for cid in sorted(want_clients & set(clients)):
    prefix = cid.split("-")[0]
    if clients[cid].get("redirectUris") != ["https://apps.hospital.test/%s/callback" % prefix]: bad.append(cid)
print("[ OK ] every client's redirect address is https://apps.hospital.test/<app>/callback" if not bad else "[FAIL] redirect addresses are not the HTTPS ones for: %s" % ", ".join(bad))
gid = {g["name"]: g["id"] for g in call("/admin/realms/hospital/groups", tok)}
group_roles = {n: {r["name"] for r in call("/admin/realms/hospital/groups/%s/role-mappings/realm" % i, tok)} & want_roles for n, i in gid.items()}
single = [n for n, r in group_roles.items() if len(r) != 1]
print("[ OK ] every group carries exactly one hospital role" if not single else "[FAIL] groups without exactly one hospital role: %s" % ", ".join(sorted(single)))
demo_file = "keycloak/demo/demo_users.json"
if os.path.exists(demo_file):
    demo = json.load(open(demo_file))["users"]
    present = []
    for u in demo:
        q = urllib.parse.urlencode({"username": u["username"], "exact": "true"})
        found = call("/admin/realms/hospital/users?" + q, tok)
        if found: present.append((u, found[0]))
    if not present:
        print("[INFO] the demo users are not loaded yet (keycloak/demo/load_demo_users.py)")
    else:
        wrong = []
        for u, f in present:
            want = set()
            for g in u["groups"]: want |= group_roles.get(g.lstrip("/"), set())
            have = {r["name"] for r in call("/admin/realms/hospital/users/%s/role-mappings/realm/composite" % f["id"], tok)} & want_roles
            if have != want or f.get("enabled") != u["enabled"]: wrong.append(u["username"])
        label = "%d of %d demo users" % (len(present), len(demo))
        print("[ OK ] %s: effective roles and enabled state match their groups" % label if not wrong else "[FAIL] demo users with unexpected roles or state: %s" % ", ".join(wrong))
PY
)
  printf '%s\n' "$realm_out"
  FAILS=$((FAILS + $(printf '%s\n' "$realm_out" | grep -c '^\[FAIL\]')))
else
  fail "Keycloak did not answer on the port-forward within 60 seconds"
fi
conn=$(psql_pg -c "select coalesce(string_agg(distinct usename, ','), '') from pg_stat_activity where datname='keycloak'")
if [ "$conn" = "keycloak" ]; then ok "the only role connected to database keycloak is keycloak (not a superuser)"; else fail "connections to database keycloak come from '${conn:-nobody}'"; fi

echo
echo "$FAILS failure(s), $WARNS warning(s)."
[ "$FAILS" -eq 0 ]
