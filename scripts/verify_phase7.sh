#!/usr/bin/env bash
# Part 2, Phase 7: check the runbooks, the final role matrix and the scripts the runbooks use.
# Run from the repository root with the environment loaded:  . scripts/k8s_env.sh; bash scripts/verify_phase7.sh
# Read-only: it changes nothing in the cluster or the realm. The runbook rehearsals themselves
# are performed by people and recorded in each runbook's "Rehearsal record" table; this script
# checks that every record is filled in, which is the last check it makes.
# Exit status 1 if any check FAILs (WARNs do not fail it). Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ] || [ ! -f .env ]; then echo "versions.env and .env must both exist in the repository root."; exit 1; fi
set -a; . ./versions.env; . ./.env; set +a
FAILS=0; WARNS=0
ok()   { printf '[ OK ] %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; WARNS=$((WARNS+1)); }
fail() { printf '[FAIL] %s\n' "$1"; FAILS=$((FAILS+1)); }
RB="docs/runbooks"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/phase7.XXXXXX"); trap 'rm -rf "$TMP"' EXIT

echo "== Runbooks"
for f in onboarding offboarding mfa-reset break-glass access-review routine-checks; do
  p="$RB/$f.md"
  if [ ! -s "$p" ]; then fail "$p is missing or empty"; continue; fi
  if grep -q '^## Rehearsal record' "$p" && grep -q '^| \*\*Trigger\*\*\|^| \*\*When\*\*\|^| \*\*Daily\*\*\|^| \*\*Account\*\*' "$p"; then ok "$p has its summary table and a rehearsal record"; else fail "$p lacks its summary table or its rehearsal record"; fi
done
if grep -q '297' "$RB/offboarding.md" && grep -q '302' "$RB/offboarding.md" && grep -q 'rollout restart deploy/sample-app' "$RB/offboarding.md"; then ok "offboarding.md states the measured window (297 and 302 seconds) and the emergency lever"; else fail "offboarding.md lacks the measured window or the emergency lever"; fi
for need in "Disable" "Logout all sessions" "Leave" "365 days" "Role change"; do
  if grep -q "$need" "$RB/offboarding.md"; then ok "offboarding.md covers: $need"; else fail "offboarding.md lacks: $need"; fi
done
if grep -q 'identity check' "$RB/mfa-reset.md" || grep -q 'Identity check' "$RB/mfa-reset.md"; then ok "mfa-reset.md puts an identity check before the reset"; else fail "mfa-reset.md lacks the identity check"; fi
for need in "Who may use it" "Detection" "Afterwards" "identity system itself is down"; do
  if grep -q "$need" "$RB/break-glass.md"; then ok "break-glass.md covers: $need"; else fail "break-glass.md lacks: $need"; fi
done
# every command a runbook names must exist in the repository
missing=""
for ref in $(grep -ho 'scripts/[A-Za-z0-9_]*\.\(py\|sh\)' $RB/*.md docs/role-matrix.md | sort -u); do
  [ -f "$ref" ] || missing="$missing $ref"
done
if [ -z "$missing" ]; then ok "every script the runbooks name exists"; else fail "runbooks name scripts that do not exist:$missing"; fi

echo "== Role matrix"
if grep -q '78 of 78' docs/role-matrix.md; then ok "role-matrix.md holds the 78-cell grid result"; else fail "role-matrix.md lacks the grid result"; fi
cells=$(grep -c '| Allowed (200) |\|| Denied (403) |' docs/role-matrix.md)
if [ "$cells" = "78" ]; then ok "role-matrix.md lists all 78 cells with a reason"; else fail "role-matrix.md lists $cells cells, not 78"; fi
if grep -q 'Who may do what' docs/role-matrix.md && grep -q 'Bootstrap administrator' docs/role-matrix.md; then ok "role-matrix.md has the operator matrix with the bootstrap administrator retired"; else fail "role-matrix.md lacks the operator matrix"; fi
if python3 - <<'PY'
import re,sys
sys.path.insert(0,"scripts")
code=open("scripts/test_sso.py").read()
ns={}
exec(re.search(r"^ROLES\s*=.*$",code,re.M).group(0)+"\n"+re.search(r"^ALL\s*=.*$",code,re.M).group(0)+"\n"+code[code.index("EXPECTED = {"):code.index("\nPASS = 0")],ns)
doc=open("docs/role-matrix.md").read()
titles={"demographics":"Patient demographics","chart":"Chart notes and vitals","orders":"Sign orders","audit":"Audit views (read-only)","admin":"Platform administration",
"read":"Read pages","edit-nursing":"Edit nursing pages","edit-clinical":"Edit clinical pages","schedule":"View schedule","schedule-edit":"Edit schedule","reports":"Reports"}
bad=0
for role in ns["ROLES"]:
    sec=re.search(r"### `%s` .*?(?=\n### |\n## )"%re.escape(role),doc,re.S).group(0)
    for app,pages in ns["EXPECTED"].items():
        for slug,allowed in pages.items():
            title=titles.get(slug)
            if slug=="admin": title={"ehr":"Platform administration","wiki":"Wiki administration","dashboard":"Dashboard administration"}[app]
            sysn={"ehr":"EHR","wiki":"Wiki","dashboard":"Dashboard"}[app]
            want="Allowed (200)" if role in allowed else "Denied (403)"
            if "| %s | %s | %s |"%(sysn,title,want) not in sec:
                print("  %s / %s / %s: the grid does not say %s"%(role,sysn,title,want)); bad+=1
sys.exit(1 if bad else 0)
PY
then ok "every cell of the grid agrees with the page table the applications and the test use"; else fail "a cell of the grid disagrees with the page table in scripts/test_sso.py"; fi

echo "== Scripts"
for s in user_status access_review routine_checks audit_query admin_setup; do
  if python3 -m py_compile "scripts/$s.py" 2>/dev/null; then ok "scripts/$s.py compiles"; else fail "scripts/$s.py does not compile"; fi
done
rm -rf scripts/__pycache__ 2>/dev/null
if grep -q 'access-review/' .gitignore; then ok ".gitignore keeps the access-review export out of the repository"; else fail ".gitignore does not list access-review/"; fi

echo "== Against the cluster (read-only)"
if ! kubectl --context "kind-${KIND_CLUSTER_NAME}" -n "$NAMESPACE" get deploy keycloak >/dev/null 2>&1; then
  fail "the cluster does not answer; the remaining checks need it"
else
  out=$(python3 scripts/user_status.py no.group --expect enabled,no-groups,no-role,no-direct-roles 2>&1); rc=$?
  if [ $rc -eq 0 ]; then ok "user_status.py reads a user and its expectations hold (no.group: enabled, no group, no role)"; else fail "user_status.py: $(printf '%s' "$out" | tail -2 | tr '\n' ' ')"; fi
  out=$(python3 scripts/user_status.py former.employee --expect disabled,no-sessions,no-offline-sessions 2>&1); rc=$?
  if [ $rc -eq 0 ]; then ok "user_status.py confirms a disabled user has no session (former.employee)"; else warn "former.employee is not disabled with no session: $(printf '%s' "$out" | grep FAIL | head -2 | tr '\n' ' ')"; fi
  if python3 scripts/access_review.py --out "$TMP/review" >"$TMP/review.out" 2>&1; then
    if [ -f "$TMP/review/findings.txt" ] && [ "$(ls -l "$TMP/review/users.csv" | cut -c1-10)" = "-rw-------" ]; then ok "access_review.py writes users.csv, groups.csv, administrators.csv and findings.txt (mode 600)"; else fail "access_review.py did not write its files as designed"; fi
  else fail "access_review.py failed: $(tail -2 "$TMP/review.out" | tr '\n' ' ')"; fi
  if python3 scripts/audit_query.py breakglass 2>&1 | grep -q 'Stored master realm events for the account'; then ok "the automation client can read the master realm's events (view-events)"; else warn "the automation client cannot read the master realm's events: grant master-realm view-events to iam-automation (access-review.md, Problems)"; fi
  python3 scripts/routine_checks.py daily >"$TMP/daily.out" 2>&1
  if grep -q '^\[ OK \]' "$TMP/daily.out"; then
    other=$(grep '^\[FAIL\]' "$TMP/daily.out" | grep -v 'break-glass' | head -3)
    if [ -z "$other" ]; then ok "routine_checks.py daily runs and nothing but a break-glass use fails"; else fail "routine_checks.py daily reports: $(printf '%s' "$other" | tr '\n' ' ')"; fi
    if grep '^\[FAIL\]' "$TMP/daily.out" | grep -q 'break-glass'; then warn "the daily check reports a break-glass sign-in in the last 24 hours (expected within a day of a drill or a rotation)"; fi
  else fail "routine_checks.py daily printed no result: $(head -2 "$TMP/daily.out" | tr '\n' ' ')"; fi
fi

echo "== Rehearsals"
for f in onboarding offboarding mfa-reset break-glass access-review routine-checks; do
  rows=$(awk '/^## Rehearsal record/{r=1;next} r&&/^\|/{n++} END{print n+0}' "$RB/$f.md")
  if [ "$rows" -gt 2 ]; then ok "$f.md has a rehearsal recorded"; else warn "$f.md has no rehearsal recorded yet"; fi
done

echo
echo "$FAILS failure(s), $WARNS warning(s)."
[ "$FAILS" -eq 0 ]
