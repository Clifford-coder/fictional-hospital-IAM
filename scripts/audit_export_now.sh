#!/usr/bin/env bash
# Part 2, Phase 6: export the pod logs to the audit archive now, by running the CronJob's Job once.
# Run from the repository root:  bash scripts/audit_export_now.sh
# Do this before anything that replaces a pod (an upgrade, a restore, a rollout restart): a pod's log
# is lost when the pod is deleted, and the hourly export cannot have copied what was written after
# the last run. Prints the Job's log. Exit status 1 if the export failed. Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
kc() { kubectl --context "$CTX" "$@"; }

if ! kc -n "$NS" get cronjob audit-export >/dev/null 2>&1; then echo "CronJob audit-export does not exist. Apply k8s/base first."; exit 1; fi
job="audit-export-manual-$(date -u +%Y%m%d-%H%M%S)"
kc -n "$NS" create job "$job" --from=cronjob/audit-export >/dev/null || exit 1
echo "Started job/$job"

state=""
for _ in $(seq 1 60); do
  ok=$(kc -n "$NS" get job "$job" -o jsonpath='{.status.succeeded}' 2>/dev/null)
  failed=$(kc -n "$NS" get job "$job" -o jsonpath='{.status.conditions[?(@.type=="Failed")].status}' 2>/dev/null)
  if [ "$ok" = "1" ]; then state=ok; break; fi
  if [ "$failed" = "True" ]; then state=failed; break; fi
  sleep 3
done
echo "---- log ----"
kc -n "$NS" logs "job/$job" 2>&1 | sed 's/^/  /'
echo "-------------"
if [ "$state" = "ok" ]; then
  kc -n "$NS" delete job "$job" --wait=false >/dev/null 2>&1
  echo "Export finished."
  exit 0
fi
if [ -z "$state" ]; then echo "The job did not finish within three minutes: kubectl describe job/$job -n $NS"; else echo "The export FAILED: kubectl describe job/$job -n $NS"; fi
exit 1
