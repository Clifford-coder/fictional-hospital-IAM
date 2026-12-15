#!/usr/bin/env bash
# Part 2, Phase 6: search every pod's log for things that must never be logged.
# Run from the repository root with the environment loaded (. scripts/k8s_env.sh):
#     bash scripts/check_logs_clean.sh
# Reads the whole log of every container in the namespace (and the previous container's log where a
# container restarted), looks for tokens, authorization codes, passwords, session cookies and the
# actual values of the secrets in .env, and reports counts. It never prints a matching value: a
# match is shown with the matched text replaced by [MATCH]. Exit status 1 if anything matched.
# For tests, LOG_FILES (a list of files) replaces the kubectl logs. Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ -z "${LOG_FILES:-}" ]; then
  if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
  set -a; . ./versions.env; [ -f .env ] && . ./.env; set +a
  CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
fi
umask 077
WORK=$(mktemp -d "${TMPDIR:-/tmp}/logcheck.XXXXXX") || exit 1
trap 'rm -rf "$WORK"' EXIT
PASS=0; FAIL=0
ok()   { printf '[ OK ] %s\n' "$*"; PASS=$((PASS+1)); }
bad()  { printf '[FAIL] %s\n' "$*"; FAIL=$((FAIL+1)); }
info() { printf '[info] %s\n' "$*"; }

# ---- collect the logs: one file per container, named pod.container[.previous] ----
if [ -n "${LOG_FILES:-}" ]; then
  for f in $LOG_FILES; do cp "$f" "$WORK/$(basename "$f")"; done
else
  pods=$(kubectl --context "$CTX" -n "$NS" get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}') || { echo "Could not list the pods."; exit 1; }
  for p in $pods; do
    for c in $(kubectl --context "$CTX" -n "$NS" get pod "$p" -o jsonpath='{.spec.containers[*].name}'); do
      kubectl --context "$CTX" -n "$NS" logs "$p" -c "$c" --tail=-1 >"$WORK/$p.$c" 2>/dev/null
      kubectl --context "$CTX" -n "$NS" logs "$p" -c "$c" --previous --tail=-1 >"$WORK/$p.$c.previous" 2>/dev/null
    done
  done
fi
find "$WORK" -type f -empty -delete 2>/dev/null
nfiles=$(find "$WORK" -type f | wc -l | tr -d ' ')
nlines=$(cat "$WORK"/* 2>/dev/null | wc -l | tr -d ' ')
if [ "$nfiles" -eq 0 ]; then echo "No log output could be read."; exit 1; fi
info "searching $nlines log lines from $nfiles container log(s)"

# check NAME PATTERN BENIGN
#   PATTERN  extended regular expression (case-insensitive)
#   BENIGN   text that contains the pattern but is harmless; removed before searching ("" for none)
check() {
  local name="$1" pattern="$2" benign="$3" total=0 f n shown=0
  for f in "$WORK"/*; do
    if [ -n "$benign" ]; then n=$(sed -E "s#($benign)##g" "$f" | grep -ciE "$pattern")
    else n=$(grep -ciE "$pattern" "$f"); fi
    n=${n:-0}
    if [ "$n" -gt 0 ]; then
      total=$((total+n))
      if [ "$shown" -lt 3 ]; then
        printf '       %s: %s line(s), for example: ...' "$(basename "$f")" "$n"
        if [ -n "$benign" ]; then sed -E "s#($benign)##g" "$f" | grep -ioE ".{0,50}($pattern)" | head -1 | sed -E "s/($pattern)/[MATCH]/I"
        else grep -ioE ".{0,50}($pattern)" "$f" | head -1 | sed -E "s/($pattern)/[MATCH]/I"; fi
        shown=$((shown+1))
      fi
    fi
  done
  if [ "$total" -eq 0 ]; then ok "no log line contains $name"; else bad "$total log line(s) contain $name"; fi
}

check "access_token"                  'access_token' 'access_token_expiration_time=\\?"[0-9]+\\?"'
# Keycloak's own event lines name the event (type="REFRESH_TOKEN"), the grant (grant_type="refresh_token") and
# describe the token (refresh_token_type, refresh_token_id, age_of_refresh_token, access_token_expiration_time, each a
# type, an identifier or a number of seconds) without holding it.
check "refresh_token (as a value)"    'refresh_token' 'refresh_token_(type|id|provider_id)|age_of_refresh_token=\\?"[0-9]+\\?"|type=\\?"REFRESH_TOKEN[A-Z_]*\\?"|grant_type=\\?"refresh_token\\?"'
check "id_token (id_token_hint)"      'id_token' ''
check "an authorization code (code=)" '(^|[^A-Za-z_])code=' ''
check "client_secret"                 'client_secret' 'client_secret_(basic|post|jwt)'
# A request for one of the login theme's static files (GET /resources/.../passwordVisibility.js, say) names a
# file, not a value; only that exact form is set aside.
check "password as a field or value"  'password' 'UPDATE_PASSWORD|(credential|grant)_type=\\?"password\\?"|[A-Za-z]*PasswordPolicy[A-Za-z]*|password-blacklists|passwords=[0-9]+|hospital-blocklist|password-blocklist|DenylistPassword[A-Za-z]*|invalid_password[a-z_]*|GET /resources/[A-Za-z0-9_./-]+\.(js|css|svg|png|ico|woff2?|map|json)'
check "a JSON web token"              'eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.' ''
check "a bearer credential"           'Bearer [A-Za-z0-9._~+/=-]{20,}' ''
check "an Authorization header"       'Authorization: ' ''
check "a session cookie"              'KEYCLOAK_(SESSION|IDENTITY)|hospital_demo_session=' ''

# ---- the actual values of the secrets in .env ----
if [ -n "${LOG_FILES:-}" ] && [ -z "${SECRET_VARS_FOR_TEST:-}" ]; then
  info "secret values: skipped (test mode)"
else
  leaked=""
  checked=0
  for v in ${SECRET_VARS_FOR_TEST:-EHR_CLIENT_SECRET WIKI_CLIENT_SECRET DASHBOARD_CLIENT_SECRET KEYCLOAK_DB_PASSWORD POSTGRES_PASSWORD APP_SECRET_KEY DEMO_USER_PASSWORD KC_AUTOMATION_CLIENT_SECRET KC_BOOTSTRAP_ADMIN_PASSWORD}; do
    eval "val=\${$v:-}"
    [ -n "$val" ] || continue
    checked=$((checked+1))
    printf '%s\n' "$val" >"$WORK/.pattern"
    if cat "$WORK"/* 2>/dev/null | grep -qFf "$WORK/.pattern"; then leaked="$leaked $v"; fi
  done
  rm -f "$WORK/.pattern"
  if [ -n "$leaked" ]; then bad "the value of$leaked appears in a log (the value is not shown)"; else ok "none of the $checked secret values from .env appears in any log"; fi
fi

echo
echo "$PASS passed, $FAIL failed."
[ "$FAIL" -eq 0 ]
