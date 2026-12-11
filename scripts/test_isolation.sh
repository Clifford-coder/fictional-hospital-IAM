#!/usr/bin/env bash
# Part 2, Phase 4: prove the network isolation of the hospital-iam namespace.
# Run from the repository root:  bash scripts/test_isolation.sh
# It tries to open connections from three places and compares each result with what
# k8s/base/networkpolicies.yaml allows:
#   - the nginx pod and the sample-app pod (the real workloads, through kubectl exec)
#   - a throwaway pod that has no rule in its favour (the "outsider"), removed when the
#     script ends
# A blocked connection is a timeout, so every "closed" result takes a few seconds.
# It also sends requests to nginx from the outsider to show that the admin name is refused for
# an address outside nginx-admin-allow. Exit status 1 if any check fails.
# Written for bash 3.2 (macOS) and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env not found; run from the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
PROBE=isolation-probe
PASS=0; FAILS=0
ok()  { printf '[ OK ] %s\n' "$1"; PASS=$((PASS+1)); }
bad() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
kc()  { kubectl --context "$CTX" -n "$NS" "$@"; }

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi
cleanup() { kc delete pod "$PROBE" --wait=false >/dev/null 2>&1; }
trap cleanup EXIT

for np in default-deny-ingress allow-nginx-from-anywhere allow-app-from-nginx allow-keycloak-from-nginx-and-app allow-postgres-from-keycloak; do
  if ! kc get networkpolicy "$np" >/dev/null 2>&1; then
    echo "NetworkPolicy $np is missing: apply k8s/base first (kubectl apply -k k8s/base)."; exit 1
  fi
done

kc delete pod "$PROBE" --wait=true >/dev/null 2>&1
cat <<YAML | kc apply -f - >/dev/null
apiVersion: v1
kind: Pod
metadata:
  name: $PROBE
  labels:
    app.kubernetes.io/name: $PROBE
spec:
  automountServiceAccountToken: false
  terminationGracePeriodSeconds: 0
  securityContext:
    runAsNonRoot: true
    runAsUser: 101
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: probe
      image: $NGINX_IMAGE
      command: ["sleep", "900"]
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities:
          drop: ["ALL"]
      resources:
        requests:
          cpu: 10m
          memory: 16Mi
        limits:
          cpu: 100m
          memory: 64Mi
YAML
echo "Waiting for the throwaway pod..."
if ! kc wait --for=condition=Ready "pod/$PROBE" --timeout=120s >/dev/null 2>&1; then
  bad "the throwaway pod did not become Ready"; echo; echo "$PASS passed, $FAILS failed."; exit 1
fi

# --- helpers --------------------------------------------------------------------------------
# tcp_curl <exec target> <host> <port>: open or closed, using curl in the target container.
# time_connect is zero when no TCP connection was established.
tcp_curl() {
  local v
  v=$(kc exec "$1" -- curl -s -o /dev/null --connect-timeout 4 -m 3 -w '%{time_connect}' "telnet://$2:$3" 2>/dev/null)
  if [ -z "$v" ]; then echo error; return; fi
  if awk -v t="$v" 'BEGIN{exit !(t+0>0)}'; then echo open; else echo closed; fi
}
# tcp_python <exec target> <host> <port>: the same, with Python (the sample-app image has no curl).
PYPROBE='import socket,sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=3).close()
    print("open")
except Exception:
    print("closed")'
tcp_python() {
  local v
  v=$(kc exec "$1" -- python -c "$PYPROBE" "$2" "$3" 2>/dev/null)
  if [ -z "$v" ]; then echo error; else echo "$v"; fi
}
# expect <label> <open|closed> <actual>
expect() {
  if [ "$3" = "$2" ]; then
    if [ "$2" = open ]; then ok "$1: open, as the policies allow"; else ok "$1: blocked, as the policies require"; fi
  elif [ "$3" = error ]; then bad "$1: the test connection could not be run (is the pod running?)"
  else bad "$1: expected $2, got $3"; fi
}

echo "== From the nginx pod"
expect "nginx -> keycloak:8080" open   "$(tcp_curl deploy/nginx keycloak 8080)"
expect "nginx -> sample-app:5050" open   "$(tcp_curl deploy/nginx sample-app 5050)"
expect "nginx -> postgres:5432" closed "$(tcp_curl deploy/nginx postgres 5432)"
expect "nginx -> keycloak:9000" closed "$(tcp_curl deploy/nginx keycloak 9000)"

echo "== From the sample-app pod"
expect "sample-app -> keycloak:8080" open   "$(tcp_python deploy/sample-app keycloak 8080)"
expect "sample-app -> postgres:5432" closed "$(tcp_python deploy/sample-app postgres 5432)"
expect "sample-app -> keycloak:9000" closed "$(tcp_python deploy/sample-app keycloak 9000)"

echo "== From a pod with no rule in its favour"
expect "outsider -> keycloak:8080" closed "$(tcp_curl "pod/$PROBE" keycloak 8080)"
expect "outsider -> sample-app:5050" closed "$(tcp_curl "pod/$PROBE" sample-app 5050)"
expect "outsider -> postgres:5432" closed "$(tcp_curl "pod/$PROBE" postgres 5432)"
expect "outsider -> keycloak:9000" closed "$(tcp_curl "pod/$PROBE" keycloak 9000)"
expect "outsider -> nginx:8443" open   "$(tcp_curl "pod/$PROBE" nginx 8443)"

echo "== What nginx does for the outsider"
NGX_IP=$(kc get svc nginx -o jsonpath='{.spec.clusterIP}' 2>/dev/null)
if [ -z "$NGX_IP" ]; then
  bad "Service nginx not found"
else
  http_code() { kc exec "pod/$PROBE" -- curl -sk -o /dev/null --connect-timeout 4 -m 10 -w '%{http_code}' "$@" 2>/dev/null; }
  c=$(http_code --resolve "iam-admin.hospital.test:8443:$NGX_IP" "https://iam-admin.hospital.test:8443/")
  if [ "$c" = "403" ]; then ok "the admin name refuses an address outside nginx-admin-allow (HTTP 403)"; else bad "the admin name answered HTTP ${c:-none} to an address outside the allow-list (expected 403)"; fi
  c=$(http_code --resolve "iam.hospital.test:8443:$NGX_IP" "https://iam.hospital.test:8443/realms/hospital/.well-known/openid-configuration")
  if [ "$c" = "200" ]; then ok "the public name answers the same address (HTTP 200): the allow-list applies only to the admin name"; else bad "the public name answered HTTP ${c:-none} (expected 200)"; fi
  c=$(http_code --resolve "iam.hospital.test:8443:$NGX_IP" "https://iam.hospital.test:8443/admin/")
  if [ "$c" = "404" ]; then ok "the public name answers /admin/ with HTTP 404"; else bad "the public name answered /admin/ with HTTP ${c:-none} (expected 404)"; fi
  c=$(http_code -H "Host: unknown.example" "http://$NGX_IP:8080/")
  if [ "$c" = "000" ]; then ok "an unknown host name on port 8080 gets no answer"; else bad "an unknown host name on port 8080 got HTTP ${c:-none} (expected the connection to be closed)"; fi
fi

echo; echo "$PASS passed, $FAILS failed."
[ "$FAILS" -eq 0 ]
