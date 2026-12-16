# Demo script: five minutes

This is the outline of the final presentation. It shows the three things the project exists to
do: three logins become one, one action removes a person's access, and the identity database can
be lost and restored. Every name, user and record is fictional. The commands run from the
repository root with `. scripts/k8s_env.sh` loaded.

| Part | Time | What it shows |
|---|---|---|
| 1. Three logins become one | 1 min 30 s | Single sign-on across the EHR, the wiki and the dashboard, with a mandatory authenticator code and roles that limit each page |
| 2. Disable a user | 1 min 30 s | One change in one place ends the access; the measured window; the record of who did it |
| 3. Lose the database and restore it | 1 min 15 s | An encrypted backup restores the identity data, authenticator enrolments included |
| 4. What stands behind it | 45 s | Runbooks, role matrix, audit trail, the HIPAA mapping and its limits |

## Before the audience arrives

Everything in this list is done once, in advance, because none of it is worth watching:

- The cluster is running and `bash scripts/verify_phase7.sh` ends with `0 failure(s)` (one warning about a
  break-glass sign-in in the last 24 hours is expected after the break-glass drill).
- `nina.nurse` and `paul.physician` have each completed their first sign-in (authenticator enrolled,
  password changed), and the presenter has both authenticator entries on a phone.
- A fresh backup exists on the workstation: `bash scripts/backup_now.sh` and `bash scripts/backup_fetch.sh`.
- The browser trusts `cluster-ca.pem` and has three private windows ready; the administration console is
  open at `https://iam-admin.hospital.test/` in a window signed in as a named administrator
  (`ivy.it.admin`), with the realm set to **Hospital IAM (Fictional)**.
- A terminal shows `python3 scripts/user_status.py paul.physician` ready to run.

## 1. Three logins become one (1 min 30 s)

> "A hospital with an EHR, a wiki and a scheduling dashboard has three passwords per person. Here
> there is one."

1. In a private window open `https://apps.hospital.test/`, choose **EHR** and sign in as `nina.nurse`:
   password, then the authenticator code. The padlock shows TLS terminated by the proxy.
2. Say what appeared: the EHR home page lists her pages as Allowed or Denied.
3. In the same window open the **Internal wiki** and then the **Scheduling and reporting dashboard**
   from the top bar. Neither asks for anything. That is single sign-on over OpenID Connect.
4. Open `https://apps.hospital.test/ehr/p/orders`. The page is "Access denied" (HTTP 403): a nurse does not
   sign orders. The matrix of all 78 combinations of role and page is `docs/role-matrix.md`, and
   `python3 scripts/test_sso.py grid` checks every one (20 passed, 0 failed).

## 2. Disable a user (1 min 30 s)

> "The day someone leaves, one change ends their access in all three systems."

1. In a second private window sign in as `paul.physician` and open the dashboard. Point to the
   line "Session ends in about N seconds".
2. In the console window: **Users > paul.physician**, switch **Enabled** off, and confirm. The
   offboarding runbook also ends the sessions and removes the group; for the demo, the single switch
   shows the effect.
3. Run `python3 scripts/user_status.py paul.physician`. It reports the account disabled.
4. Say the measured result: an application keeps its own session until the 5-minute access token
   expires. Measured on this cluster, the EHR served a disabled user for about 300 seconds (297 seconds, refused at 302;
   296 and 301 again on the cluster rebuilt from scratch). For the urgent case there is a lever,
   `k -n hospital-iam rollout restart deploy/sample-app`, which ends the access within seconds (measured at 2 to 4).
   Run it, then reload the dashboard: it asks to sign in, and Keycloak refuses `paul.physician`.
5. Run `python3 scripts/audit_query.py who-disabled paul.physician`. The record names the administrator and
   the time, which is the audit control behind the action.
6. Switch **Enabled** back on so that the next demonstration starts clean.

## 3. Lose the database and restore it (1 min 15 s)

> "The identity data is one PostgreSQL database. Suppose the node loses it."

1. Show that a recent encrypted backup exists: `bash scripts/backup_fetch.sh --list`.
2. Say what the next command does, then run it with the newest file:

   ```bash
   BACKUP=$(ls -t backups/keycloak-*.dump.gpg | head -1)
   bash scripts/restore_db.sh "$BACKUP" --rebuild-volume --yes
   ```

   It stops Keycloak, deletes the PostgreSQL StatefulSet and its volume, recreates both, loads the dump
   and starts Keycloak. It prints the time of each step. The same command took 42 seconds of
   outage on the cluster rebuilt from scratch (21 seconds in Phase 5, and 10 seconds for the restore into the existing
   database), all on a small database.
3. In a private window sign in as `nina.nurse` again with the **same** authenticator entry on the phone. Her
   enrolment survived the restore, which is what `python3 scripts/test_restore.py` proves.
4. Say the limits: the recovery point is up to 24 hours (the nightly schedule), the figures leave out
   the time to notice and decide, and the backup is on this workstation (`docs/backup-restore.md`).

## 4. What stands behind it (45 s)

- `docs/runbooks/`: onboarding, offboarding, authenticator reset, break-glass, quarterly access review and
  routine checks, each performed once on this cluster and timed (onboarding 40 min the first time because of two
  mistakes the runbook now prevents; scheduled offboarding 8 min 11 s).
- `python3 scripts/routine_checks.py daily` takes 2 seconds and reports what a person must read,
  including a deliberate failure while the break-glass account has been used.
- `docs/audit-logging.md`: JSON logs, an hourly export, 90 days, 365 days and six years of retention.
- `docs/hipaa-mapping.md`: each design decision against the provision it supports, what is required and what is
  addressable, the gaps (plain HTTP inside the cluster, no alerting, no off-site backup) and what the January 2025
  proposed rule would add. The system supports requirements; it is not "HIPAA compliant".

## If something goes wrong during the demo

| Symptom | Recovery |
|---|---|
| The authenticator code is refused | Wait for the next 30-second code; a code is accepted once |
| The private window shows a certificate warning | `cluster-ca.pem` is not trusted in that browser; use the window prepared in advance |
| The restore takes longer than expected | Keycloak is down until it finishes; continue with part 4 while it prints its steps |
| Nothing responds after the restore | `python3 scripts/routine_checks.py daily` shows which workload is not ready |
