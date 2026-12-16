#!/usr/bin/env bash
# Part 2, Phase 6: check audit logging, hardening and administrator access in the cluster.
# Run from the repository root with the environment loaded:  . scripts/k8s_env.sh; bash scripts/verify_phase6.sh
# Read-only: it changes nothing in the cluster. It runs scripts/check_logs_clean.sh,
# scripts/apply_realm_settings.py --check, scripts/admin_setup.py status and scripts/test_rbac.sh,
# which are the same checks the steps use, so a failure here points at one of them.
# Exit status 1 if any check FAILs (WARNs do not fail it). Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ] || [ ! -f .env ]; then echo "versions.env and .env must both exist in the repository root."; exit 1; fi
set -a; . ./versions.env; . ./.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
FAILS=0; WARNS=0
ok()   { printf '[ OK ] %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; WARNS=$((WARNS+1)); }
fail() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
kc()   { kubectl --context "$CTX" "$@"; }
if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi

echo "== Manifests and pinned versions"
mk=$(grep -E '^[[:space:]]+image:' k8s/base/keycloak.yaml | awk '{print $2}' | grep -v '^postgres:')
if [ "$mk" = "$KEYCLOAK_LOCAL_IMAGE" ]; then ok "keycloak.yaml uses KEYCLOAK_LOCAL_IMAGE ($mk)"; else fail "keycloak.yaml image '$mk' differs from KEYCLOAK_LOCAL_IMAGE '$KEYCLOAK_LOCAL_IMAGE'"; fi
ma=$(grep -E '^[[:space:]]+image:' k8s/base/app.yaml | awk '{print $2}')
if [ "$ma" = "$APP_LOCAL_IMAGE" ]; then ok "app.yaml uses APP_LOCAL_IMAGE ($ma)"; else fail "app.yaml image '$ma' differs from APP_LOCAL_IMAGE '$APP_LOCAL_IMAGE'"; fi
ei=$(grep -E '^[[:space:]]+image:' k8s/base/audit.yaml | awk '{print $2}')
if [ "$ei" = "$PYTHON_IMAGE" ]; then ok "audit.yaml runs the pinned PYTHON_IMAGE"; else fail "audit.yaml image '$ei' differs from PYTHON_IMAGE '$PYTHON_IMAGE'"; fi
if python3 scripts/sync_image_pins.py --check >/dev/null 2>&1; then ok "the nginx, postgres and python references in k8s/base and app/Dockerfile match versions.env"; else fail "an image reference differs from versions.env (python3 scripts/sync_image_pins.py --check)"; fi
if python3 scripts/apply_realm_settings.py --file keycloak/realm/hospital-realm.json >/dev/null 2>&1; then ok "the realm file holds the retention, blocklist and offline_access settings"; else fail "the realm file differs from the settings (python3 scripts/apply_realm_settings.py --file keycloak/realm/hospital-realm.json)"; fi
if python3 scripts/build_blocklist.py "${TMPDIR:-/tmp}/blocklist.$$" >/dev/null 2>&1 && cmp -s "${TMPDIR:-/tmp}/blocklist.$$" k8s/base/blocklist/hospital-blocklist.txt; then ok "the blocklist file is what scripts/build_blocklist.py generates"; else fail "k8s/base/blocklist/hospital-blocklist.txt differs from scripts/build_blocklist.py's output"; fi
rm -f "${TMPDIR:-/tmp}/blocklist.$$"
warnings=$(kc apply --dry-run=server -k k8s/base 2>&1 | grep -c 'would violate')
if [ "$warnings" = "0" ]; then ok "every workload meets the 'restricted' Pod Security level (no admission warnings)"; else fail "the API server warns that a workload misses the 'restricted' level"; fi

echo "== Running workloads"
bad=$(kc -n "$NS" get pods --no-headers 2>/dev/null | awk '$3!="Running" && $3!="Completed" {print $1" "$3}')
if [ -z "$bad" ]; then ok "every pod is Running or Completed"; else fail "pods not Running: $bad"; fi
live=$(kc -n "$NS" get deployment keycloak -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null)
if [ "$live" = "$KEYCLOAK_LOCAL_IMAGE" ]; then ok "Keycloak runs $live"; else fail "Keycloak runs '${live:-none}', versions.env says $KEYCLOAK_LOCAL_IMAGE"; fi
livea=$(kc -n "$NS" get deployment sample-app -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null)
if [ "$livea" = "$APP_LOCAL_IMAGE" ]; then ok "the sample application runs $livea"; else fail "the sample application runs '${livea:-none}', versions.env says $APP_LOCAL_IMAGE"; fi
tokens=$(kc -n "$NS" get pods -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.automountServiceAccountToken}{"\n"}{end}' 2>/dev/null | awk '$2!="false" {print $1}' | grep -v '^audit-export-' || true)
if [ -z "$tokens" ]; then ok "no pod except the audit exporter mounts an API token"; else fail "pods that may mount an API token: $tokens"; fi

echo "== Logs"
sample=$(kc -n "$NS" logs deploy/keycloak --tail=200 2>/dev/null | grep -v '^Picked up' | grep -c .)
jsonl=$(kc -n "$NS" logs deploy/keycloak --tail=200 2>/dev/null | grep -v '^Picked up' | python3 -c 'import sys,json
n=0
for l in sys.stdin:
    try:
        json.loads(l); n+=1
    except ValueError:
        pass
print(n)')
if [ "$sample" -gt 0 ] && [ "$sample" = "$jsonl" ]; then ok "the Keycloak log is JSON ($jsonl of the last $sample lines parsed)"; else fail "the Keycloak log is not JSON ($jsonl of $sample lines parsed)"; fi
rid=$(kc -n "$NS" logs deploy/nginx --tail=200 2>/dev/null | grep -c ' rid=[0-9a-f]\{32\}$')
# nginx's error log (for example, a refused address on the admin name) shares the stream and has a
# fixed format with no request id, so only access-log lines are counted.
all=$(kc -n "$NS" logs deploy/nginx --tail=200 2>/dev/null | grep -v -E '^[0-9]{4}/[0-9]{2}/[0-9]{2} [0-9:]{8} \[' | grep -c .)
if [ "$all" -gt 0 ] && [ "$rid" = "$all" ]; then ok "every one of the last $all nginx access-log lines ends with a request id"; else fail "$rid of $all nginx access-log lines end with a request id"; fi
if bash scripts/check_logs_clean.sh >"${TMPDIR:-/tmp}/logclean.$$" 2>&1; then ok "no token, code, password or secret value in any pod log ($(grep -c '^\[ OK \]' "${TMPDIR:-/tmp}/logclean.$$") searches)"; else fail "scripts/check_logs_clean.sh found something:"; grep -E '^\[FAIL\]|^       ' "${TMPDIR:-/tmp}/logclean.$$"; fi
rm -f "${TMPDIR:-/tmp}/logclean.$$"

echo "== Audit export"
cj=$(kc -n "$NS" get cronjob audit-export -o jsonpath='{.spec.schedule} {.spec.concurrencyPolicy} {.spec.suspend}' 2>/dev/null)
if [ "$cj" = "7 * * * * Forbid false" ]; then ok "CronJob audit-export: hourly at minute 7, concurrencyPolicy Forbid, not suspended"; else fail "CronJob audit-export reads '${cj:-not found}'"; fi
phase=$(kc -n "$NS" get pvc audit-archive -o jsonpath='{.status.phase}' 2>/dev/null)
if [ "$phase" = "Bound" ]; then ok "PVC audit-archive is Bound"; else fail "PVC audit-archive is '${phase:-missing}'"; fi
last=$(kc -n "$NS" get cronjob audit-export -o jsonpath='{.status.lastSuccessfulTime}' 2>/dev/null)
if [ -n "$last" ]; then
  age=$(python3 -c 'import sys,datetime
t=datetime.datetime.strptime(sys.argv[1],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
print(int((datetime.datetime.now(datetime.timezone.utc)-t).total_seconds()//60))' "$last" 2>/dev/null)
  if [ -n "$age" ] && [ "$age" -le 130 ]; then ok "the last successful export was $age minute(s) ago ($last)"; else warn "the last successful export was ${age:-?} minute(s) ago; is the cluster stopped? (bash scripts/audit_export_now.sh)"; fi
else
  fail "the audit export has never succeeded (bash scripts/audit_export_now.sh)"
fi
sa=$(kc -n "$NS" get role audit-exporter -o jsonpath='{range .rules[*]}{.resources}{" "}{.verbs}{"\n"}{end}' 2>/dev/null | tr '\n' ';')
if [ "$sa" = '["pods"] ["get","list"];["pods/log"] ["get"];' ]; then ok "the exporter's Role allows only get/list on pods and get on pods/log"; else fail "the exporter's Role reads: $sa"; fi

echo "== Realm and administrators"
if python3 scripts/apply_realm_settings.py --check >"${TMPDIR:-/tmp}/realm.$$" 2>&1; then ok "the live realm holds the retention, blocklist and offline_access settings"; else fail "the live realm differs:"; grep -E '^\[FAIL\]' "${TMPDIR:-/tmp}/realm.$$"; fi
rm -f "${TMPDIR:-/tmp}/realm.$$"
if python3 scripts/admin_setup.py status >"${TMPDIR:-/tmp}/admin.$$" 2>&1; then ok "named administrators with TOTP, a break-glass account, and master realm audit settings are in place"; else fail "scripts/admin_setup.py status found:"; grep -E '^\[FAIL\]' "${TMPDIR:-/tmp}/admin.$$"; fi
if grep -q 'bootstrap administrator is gone' "${TMPDIR:-/tmp}/admin.$$"; then ok "the bootstrap administrator is gone"; else fail "the bootstrap administrator is still present"; fi
rm -f "${TMPDIR:-/tmp}/admin.$$"
if kc -n "$NS" get secret keycloak-admin >/dev/null 2>&1; then fail "Secret keycloak-admin still exists"; else ok "Secret keycloak-admin does not exist"; fi
# The file is read, not the shell's environment: a shell that sourced the old .env keeps the variable until it is unset.
if grep -qE '^KC_BOOTSTRAP_ADMIN_PASSWORD=.+' .env 2>/dev/null; then warn ".env still holds KC_BOOTSTRAP_ADMIN_PASSWORD"; else ok ".env holds no bootstrap administrator password"; fi
if [ -n "${KC_BOOTSTRAP_ADMIN_PASSWORD:-}" ]; then warn "this shell still has KC_BOOTSTRAP_ADMIN_PASSWORD exported from an earlier load of .env (unset KC_BOOTSTRAP_ADMIN_USERNAME KC_BOOTSTRAP_ADMIN_PASSWORD)"; fi
if kc -n "$NS" get deploy keycloak -o jsonpath='{.spec.template.spec.containers[0].envFrom[*].secretRef.name}' 2>/dev/null | tr ' ' '\n' | grep -qx keycloak-admin; then
  if kc -n "$NS" get deploy keycloak -o jsonpath='{.spec.template.spec.containers[0].envFrom[?(@.secretRef.name=="keycloak-admin")].secretRef.optional}' 2>/dev/null | grep -q true; then ok "Keycloak refers to keycloak-admin only as an optional Secret"; else fail "Keycloak requires the Secret keycloak-admin"; fi
fi
pol=$(kc -n "$NS" exec deploy/keycloak -c keycloak -- ls /opt/keycloak/data/password-blacklists 2>/dev/null | tr '\n' ' ')
if [ "$pol" = "hospital-blocklist.txt " ]; then ok "the password blocklist is mounted in the Keycloak pod"; else fail "the password blocklist folder holds '${pol:-nothing}'"; fi

echo "== Kubernetes roles"
if bash scripts/test_rbac.sh >"${TMPDIR:-/tmp}/rbac.$$" 2>&1; then ok "every role answers as designed ($(grep -c '(ok)' "${TMPDIR:-/tmp}/rbac.$$") checks)"; else fail "scripts/test_rbac.sh:"; grep DIFFERS "${TMPDIR:-/tmp}/rbac.$$"; fi
rm -f "${TMPDIR:-/tmp}/rbac.$$"

echo "== Image scan"
case "${TRIVY_IMAGE:-}" in *@sha256:*) ok "TRIVY_IMAGE is pinned by digest";; *) fail "TRIVY_IMAGE is not pinned by digest (scripts/pin_image.sh)";; esac
if [ -s reports/trivy/summary.txt ]; then
  ok "the image scan summary exists (reports/trivy/summary.txt, $(grep -m1 '^date' reports/trivy/summary.txt))"
  crit=$(awk '/^Findings/ {exit} /^(keycloak|app|nginx|postgres|python) / && $(NF-3) ~ /^[0-9]+$/ && $(NF-3)+0 > 0 {printf "%s (%s) ", $1, $(NF-3)}' reports/trivy/summary.txt)
  if [ -n "$crit" ]; then warn "CRITICAL findings remain in: ${crit}- each needs an accepted reason in the build documentation"; fi
else
  fail "reports/trivy/summary.txt does not exist (bash scripts/scan_images.sh)"
fi

echo
echo "$FAILS failure(s), $WARNS warning(s)."
[ "$FAILS" -eq 0 ]
