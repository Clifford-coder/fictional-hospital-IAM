# Audit logging

What the identity system records, where each record lives, how long it is kept, and how a
question such as "who disabled this account, and when?" is answered. All users and records are
fictional. The reasoning behind each choice and the measured results are in
`docs/build-process.md` (Part 2, Phase 6).

## What is recorded

| Layer | What it records | Where it lives | Kept |
|---|---|---|---|
| Keycloak sign-in events | Every sign-in, failed sign-in, sign-out, token refresh and other event type Keycloak emits, for both the `hospital` and `master` realms: type, client, user id, address, error | The Keycloak database, and the Keycloak container's log | 90 days in the database |
| Keycloak administrator events | Every change made through the admin console or API: operation, resource, the acting administrator's id, address, and the changed object (secrets masked) | The Keycloak database, and the Keycloak container's log | 365 days in the database |
| Keycloak container log | The same events as one JSON object per line, with the server's own messages | The pod's log, copied hourly to the archive | Until the pod is replaced, then in the archive |
| nginx access log | One line per request: time, client address, host, method and path (no query string), status, size, duration, user agent, and a request id (`rid=`) | The pod's log, copied hourly to the archive | Until the pod is replaced, then in the archive |
| nginx error log | nginx's own messages, which share the pod's log with the access log: for example `access forbidden by rule` when an address outside the allow-list asks for the administration name. The format is fixed by nginx: date, time, level, the client address, the server name and the request line as received. It has no request id. It was not tested with a query string in the request line | The pod's log, copied hourly to the archive with the access lines | Until the pod is replaced, then in the archive |
| Sample application access log | One line per request (client address, time, method and path without the query string, status, size, duration, user agent), ending with the request id nginx assigned | The pod's log, copied hourly to the archive | Until the pod is replaced, then in the archive |
| Archive | Compressed JSON-lines copies of the three logs above, with a SHA-256 beside each file | Volume `audit-archive` (2 Gi), separate from the database and from the backups | 2190 days (six years) |

The Kubernetes API server's own audit log, which would record who changed the cluster, is not
enabled.

## What a record contains, and what it never contains

A sign-in event carries `type`, `realmName`, `clientId`, `userId`, `ipAddress` and, for a
success, `auth_method`. A failed sign-in carries `error` (for example
`invalid_user_credentials`). A wrong authenticator code carries the user's id and no username.
An administrator event carries `operationType`, `realmName`, `resourceType`, `resourcePath`,
`ipAddress` and `userId`, which is the id of the administrator who acted. A change to a user's
`enabled` flag also carries `previous_enabled` and `updated_enabled`.

