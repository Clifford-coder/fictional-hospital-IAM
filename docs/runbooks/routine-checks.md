# Runbook: daily and weekly checks

What the administrator on duty looks at so that a failing backup, a filling disk, an expiring
certificate or an unexplained administrator action is found within a day and not at the
moment it is needed.

| | |
|---|---|
| **Daily** | Every working day before 09:30, by the administrator on duty. About five minutes |
| **Weekly** | Monday, by the administrator on duty, after the daily checks. About ten minutes |
| **Audit-log review** | Daily skim by the administrator on duty; weekly review by a person who is **not** named in the administrator events being read (the Compliance Officer's delegate); quarterly in the access review |
| **Result** | Every line is `[ OK ]`, or each `[WARN]` and `[FAIL]` has an action in the log of the check |

## Running the checks

```bash
. scripts/k8s_env.sh
python3 scripts/routine_checks.py daily
python3 scripts/routine_checks.py weekly      # on Mondays; includes the daily checks
```

The script only reads. Each line starts with `[ OK ]`, `[WARN]`, `[FAIL]` or `[info]`. The
exit status is 1 if any line is `[FAIL]`. Write the date, your name and the result in the
checks log (a ticket per month is enough), and for each non-`OK` line what was done.

## Daily checks

| Line says | Meaning | Action |
|---|---|---|
| `N of M pod(s) not Running and Ready` | A workload is down or starting | `k -n hospital-iam describe pod NAME` and `k -n hospital-iam logs NAME`. A Keycloak or PostgreSQL pod down for more than a few minutes is an outage: `break-glass.md`, section 5 |
| `workload(s) not serving: keycloak is scaled to zero` (or `has 0 of 1 replica(s) ready`, or `1 of N pod(s) ... (terminating)`) | A part of the system is down, which a count of ready pods alone would not show when no pod exists | It is an outage: `break-glass.md`, section 5. A workload scaled to zero is restored with `k -n hospital-iam patch deploy/NAME -p '{"spec":{"replicas":1}}'` |
| `the Keycloak checks stopped: Keycloak did not answer` | The identity system does not answer the daily check's requests | If the workload line above is also red, an outage (`break-glass.md`, section 5). If it is not, run the script again, then `k -n hospital-iam logs deploy/keycloak --tail=50` |
| `restarted in the last 24 hours` | A container was killed or crashed | `k -n hospital-iam describe pod NAME`: look for `OOMKilled` or a failing probe. A single restart after a planned change is explained in the ticket of the change; a repeat is investigated |
| `the last successful backup is ... old` (limit 36 hours) | The nightly backup missed a night | `k -n hospital-iam get jobs`, `k -n hospital-iam logs job/NAME`, then `bash scripts/backup_now.sh`. Until a backup succeeds, a failure of the database loses more than a day |
| `a backup Job failed after the last success` | The most recent attempt failed | Read the log named in the line, correct the cause, then `bash scripts/backup_now.sh` |
| `the last audit export was ... ago` | The hourly export of logs is late | `bash scripts/audit_export_now.sh`. Logs written since the last export live only in the pod, which keeps them until it is replaced |
| `N failed sign-in(s) in the last 24 hours` (`WARN` at 20 or more, or 5 or more for one user) | Possible guessing of a password, or a person who has forgotten theirs | Read the names printed. A user with 5 failures is locked for a while. One user: contact them (`mfa-reset.md` if it is the authenticator). Many users or one source address: tell the Security Officer and look at `python3 scripts/audit_query.py signins USER` |
| `the break-glass account was used or tried` | The sealed account was used | `break-glass.md`, section 3: there must be a ticket. None: security incident. The line stays red until the sign-in is more than 24 hours old; the recorded reason in the checks log is what closes it, and a rotation or a drill adds sign-ins of its own |
| `administrator event(s) in the last 24 hours` | Changes made in the console or the API | Read them: `python3 scripts/audit_query.py admin-actions 1`. Each must match a ticket |

Reading the administrator events (the audit-log review):

```bash
python3 scripts/audit_query.py admin-actions 1     # daily, by the administrator on duty
python3 scripts/audit_query.py admin-actions 7     # weekly, by the reviewer who is not in the list
python3 scripts/audit_query.py breakglass          # weekly, with the weekly review
```

Each event shows when, who (resolved to a name and realm), what was done and to which user or
group. The reviewer compares the list with the tickets of the week and reports to the
Compliance Officer any change without a ticket. A user's own sign-ins, failures included, are read with
`python3 scripts/audit_query.py signins USER` when the daily check raises one.

## Weekly checks, in addition

| Line says | Meaning | Action |
|---|---|---|
| `certificate NAME expires DATE (N days); renewal at ...` (`WARN` under 30 days, `FAIL` under 7 or not Ready) | The certificate that the proxy presents is near its end | cert-manager renews it itself 30 days before the end. If it does not: `k -n hospital-iam describe certificate NAME`, then `k -n hospital-iam rollout restart deploy/nginx` after it is renewed, because the proxy reads the certificate only when it starts |
| `PostgreSQL's data directory`, `the backup volume` or `the audit archive` `holds X of Y (N%)` (`WARN` at 70%, `FAIL` at 90%) | PostgreSQL's data, the backup volume or the audit archive is filling | Enlarge the claim or shorten the retention before it fills (`docs/backup-restore.md` section 2 and `docs/audit-logging.md`, "How long records are kept") |
| `at the average of X a day the archive needs Y for 2190 days; the claim is Z` (a `WARN` when Y is more than Z) | At the present rate the archive's claim is too small for the six-year retention | Plan the enlargement; no urgency unless the volume line also warns |
| `the last image scan is N days old` (`WARN` after 7 days) | The container images have not been checked for known vulnerabilities this week | `bash scripts/scan_images.sh` and read the report (`docs/image-security.md`) |

Once a quarter, at a time agreed with the IT Director and outside clinical hours (Keycloak is
out of service for the seconds the restore takes), rehearse a restore as
`docs/backup-restore.md`, sections 6 and 7, describe; a backup that has never been restored is
not yet known to work. Once a month, copy the audit archive to the workstation with
`bash scripts/audit_fetch.sh`, which also checks each file against its recorded checksum.

## Problems

| Symptom | Cause and action |
|---|---|
| `could not read the pods of namespace` | The cluster is down or `kubectl` has no context for it. `docker ps` shows the kind node; `kind get clusters` lists the cluster; `k get nodes` answers when it is up |
| `could not reach Keycloak: Could not open a port-forward` | The port-forward to Keycloak did not start (it waits 20 seconds). Run `k -n hospital-iam get pods`; if Keycloak is Ready, run the script again |
| `the break-glass account's events could not be read` | The `iam-automation` client lacks the master-realm role `view-events` (see `access-review.md`, Problems) |

## Rehearsal record

Performed on the cluster, with fictional users. Times are America/New_York local time; every row was performed by the named administrator `ivy.it.admin`.

| Date | Performed by | Subject | Start | End | Elapsed | Changes made to the runbook |
|---|---|---|---|---|---|---|
| 2026-12-15 | ivy.it.admin | Daily and weekly runs | 17:40:43 | 17:41:41 | Daily 2 s (17:40:43 to 17:40:45); weekly 4 s (17:41:37 to 17:41:41); reading the output not included | Added rows for the workload and `Keycloak did not answer` lines |
