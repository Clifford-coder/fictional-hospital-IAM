#!/usr/bin/env bash
# Part 2, Phase 2: check that the cluster foundation is complete and nothing leaked.
# Run from the repository root:  bash scripts/verify_phase2.sh
# Mostly read-only. It runs scripts/test_netpol.sh (which creates and removes a throwaway
# namespace) and uses server-side dry runs for the Pod Security checks, so no pod is created.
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

echo "== Cluster"
if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi
WANT_K8S=$(printf '%s' "$K8S_NODE_IMAGE" | sed -E 's#.*:(v[0-9]+\.[0-9]+\.[0-9]+).*#\1#')
nodes=$(kc get nodes -o jsonpath='{range .items[*]}{.metadata.name} {.status.nodeInfo.kubeletVersion} {.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}' 2>/dev/null)
if [ -z "$nodes" ]; then fail "cannot read the nodes from $CTX"; else
  n=$(printf '%s\n' "$nodes" | grep -c .)
  if printf '%s\n' "$nodes" | awk -v v="$WANT_K8S" '{ if ($3 != "True" || $2 != v) bad=1 } END { exit bad }'; then ok "$n node(s) Ready, Kubernetes $WANT_K8S (as pinned)"; else fail "a node is not Ready or not running $WANT_K8S:"; printf '       %s\n' "$nodes"; fi
fi
ports=$(docker port "${KIND_CLUSTER_NAME}-control-plane" 2>/dev/null)
if printf '%s' "$ports" | grep -q ":${HOST_HTTPS_PORT}\$" && printf '%s' "$ports" | grep -q ":${HOST_HTTP_PORT}\$"; then ok "host ports ${HOST_HTTPS_PORT} and ${HOST_HTTP_PORT} are published by the cluster node"; else warn "could not confirm that host ports ${HOST_HTTPS_PORT} and ${HOST_HTTP_PORT} are published (docker port ${KIND_CLUSTER_NAME}-control-plane)"; fi

echo "== Network plugin (Calico)"
ts=$(kc get tigerastatus calico -o jsonpath='{.status.conditions[?(@.type=="Available")].status}' 2>/dev/null)
if [ "$ts" = "True" ]; then ok "Calico reports Available"; else fail "Calico is not Available (kubectl get tigerastatus)"; fi
ds=$(kc -n calico-system get daemonset calico-node -o jsonpath='{.status.numberReady}/{.status.desiredNumberScheduled}' 2>/dev/null)
if [ -n "$ds" ] && [ "${ds%/*}" = "${ds#*/}" ] && [ "${ds%/*}" != "0" ]; then ok "calico-node pods ready ($ds)"; else fail "calico-node pods not all ready (${ds:-unreadable})"; fi
cidr=$(kc get ippools -o jsonpath='{.items[*].spec.cidr}' 2>/dev/null)
if [ "$cidr" = "192.168.0.0/16" ]; then ok "Calico IP pool is 192.168.0.0/16, matching the cluster's pod range"; else warn "Calico IP pool reads '${cidr:-nothing}' (expected 192.168.0.0/16)"; fi
if bash scripts/test_netpol.sh >/tmp/netpol.out 2>&1; then ok "a deny policy really blocks traffic (scripts/test_netpol.sh)"; else fail "network policy test failed:"; sed 's/^/       /' /tmp/netpol.out; fi
rm -f /tmp/netpol.out

echo "== Namespace and Pod Security"
lbl=$(kc get namespace "$NS" -o json 2>/dev/null | python3 -c 'import sys,json; l=json.load(sys.stdin)["metadata"].get("labels",{}); p="pod-security.kubernetes.io/"; print(l.get(p+"enforce",""), l.get(p+"warn",""), l.get(p+"audit",""))' 2>/dev/null)
if [ "$lbl" = "baseline restricted restricted" ]; then ok "namespace $NS: enforce baseline, warn and audit restricted"; else fail "namespace $NS Pod Security labels read '${lbl:-nothing}' (expected: baseline restricted restricted)"; fi
out=$(cat <<YAML | kc -n "$NS" apply --dry-run=server -f - 2>&1
apiVersion: v1
kind: Pod
metadata:
  name: pss-probe-privileged
spec:
  containers:
    - name: c
      image: $NGINX_IMAGE
      securityContext:
        privileged: true
YAML
)
if printf '%s' "$out" | grep -q 'violates PodSecurity'; then ok "a privileged pod is rejected by the baseline level"; else fail "a privileged pod was not rejected: $out"; fi
out=$(cat <<YAML | kc -n "$NS" apply --dry-run=server -f - 2>&1
apiVersion: v1
kind: Pod
metadata:
  name: pss-probe-plain
spec:
  containers:
    - name: c
      image: $NGINX_IMAGE
YAML
)
if printf '%s' "$out" | grep -q 'would violate PodSecurity'; then ok "a pod that misses the restricted level is accepted with a warning"; else warn "no 'restricted' warning for a plain pod: $out"; fi

