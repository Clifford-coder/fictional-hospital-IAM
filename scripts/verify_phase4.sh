#!/usr/bin/env bash
# Part 2, Phase 4: check the sample application, the nginx proxy with TLS, and the network
# isolation. Run from the repository root:  bash scripts/verify_phase4.sh
# Read-only except for one throwaway pod (created and removed by scripts/test_isolation.sh).
# It sends HTTPS requests from this computer to the three public names, so /etc/hosts must map
# them to 127.0.0.1 and cluster-ca.pem (the local CA from Phase 2) must be in the repository
# root. It does not sign anyone in: scripts/test_sso.py does that.
# Exit status 1 if any check FAILs (WARNs do not fail it). Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env not found; run from the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
CA=cluster-ca.pem
FAILS=0; WARNS=0
ok()   { printf '[ OK ] %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; WARNS=$((WARNS+1)); }
fail() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
info() { printf '[INFO] %s\n' "$1"; }
kc()   { kubectl --context "$CTX" "$@"; }
cu()   { curl -s --max-time 15 --cacert "$CA" "$@"; }

if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx "$CTX"; then echo "kubectl has no context named $CTX."; exit 1; fi
if [ ! -f "$CA" ]; then echo "$CA not found in the repository root (the local CA exported in Phase 2)."; exit 1; fi

echo "== Manifests and pinned images"
ma=$(grep -E '^[[:space:]]+image:' k8s/base/app.yaml | awk '{print $2}')
if [ -n "${APP_LOCAL_IMAGE:-}" ] && [ "$ma" = "$APP_LOCAL_IMAGE" ]; then ok "app.yaml uses APP_LOCAL_IMAGE from versions.env ($ma)"; else fail "app.yaml image '$ma' differs from APP_LOCAL_IMAGE '${APP_LOCAL_IMAGE:-unset}'"; fi
mn=$(grep -E '^[[:space:]]+image:' k8s/base/nginx.yaml | awk '{print $2}')
if [ "$mn" = "$NGINX_IMAGE" ]; then ok "nginx.yaml uses NGINX_IMAGE from versions.env (pinned by digest)"; else fail "nginx.yaml image '$mn' differs from NGINX_IMAGE '$NGINX_IMAGE'"; fi
warnings=$(kc apply --dry-run=server -f k8s/base/app.yaml -f k8s/base/nginx.yaml -f k8s/base/networkpolicies.yaml 2>&1 | grep -c 'would violate')
if [ "$warnings" = "0" ]; then ok "both new workloads meet the 'restricted' Pod Security level (no admission warnings)"; else fail "the API server warns that a workload misses the 'restricted' level"; fi
if docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images 2>/dev/null | grep -q "${APP_LOCAL_IMAGE%%:*}"; then ok "the node has image ${APP_LOCAL_IMAGE}"; else warn "could not confirm that the node holds ${APP_LOCAL_IMAGE} (docker exec ... crictl images)"; fi

echo "== Workloads"
for d in sample-app nginx; do
  st=$(kc -n "$NS" get deployment "$d" -o jsonpath='{.status.readyReplicas}/{.spec.replicas}' 2>/dev/null)
  if [ "$st" = "1/1" ]; then ok "Deployment $d is ready (1/1)"; else fail "Deployment $d reads '${st:-not found}' (expected 1/1)"; fi
  rs=$(kc -n "$NS" get pods -l "app.kubernetes.io/name=$d" -o jsonpath='{.items[0].status.containerStatuses[0].restartCount}' 2>/dev/null)
  if [ "${rs:-x}" = "0" ]; then ok "$d has not restarted (the kubelet's probes get through the network policies)"; else warn "$d restarted ${rs:-?} time(s); see: kubectl logs deploy/$d --previous"; fi
  ro=$(kc -n "$NS" get deployment "$d" -o jsonpath='{.spec.template.spec.containers[0].securityContext.readOnlyRootFilesystem}' 2>/dev/null)
  if [ "$ro" = "true" ]; then ok "$d runs with a read-only root filesystem"; else fail "$d does not set readOnlyRootFilesystem"; fi
  nr=$(kc -n "$NS" get deployment "$d" -o jsonpath='{.spec.template.spec.securityContext.runAsNonRoot}' 2>/dev/null)
  if [ "$nr" = "true" ]; then ok "$d runs as a non-root user"; else fail "$d does not set runAsNonRoot"; fi
done

echo "== Services and exposure"
np=$(kc -n "$NS" get svc nginx -o jsonpath='{.spec.type} {.spec.ports[*].nodePort} {.spec.externalTrafficPolicy}' 2>/dev/null)
if [ "$np" = "NodePort 30443 30080 Local" ]; then ok "Service nginx is a NodePort on 30443 and 30080 (externalTrafficPolicy Local)"; else fail "Service nginx reads '${np:-not found}' (expected: NodePort 30443 30080 Local)"; fi
others=$(kc -n "$NS" get svc -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.type}{"\n"}{end}' 2>/dev/null | grep -v '^nginx ' | grep -v ' ClusterIP$')
if [ -z "$others" ]; then ok "every other Service is a ClusterIP: nothing but nginx is exposed on the node"; else fail "these Services are exposed beyond the cluster: $(echo "$others" | tr '\n' ';')"; fi
sp=$(kc -n "$NS" get svc sample-app -o jsonpath='{.spec.ports[*].port}' 2>/dev/null)
if [ "$sp" = "5050" ]; then ok "Service sample-app exposes port 5050 only"; else fail "Service sample-app ports read '${sp:-not found}'"; fi
if docker port "${KIND_CLUSTER_NAME}-control-plane" 2>/dev/null | grep -q '30443/tcp -> 127.0.0.1:443'; then ok "the node publishes 30443 on 127.0.0.1:443 only (not on the network)"; else warn "could not confirm the published ports (docker port ${KIND_CLUSTER_NAME}-control-plane)"; fi

echo "== Network policies"
for p in default-deny-ingress allow-nginx-from-anywhere allow-app-from-nginx allow-keycloak-from-nginx-and-app allow-postgres-from-keycloak; do
  if kc -n "$NS" get networkpolicy "$p" >/dev/null 2>&1; then ok "NetworkPolicy $p exists"; else fail "NetworkPolicy $p is missing"; fi
done

echo "== TLS and proxy behaviour, seen from this computer"
iss=$(cu https://iam.hospital.test/realms/hospital/.well-known/openid-configuration | python3 -c 'import sys,json; print(json.load(sys.stdin)["issuer"])' 2>/dev/null)
if [ "$iss" = "https://iam.hospital.test/realms/hospital" ]; then ok "https://iam.hospital.test answers, the certificate verifies against $CA, and the issuer is $iss"; else fail "https://iam.hospital.test did not answer with the expected discovery document (issuer '${iss:-none}')"; fi
served=$(echo | openssl s_client -connect iam.hospital.test:443 -servername iam.hospital.test 2>/dev/null | openssl x509 -noout -fingerprint -sha256 2>/dev/null)
stored=$(kc -n "$NS" get secret hospital-tls -o jsonpath='{.data.tls\.crt}' 2>/dev/null | base64 -d 2>/dev/null | openssl x509 -noout -fingerprint -sha256 2>/dev/null)
if [ -n "$served" ] && [ "$served" = "$stored" ]; then ok "nginx serves the certificate stored in Secret hospital-tls"; else fail "the served certificate does not match Secret hospital-tls (served: '${served:-none}')"; fi
tlsv=$(echo | openssl s_client -connect iam.hospital.test:443 -servername iam.hospital.test 2>/dev/null | grep -Eo 'TLSv1\.[0-3]' | head -1)
case "$tlsv" in TLSv1.2|TLSv1.3) ok "the connection negotiated $tlsv";; *) fail "the connection negotiated '${tlsv:-nothing}' (expected TLSv1.2 or TLSv1.3)";; esac
red=$(curl -s --max-time 15 -o /dev/null -w '%{http_code} %{redirect_url}' http://iam.hospital.test/realms/hospital)
if [ "$red" = "301 https://iam.hospital.test/realms/hospital" ]; then ok "plain HTTP is redirected to HTTPS (301)"; else fail "plain HTTP answered '$red' (expected: 301 https://iam.hospital.test/realms/hospital)"; fi
for path in /admin/ /admin/master/console/ /realms/master /realms/master/.well-known/openid-configuration; do
  c=$(cu -o /dev/null -w '%{http_code}' "https://iam.hospital.test$path")
  if [ "$c" = "404" ]; then ok "the public name answers $path with 404"; else fail "the public name answered $path with HTTP ${c:-none} (expected 404)"; fi
done
c=$(cu -o /dev/null -w '%{http_code}' https://iam-admin.hospital.test/)
case "$c" in
  200|302|303) ok "the admin name answers this computer (HTTP $c): its address is inside nginx-admin-allow";;
  403) fail "the admin name refuses this computer (HTTP 403): the address nginx sees for it is outside nginx-admin-allow in k8s/base/nginx.yaml";;
  *) fail "the admin name answered HTTP ${c:-none}";;