No log line contains a password, a token, an authorization code, a session cookie or a secret
value. This is enforced three ways: nginx and the application log the path and not the query
string (the sign-in callback's query string holds the one-time authorization code); Keycloak's
stored administrator-event representation masks credentials; and
`scripts/check_logs_clean.sh` reads the whole log of every container and fails if it finds a
bearer token, a code, a password, a session cookie or the value of any secret in `.env`. It
reports counts and never prints a match.

## How long records are kept

| Record | Period | Why this period |
|---|---|---|
| Sign-in events in the database | 90 days (`eventsExpiration` 7776000 s) | The console answers recent questions: a failed-login investigation or an access review of the last quarter. Older questions are answered from the archive. |
| Administrator events in the database | 365 days (`adminEventsExpiration` 31536000 s) | There are few of them and each is a privileged action, so a year covers a full annual access review. |
| The archive | 2190 days (six years) | HIPAA sets no period for audit logs. 45 CFR 164.316(b)(2) requires six years for the documentation of policies, procedures and required actions, and the same period is applied to the logs by analogy. |

These are proposals for a fictional hospital. A hospital's compliance office decides its own
periods, and a state law or a contract may require longer. Keycloak deletes expired events
itself; the exporter deletes day folders older than `RETAIN_DAYS` on each run (the CronJob sets
it to 2190).

### Storage

The archive volume is 2 GiB, which is 2 147 483 648 bytes. Spread over 2190 days that is about
980 000 bytes (0.98 MB) a day for the whole six years. The archive files measured in the
rehearsal were 3617 bytes for 12 December, 5640 for 13 December and 5221 for 14 December, and
46 076 bytes in 18 files for the partial day of 15 December, which included manual exports. That
is the log of a system with a handful of demo users. A real hospital's volume would be much
higher, and the figure to use is the measured compressed size of one working day: divide the
volume's size by 2190 to see the daily size it can hold. The database's event tables were not
measured.

## How the logs are collected

A pod's log is lost when the pod is deleted, so a CronJob copies it out.

- `audit-export` runs at minute 7 of every hour (UTC). It never runs twice at once, and an
  export missed while the cluster was off still runs within the hour.
- For each pod in the namespace and each container in it, it reads the log since the time it
  recorded last, and for a container that restarted it also reads the previous container's log.
- It writes `/archive/<YYYY-MM-DD>/<pod>.<container>.<YYYYMMDDTHHMMSSZ>.jsonl.gz`, and beside it
  a `.sha256` file, then removes day folders older than `RETAIN_DAYS`.
- It runs as an unprivileged user with a read-only root filesystem. Its ServiceAccount may only
  `get` and `list` pods and `get` pod logs, and it is the one pod in the namespace that mounts a
  Kubernetes API token.

The alternative that was weighed is a log stack (Loki with Grafana Alloy), which makes the logs
searchable at once. It adds two long-running workloads with their own storage, network rules and
upgrades to a cluster whose purpose is the identity system, so the scheduled export was chosen.
The cost of that choice is that the archive can be an hour behind: a log written after the last
export is lost if its pod is replaced before the next one.

Run `scripts/audit_export_now.sh` before anything that replaces a pod (an upgrade, a restore, a
rollout restart). It runs the CronJob's Job once and prints its log. `scripts/audit_fetch.sh
--list` shows the days on the volume with file counts and sizes; `scripts/audit_fetch.sh [DIR]`
copies the archive to the workstation (default `./audit-archive/`, which is git-ignored because
it holds log data) and checks each copy against its recorded SHA-256.

## Answering "who disabled this user, and when?"

```bash
. scripts/k8s_env.sh
bash scripts/audit_export_now.sh
bash scripts/audit_fetch.sh
python3 scripts/audit_query.py who-disabled no.group --archive audit-archive
```

The script reads the administrator events Keycloak stores for the `hospital` realm, finds the
update that set `enabled` to false, resolves the acting administrator's id to a username, and
looks for the same change in the live pod log and in the archive. The answer is only called
corroborated if a log record that lives somewhere else holds the same change; otherwise it prints
`not corroborated`. In the rehearsal it reported that `sam.it.admin` (master realm) disabled
`no.group` at 2026-12-15 03:09:53 UTC, which is 22:09:53 in New York, from 172.18.0.1. A second
event three seconds later is the console saving the change once on the toggle and once on the
Save button. The same change was found in the archive file
`2026-12-15/keycloak-74f565f979-xsfpz.keycloak.20261215T031053Z.jsonl.gz` on its own.

`python3 scripts/audit_query.py signins ivy.it` lists a user's recent sign-in events, successes
and failures, with the address each came from. Times are shown in UTC and local time.

`python3 scripts/audit_query.py signins ivy.it.admin --realm master` does the same for an
administrator of the identity system, whose account is in the master realm.

`python3 scripts/audit_query.py admin-actions 1` lists the administrator events of the last day
(or of the number of days given) in the hospital realm and the master realm, with the acting
administrator's name, what was done and to which object. It is the daily skim of
`docs/runbooks/routine-checks.md`, and the way to find the events an onboarding, an offboarding or an
authenticator reset left, as the "What the audit log shows" steps of the onboarding and authenticator-reset runbooks do.

`python3 scripts/audit_query.py breakglass` lists every sign-in, failed sign-in and sign-out of the
sealed break-glass account and every administrator action taken under it, from the live pod log,
the archive and the master-realm events that Keycloak stores. Reading the stored events needs the
master-realm role `view-events` on the `iam-automation` client; without it the script says so and
shows what the log holds. Nothing alerts on a use of the account: it is found by this command and
by the daily check, which counts the account's sign-ins in the last 24 hours and fails while there
are any (`docs/runbooks/break-glass.md`, section 3).

An administrator's id resolves to a username only while the account exists. A named
administrator who leaves is therefore disabled, not deleted, so that the events they caused still
name them. The offboarding runbook applies the same rule to every account: a disabled account is
kept for 365 days, the period for which administrator events are kept, and named administrators
and the break-glass account are never deleted.

## The five actions of Part 1

`scripts/test_audit.py` performs the five audited actions of Part 1 on a test user and finds
each one in the Keycloak log: a successful sign-in, a wrong password, a wrong authenticator code,
a change of group by an administrator, and the disabling of the account by an administrator. It
also checks that every nginx access-log line carries a request id, that no nginx line has a query string, and that stored
administrator events hold no password. On the cluster it reported 15 passed and 0 failed.

## Who may read and change the records

| Who | Access |
|---|---|
| Named administrators (`ivy.it.admin`, `sam.it.admin`) | Read events and administrator events in the console; each action they take is recorded under their own name |
| The break-glass account | Sealed; its use is recorded like any other sign-in to the master realm |
| `iam-automation` | Read access to the master realm and management of the `hospital` realm; used by the scripts |
| Kubernetes group `iam-viewers` | Read pod logs and cluster state; no Secrets |
| Kubernetes group `iam-operators` | The same, and restart workloads and run Jobs; no Secrets |
| The audit exporter's ServiceAccount | Read pods and pod logs only; it writes the archive volume |

The matrices for the Kubernetes roles are in `docs/role-matrix.md`.

## Limitations

- The archive can be up to an hour behind the pods, and it is on the same node as the database.
  A copy on the workstation is made by hand.
- The archive is not encrypted and not signed. The SHA-256 beside each file detects a damaged
  copy, not a file replaced together with its hash.
- Nothing alerts on a failed export, repeated failed sign-ins, a disabled administrator or a use of
  the break-glass account. `scripts/routine_checks.py` reports each when a person runs it, daily
  (`docs/runbooks/routine-checks.md`); a day on which it is not run is a day not checked.
- On a cluster that runs on a workstation, an hourly export that falls while the workstation is
  asleep or Docker is stopped runs on waking if that is within three hours (`startingDeadlineSeconds:
  10800`; several missed runs become one), and is skipped after that. The window was not tested by
  putting the workstation to sleep.
  The logs of a pod that is replaced in the meantime are lost; the daily check reports the age of
  the last export, and `bash scripts/audit_export_now.sh` runs one by hand.
- There is no log database. A question that `scripts/audit_query.py` does not answer means
  reading the archived files.
- Kubernetes API-server audit logging is not enabled, so changes to the cluster itself are not
  recorded.