echo "== Certificates"
cm=$(kc -n cert-manager get deployment -o jsonpath='{range .items[*]}{.metadata.name} {.status.availableReplicas}{"\n"}{end}' 2>/dev/null)
if [ "$(printf '%s\n' "$cm" | awk 'NF==2 && $2>=1' | grep -c .)" -ge 3 ]; then ok "cert-manager: controller, webhook and cainjector are available"; else fail "cert-manager deployments are not all available:"; printf '       %s\n' "$cm"; fi
cert=$(kc -n "$NS" get certificate -o jsonpath='{range .items[*]}{.metadata.name} {.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}' 2>/dev/null)
for c in hospital-ca hospital-tls; do
  if printf '%s\n' "$cert" | grep -qx "$c True"; then ok "certificate $c is Ready"; else fail "certificate $c is not Ready"; fi
done
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
kc -n "$NS" get secret hospital-tls -o jsonpath='{.data.tls\.crt}' 2>/dev/null \
  | python3 -c 'import sys,base64; sys.stdout.buffer.write(base64.b64decode(sys.stdin.read()))' > "$TMP/chain.pem" 2>/dev/null
openssl x509 -in "$TMP/chain.pem" -out "$TMP/leaf.pem" 2>/dev/null
sans=$(openssl x509 -in "$TMP/leaf.pem" -noout -text 2>/dev/null | grep -A1 'Subject Alternative Name')
allsan=1; for h in $PUBLIC_HOSTS; do printf '%s' "$sans" | grep -q "DNS:$h" || allsan=0; done
if [ "$allsan" = 1 ]; then ok "hospital-tls covers: $PUBLIC_HOSTS"; else fail "hospital-tls does not cover all of: $PUBLIC_HOSTS"; fi
if [ "$(uname)" = "Darwin" ]; then
  if security verify-cert -c "$TMP/leaf.pem" -p ssl -s "${PUBLIC_HOSTS%% *}" >/dev/null 2>&1; then ok "this Mac trusts the certificate (the local CA is trusted)"; else warn "macOS does not report the certificate as trusted: check the trust step (the browser lock in a later phase is the final proof)"; fi
else warn "not macOS: trust of the local CA was not checked"; fi

echo "== Secrets"
check_secret() {   # name key key ...
  local name="$1"; shift
  local keys; keys=$(kc -n "$NS" get secret "$name" -o json 2>/dev/null | python3 -c '
import sys,json,base64
d=json.load(sys.stdin).get("data",{})
print(" ".join(sorted(k for k,v in d.items() if len(base64.b64decode(v))>0)))' 2>/dev/null)
  local want; want=$(printf '%s\n' "$@" | sort | tr '\n' ' ' | sed 's/ $//')
  if [ "$keys" = "$want" ]; then ok "secret $name: $want"; else fail "secret $name has keys '${keys:-none}', expected '$want'"; fi
}
# The bootstrap administrator's Secret exists only until Phase 6 retires that account.
if kc -n "$NS" get secret keycloak-admin >/dev/null 2>&1; then
  check_secret keycloak-admin KC_BOOTSTRAP_ADMIN_USERNAME KC_BOOTSTRAP_ADMIN_PASSWORD
else
  ok "secret keycloak-admin is absent (the bootstrap administrator was retired in Phase 6)"
fi
check_secret keycloak-db KC_DB_USERNAME KC_DB_PASSWORD
check_secret postgres-superuser POSTGRES_PASSWORD
check_secret client-secrets EHR_CLIENT_SECRET WIKI_CLIENT_SECRET DASHBOARD_CLIENT_SECRET
check_secret app-session APP_SECRET_KEY
check_secret demo-users DEMO_USER_PASSWORD

echo "== Nothing leaked into Git"
leaks=$(python3 - <<'PY'
import subprocess,os
vals={}
for line in open(".env"):
    line=line.rstrip("\n")
    if "=" in line and not line.startswith("#"):
        k,v=line.split("=",1)
        if len(v)>=8: vals[k]=v
files=subprocess.run("git ls-files; git ls-files --others --exclude-standard",shell=True,capture_output=True,text=True).stdout.split()
hits=[]
for f in files:
    if not os.path.isfile(f): continue
    t=open(f,errors="ignore").read()
    for k,v in vals.items():
        if v in t: hits.append(k+" in "+f)
print("\n".join(hits))
PY
)
if [ -z "$leaks" ]; then ok "no .env secret value appears in any file Git would commit"; else fail "secret values found in committable files:"; printf '       %s\n' "$leaks"; fi
for f in .env cluster-ca.pem kubeconfig; do
  if git check-ignore -q "$f"; then ok "$f is git-ignored"; else fail "$f is NOT git-ignored"; fi
done

echo "== Versions in use (for the build log)"
echo "  kind:          $(kind version 2>/dev/null)"
echo "  kubectl:       $(kubectl version --client 2>/dev/null | head -1)"
echo "  Kubernetes:    $(kc version -o json 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin)["serverVersion"]["gitVersion"])' 2>/dev/null)"
echo "  Calico:        $(kc -n tigera-operator get deployment tigera-operator -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null)"
echo "  cert-manager:  $(kc -n cert-manager get deployment cert-manager -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null)"

echo
echo "$FAILS failure(s), $WARNS warning(s)."
[ "$FAILS" -eq 0 ]