esac
miss=$(cu https://iam-admin.hospital.test/realms/master/.well-known/openid-configuration | python3 -c 'import sys,json; print(json.load(sys.stdin)["issuer"])' 2>/dev/null)
if [ "$miss" = "https://iam-admin.hospital.test/realms/master" ]; then ok "the master realm uses the admin name (its issuer is $miss)"; else fail "the master realm's issuer is '${miss:-unreadable}': run scripts/set_admin_frontend_url.py"; fi
hdr=$(cu -D - -o /dev/null https://iam.hospital.test/realms/hospital/account | tr -d '\r')
n=$(printf '%s\n' "$hdr" | grep -ic '^strict-transport-security:')
if [ "$n" = "1" ]; then ok "the public name sends exactly one Strict-Transport-Security header"; else fail "the public name sends $n Strict-Transport-Security headers (expected 1)"; fi
sv=$(printf '%s\n' "$hdr" | grep -i '^server:' | tr -d ' ' | tr 'A-Z' 'a-z')
if [ "$sv" = "server:nginx" ]; then ok "the Server header does not reveal a version"; else fail "the Server header reads '${sv:-missing}' (expected: nginx)"; fi
ahdr=$(cu -D - -o /dev/null https://apps.hospital.test/ | tr -d '\r')
if printf '%s\n' "$ahdr" | grep -qi '^content-security-policy:' && printf '%s\n' "$ahdr" | grep -qi '^x-content-type-options: nosniff'; then ok "the applications' name sends Content-Security-Policy and X-Content-Type-Options"; else fail "the applications' name lacks a security header"; fi
h=$(cu https://apps.hospital.test/healthz)
if printf '%s' "$h" | grep -q '"ok"'; then ok "the sample application answers through the proxy (/healthz)"; else fail "https://apps.hospital.test/healthz did not answer ok"; fi
u=$(curl -s --max-time 15 --cacert "$CA" -o /dev/null -w '%{http_code}' --resolve unknown.hospital.test:443:127.0.0.1 https://unknown.hospital.test/ 2>/dev/null)
if [ "$u" = "000" ]; then ok "a TLS request for an unknown name is refused during the handshake"; else fail "an unknown name answered HTTP $u (expected the handshake to be refused)"; fi
if curl -s --max-time 4 -o /dev/null http://iam.hospital.test:9000/ 2>/dev/null; then fail "port 9000 answers from this computer"; else ok "Keycloak's management port 9000 is not reachable from this computer"; fi

echo "== Proxy log"
nlog=$(kc -n "$NS" logs deploy/nginx --tail=-1 2>/dev/null)
leak=$(printf '%s\n' "$nlog" | grep -cE 'code=|session_code|id_token_hint|state=')
if [ -n "$nlog" ] && [ "$leak" = "0" ]; then ok "the proxy log holds no query strings (no authorization codes or ID tokens)"; elif [ -z "$nlog" ]; then fail "no nginx log output could be read"; else fail "$leak proxy log line(s) contain an authorization code, state or id_token_hint"; fi
# A refused request to the admin name is logged at error level ("access forbidden by rule"); it is
# the allow-list working, not a fault, so it is not counted.
errs=$(printf '%s\n' "$nlog" | grep -E '\[(emerg|alert|crit|error)\]' | grep -vc 'access forbidden by rule')
if [ "$errs" = "0" ]; then ok "the nginx error log has no errors (refusals by the admin allow-list are not errors)"; else warn "$errs error line(s) in the nginx log: kubectl logs deploy/nginx | grep -E '\\[(emerg|alert|crit|error)\\]'"; fi
last=$(printf '%s\n' "$nlog" | grep '"iam.hospital.test"' | tail -1 | awk '{print $2}')
[ -n "$last" ] && info "nginx logs the address $last for the requests from this computer (this is the address Keycloak's audit events will carry)"

echo "== Network isolation"
if bash scripts/test_isolation.sh >/tmp/isolation.out 2>&1; then ok "the isolation checks pass (scripts/test_isolation.sh): $(tail -1 /tmp/isolation.out)"; else fail "the isolation checks failed:"; sed 's/^/       /' /tmp/isolation.out; fi
rm -f /tmp/isolation.out

echo; echo "$FAILS failure(s), $WARNS warning(s)."
[ "$FAILS" -eq 0 ]
