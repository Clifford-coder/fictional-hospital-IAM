#!/usr/bin/env bash
# Part 2, Phase 2: prove that the cluster really enforces NetworkPolicy.
# Run from the repository root:  bash scripts/test_netpol.sh
# It creates a throwaway namespace with two pods, then checks three things in order:
#   1. with no policy, the client can reach the server
#   2. after a deny-all-ingress policy is applied to the server, the client can NOT reach it
#   3. after an allow rule for the client is added, the client can reach it again
# A cluster that accepts policies without enforcing them fails at check 2.
# The namespace is deleted when the script ends. Exit status 1 if any check fails.
# Written for bash 3.2 (macOS) and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env not found; run from the repository root."; exit 1; fi
# shellcheck disable=SC1091
. ./versions.env
CTX="kind-${KIND_CLUSTER_NAME}"
NS=netpol-test
PASS=0; FAILS=0
ok()  { printf '[ OK ] %s\n' "$1"; PASS=$((PASS+1)); }
bad() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
kc()  { kubectl --context "$CTX" "$@"; }

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then
  echo "kubectl has no context named $CTX. Create the cluster first."; exit 1
fi
cleanup() { kc delete namespace "$NS" --wait=false >/dev/null 2>&1; }
trap cleanup EXIT

kc delete namespace "$NS" --wait=true >/dev/null 2>&1      # leftover from an earlier run, if any
kc create namespace "$NS" >/dev/null || { echo "Could not create namespace $NS."; exit 1; }
kc -n "$NS" run server --image="$NGINX_IMAGE" --labels=app=server --port=8080 >/dev/null
kc -n "$NS" run client --image="$NGINX_IMAGE" --labels=app=client --command -- sleep 3600 >/dev/null
echo "Waiting for the two test pods (the first start pulls the image)..."
if ! kc -n "$NS" wait --for=condition=Ready pod/server pod/client --timeout=240s >/dev/null 2>&1; then
  bad "the test pods did not become Ready (check the node can pull $NGINX_IMAGE)"
  echo; echo "$PASS passed, $FAILS failed."; exit 1
fi
IP=$(kc -n "$NS" get pod server -o jsonpath='{.status.podIP}')
reach() { kc -n "$NS" exec client -- wget -q -T 4 -O /dev/null "http://$IP:8080/" >/dev/null 2>&1; }

# 1. baseline
reached=0
for i in 1 2 3 4 5; do if reach; then reached=1; break; fi; sleep 2; done
if [ "$reached" = 1 ]; then ok "before any policy: the client reaches the server"; else bad "before any policy: the client cannot reach the server (network problem, not a policy result)"; fi

# 2. deny
cat <<YAML | kc -n "$NS" apply -f - >/dev/null
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: deny-all-ingress
spec:
  podSelector:
    matchLabels:
      app: server
  policyTypes:
    - Ingress
YAML
blocked=0
for i in 1 2 3 4 5 6; do if ! reach; then blocked=1; break; fi; sleep 2; done
if [ "$blocked" = 1 ]; then ok "after deny-all-ingress: the connection is blocked (policy is enforced)"; else bad "after deny-all-ingress the client STILL reaches the server: this cluster does not enforce NetworkPolicy"; fi

# 3. allow
cat <<YAML | kc -n "$NS" apply -f - >/dev/null
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-client
spec:
  podSelector:
    matchLabels:
      app: server
  policyTypes:
    - Ingress
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: client
      ports:
        - port: 8080
YAML
reached=0
for i in 1 2 3 4 5 6; do if reach; then reached=1; break; fi; sleep 2; done
if [ "$reached" = 1 ]; then ok "after allow-client: access returns (policies are selective, not just broken networking)"; else bad "after allow-client the client still cannot reach the server"; fi

echo; echo "$PASS passed, $FAILS failed."
[ "$FAILS" -eq 0 ]
