#!/usr/bin/env bash
# Part 2, Phase 5: take a database backup now, by running the CronJob's Job once.
# Run from the repository root:  bash scripts/backup_now.sh
# Prints the Job's log. Exit status 1 if the backup failed.
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
CTX="kind-${KIND_CLUSTER_NAME}"; NS="${NAMESPACE}"
kc() { kubectl --context "$CTX" "$@"; }

if ! kc -n "$NS" get cronjob postgres-backup >/dev/null 2>&1; then echo "CronJob postgres-backup does not exist. Apply k8s/base first."; exit 1; fi
job="postgres-backup-manual-$(date -u +%Y%m%d-%H%M%S)"
kc -n "$NS" create job "$job" --from=cronjob/postgres-backup >/dev/null || exit 1
echo "Started job/$job"

state=""
for _ in $(seq 1 100); do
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
  echo "Backup finished."
  exit 0
fi
if [ -z "$state" ]; then echo "The job did not finish within five minutes: kubectl describe job/$job -n $NS"; else echo "The backup FAILED: kubectl describe job/$job -n $NS"; fi
exit 1
