#!/usr/bin/env bash
# Part 2, Phase 6: prove what each Kubernetes role may and may not do, with `kubectl auth can-i --as`.
# Run from the repository root with the cluster up:  bash scripts/test_rbac.sh
# Each line below states one right and the answer it must get. Impersonation is allowed for the
# cluster administrator that runs this (kubectl auth can-i --as ... --as-group ...), so no real
# credentials for the test people are needed. With --markdown the same results are printed as a
# Markdown table, for the role document. Exit status 1 if any answer differs from the expectation.
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
MARKDOWN=0; [ "${1:-}" = "--markdown" ] && MARKDOWN=1

# The people and accounts under test: label | --as value | --as-group value (empty for none)
VIEWER="a member of iam-viewers|vera.viewer|iam-viewers"
OPERATOR="a member of iam-operators|olga.operator|iam-operators"
NOBODY="a person in no group|nina.nobody|"
EXPORTER="the audit exporter's ServiceAccount|system:serviceaccount:${NS}:audit-exporter|"
BACKUP="the backup Job's ServiceAccount|system:serviceaccount:${NS}:postgres-backup|"

# who | verb | resource | expected (yes/no) | namespace override (optional)
CASES="
VIEWER|get|pods|yes
VIEWER|list|pods|yes
VIEWER|get|pods/log|yes
VIEWER|list|events|yes
VIEWER|get|deployments.apps|yes
VIEWER|get|statefulsets.apps|yes
VIEWER|get|configmaps|yes
VIEWER|get|cronjobs.batch|yes
VIEWER|get|networkpolicies.networking.k8s.io|yes
VIEWER|get|secrets|no
VIEWER|list|secrets|no
VIEWER|watch|secrets|no
VIEWER|create|pods/exec|no
VIEWER|create|pods/portforward|no
VIEWER|delete|pods|no
VIEWER|patch|deployments.apps|no
VIEWER|create|jobs.batch|no
VIEWER|get|pods|no|kube-system
OPERATOR|get|pods|yes
OPERATOR|get|pods/log|yes
OPERATOR|list|events|yes
OPERATOR|get|cronjobs.batch|yes
OPERATOR|patch|deployments.apps|yes
OPERATOR|patch|statefulsets.apps|yes
OPERATOR|create|jobs.batch|yes
OPERATOR|delete|jobs.batch|yes
OPERATOR|get|secrets|no
OPERATOR|list|secrets|no
OPERATOR|create|secrets|no
OPERATOR|create|pods/exec|no
OPERATOR|create|pods/portforward|no
OPERATOR|create|pods|no
OPERATOR|delete|pods|no
OPERATOR|delete|deployments.apps|no
OPERATOR|update|configmaps|no
OPERATOR|create|rolebindings.rbac.authorization.k8s.io|no
OPERATOR|patch|deployments.apps|no|kube-system
NOBODY|get|pods|no
NOBODY|get|secrets|no
EXPORTER|get|pods|yes
EXPORTER|list|pods|yes
EXPORTER|get|pods/log|yes
EXPORTER|get|secrets|no
EXPORTER|get|configmaps|no
EXPORTER|create|pods/exec|no
EXPORTER|create|jobs.batch|no
EXPORTER|delete|pods|no
BACKUP|get|pods|no
BACKUP|get|secrets|no
"

if ! kubectl --context "$CTX" get namespace "$NS" >/dev/null 2>&1; then echo "Cannot reach namespace $NS in context $CTX."; exit 1; fi
pass=0; fail=0
if [ "$MARKDOWN" -eq 1 ]; then
  echo "| Who | Action | Resource | Namespace | Allowed |"
  echo "|---|---|---|---|---|"
else
  printf '%-40s %-8s %-46s %-12s %-9s %s\n' "who" "verb" "resource" "namespace" "expected" "result"
fi
echo "$CASES" | while IFS='|' read -r who verb resource expected ns; do
  [ -n "$who" ] || continue
  eval "spec=\$$who"
  label=${spec%%|*}; rest=${spec#*|}; as=${rest%%|*}; group=${rest#*|}
  nsarg=${ns:-$NS}
  args=(--context "$CTX" auth can-i "$verb" "$resource" -n "$nsarg" --as "$as")
  [ -n "$group" ] && args+=(--as-group "$group")
  answer=$(kubectl "${args[@]}" 2>/dev/null | head -1)
  case "$answer" in yes|no) ;; *) answer="error";; esac
  if [ "$answer" = "$expected" ]; then verdict="ok"; else verdict="DIFFERS"; fi
  if [ "$MARKDOWN" -eq 1 ]; then
    echo "| $label | $verb | \`$resource\` | $nsarg | $answer |"
  else
    printf '%-40s %-8s %-46s %-12s %-9s %s\n' "$label" "$verb" "$resource" "$nsarg" "$expected" "$answer ($verdict)"
  fi
  [ "$verdict" = "ok" ] || echo "DIFFERS" >> "${TMPDIR:-/tmp}/rbac-differs.$$"
done
if [ -f "${TMPDIR:-/tmp}/rbac-differs.$$" ]; then
  n=$(wc -l < "${TMPDIR:-/tmp}/rbac-differs.$$" | tr -d ' '); rm -f "${TMPDIR:-/tmp}/rbac-differs.$$"
  echo; echo "$n answer(s) differ from the expectation."; exit 1
fi
echo; echo "Every answer matches the expectation."
