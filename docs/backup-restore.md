# Backup and restore

How the identity database is backed up, how it is restored, and where everything that is
not in the database is recovered from. The commands run from the repository root, with
`. scripts/k8s_env.sh` loaded in the terminal (it defines `k` as `kubectl` for this cluster).
Every user, group and record in this system is fictional.

The numbers and outputs in this document come from the runs on 2026-12-12 described in
`docs/build-process.md` (Part 2, Phase 5).

## 1. What the database holds, and what it does not

The Keycloak database is the one thing in the system that cannot be rebuilt from the
repository. It holds:

- every user, their group memberships and their role assignments;
- password hashes and the authenticator (TOTP) secrets of every enrolled user;
- the realm's signing keys, which sign every token the three applications trust;
- the realm settings that were changed after the realm was imported (for example the master
  realm's Frontend URL), the client definitions and the client secrets;
- the saved user and admin events (30 days of them, by the realm's retention setting).

A backup is therefore as sensitive as the live database. Anyone who can read one can take
password hashes and authenticator secrets from it. This is why every backup is encrypted
before it is written (section 3).

What the database does **not** hold is listed, with where each item is recovered from, in
section 9.

## 2. What is taken, when and where

| Item | Value |
|---|---|
| What | A `pg_dump` of the `keycloak` database in custom format, without owners (`--no-owner`) |
| Taken by | CronJob `postgres-backup`, namespace `hospital-iam` |
| Schedule | Every day at 02:30 UTC (21:30 in New York in winter). A run that could not start on time (the cluster was off or its workstation asleep) still starts if the cluster is back within 12 hours (`startingDeadlineSeconds: 43200`); after that the run is skipped and not made up; two runs never overlap |
| Image | The PostgreSQL image the server runs (`POSTGRES_IMAGE` in `versions.env`, pinned by digest), so `pg_dump` always has the server's major version (17) |
| Database login | Keycloak's own database role (Secret `keycloak-db`). It needs no superuser rights to read the database |
| Check before it is kept | The archive must be readable by `pg_restore --list` and must contain data for the tables `user_entity`, `credential` and `realm`; otherwise the Job fails and nothing is kept |
| Protection | Encrypted with GnuPG to a public key (RSA 4096). The plaintext exists only in memory inside the Job |
| Where | PersistentVolumeClaim `backup-data` (2 Gi), a volume of its own, separate from the database's `data-postgres-0` |
| File names | `keycloak-<UTC date and time>.dump.gpg`, with `keycloak-<...>.dump.gpg.sha256` beside it; names sort by time |
| Retention | The newest 7 backups. Older ones are removed after a new one succeeds, so a failing Job never shrinks the set |
| Size | About 0.27 MB each at present (101 tables with data) |
| Failure | The Job runs once more on failure and is stopped after 15 minutes. The last three failed Jobs are kept for inspection |

A backup can also be taken at any time (section 5). One is taken before every upgrade, and
the upgrade procedure depends on it (`docs/upgrade.md`).

## 3. Who can read a backup

| Who or what | Can do | Cannot do |
|---|---|---|
| The backup Job | Encrypt a dump to the public key, write to `backup-data` | Decrypt anything. The private key is not in the cluster |
| Secret `backup-gpg-public` | Holds the public key (not secret) | |
| People who can create pods in the namespace | Mount `backup-data` and copy the encrypted files | Read their contents without the private key |
| The holder of the private key (`~/.hospital-iam-backup/backup-private.key` on the workstation) | Decrypt any backup that was encrypted to it | |
| Keycloak, PostgreSQL, nginx and the sample application | | Reach the volume: none of them mounts it |

Further protections:

- the backup files are written readable by their owner only (mode 600);
- the Job runs as user 999 with a read-only root filesystem, all capabilities dropped, no
  Kubernetes API token and a ServiceAccount with no permissions, and meets the `restricted`
  Pod Security level;
- a NetworkPolicy (`allow-postgres-from-backup`) lets only pods labelled `postgres-backup`
  reach PostgreSQL besides Keycloak;
- the copies made by `scripts/backup_fetch.sh` go to `backups/`, which is git-ignored and
  created with mode 700; decrypted copies exist only in a temporary folder that the restore
  script removes when it ends.

The private key has no passphrase and sits in a file on the workstation (mode 600). Protect
it as strongly as the database itself, and keep a copy of it somewhere other than this
computer: without it no backup can be read.

## 4. One-time setup

```bash
bash scripts/backup_keygen.sh
k apply -k k8s/base
k -n hospital-iam get cronjob postgres-backup
```

`backup_keygen.sh` makes the key pair inside the pinned PostgreSQL image (Docker is the only
tool needed), writes the private key and the public key to `~/.hospital-iam-backup/`
(override with `BACKUP_KEY_DIR`) and creates the Secret `backup-gpg-public` from the public
key. It refuses to send anything to the cluster that is not a public key, and it keeps an
existing pair unless `--force` is given (which renames the old pair; the old private key is
then the only way to read backups made with the old public key).

**Expect:** the CronJob listed with schedule `30 2 * * *`, timezone `Etc/UTC` and
`SUSPEND False`; `k -n hospital-iam get pvc backup-data` shows `Bound` after the first Job
has run (the volume is created when it is first used).

After the key pair exists, copy `backup-private.key` to storage that is not this computer.

## 5. Taking, listing and copying backups

Take a backup now:

```bash
bash scripts/backup_now.sh
```

**Expect:**

```
Started job/postgres-backup-manual-20261212-163948
---- log ----
  backup: starting keycloak-20261212T163949Z.dump.gpg (PostgreSQL client 17.12)
  backup: encrypting to key FD552FC59A7547ECB8FCC752E3A8EE0CC7007FF0
  backup: dump verified (101 tables with data, 282832 bytes before encryption)
  backup: wrote keycloak-20261212T163949Z.dump.gpg (283430 bytes) sha256 66488af2aee13bf597e34d972166475fe7494182bb1fdf294fc6420fc2672079
  backup: 6 backup(s) on the volume
-------------
Backup finished.
```

The script creates a Job from the CronJob, waits for it, prints its log and removes it. It
exits with status 1 if the backup failed. The backups that exist:

```bash
bash scripts/backup_fetch.sh --list
```

```
  266142 keycloak-20261212T142227Z.dump.gpg
  268505 keycloak-20261212T142544Z.dump.gpg
  ...
  283430 keycloak-20261212T163949Z.dump.gpg
```

Copy the newest backup (or one named in the list) to this computer, which is also the copy
that survives the loss of the cluster:

```bash
bash scripts/backup_fetch.sh
bash scripts/backup_fetch.sh keycloak-20261212T161259Z.dump.gpg
```

**Expect:** `Copied backups/keycloak-<...>.dump.gpg (<bytes> bytes); SHA-256 matches the value
recorded at backup time.` A mismatch makes the script remove the copy and stop; do not use a
copy that failed this check. The script reads the volume through a short-lived pod that
mounts it read-only.

Backups on the volume are lost with the cluster. Fetch a copy to the workstation regularly,
and move copies off this computer on whatever schedule the recovery point in section 8
requires.

## 6. Restoring

### 6.1 Choose a mode

| Situation | Command | What it does |
|---|---|---|
| The data is wrong or damaged, the database server is fine; or a rollback after an upgrade | `bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg` | Drops the `keycloak` database and creates it again, then restores into it |
| The database server or its volume is lost or untrustworthy | `bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg --rebuild-volume` | Deletes the PostgreSQL StatefulSet and its volume `data-postgres-0`, creates both again from `k8s/base/postgres.yaml`, then restores |

Both modes restore into an empty database. The script deliberately does not use
`pg_restore --clean --if-exists` into the existing database: in a test against a scratch
server, restoring an older dump that way into a database that a newer Keycloak had migrated
left the newer tables in place, logged 11 ignored errors, and the next start of the newer
Keycloak then failed (`column ip.organization_id does not exist`). An empty database is the
only state that is certain to match the backup.

A third situation, the whole cluster lost, was not rehearsed. It is the same restore after
the cluster is rebuilt (README, Phases 2 and 3) and the Secrets are created again
(section 9), using a copy fetched to the workstation earlier, because the backup volume is
lost with the cluster.

### 6.2 Before starting

1. Decide which backup. The newest is the default choice; for a rollback it is the one taken
   just before the upgrade. The file name is the UTC time it was taken.
2. Confirm the Keycloak image the repository names is the same version as, or newer than,
   the one that wrote the backup (`KEYCLOAK_LOCAL_IMAGE` in `versions.env` and the `image:`
   line of `k8s/base/keycloak.yaml`). The script starts Keycloak with that image. A newer
   Keycloak migrates an older database on its first start; an older Keycloak cannot be
   assumed to work with a newer database (`docs/upgrade.md`, section 7).
3. Check that the private key is present in `~/.hospital-iam-backup/` (or in `BACKUP_KEY_DIR`).
4. Tell the users: Keycloak is out of service while the script runs, and everything written
   after the backup is lost (section 8).
5. Export the logs with `bash scripts/audit_export_now.sh`. The restore replaces the Keycloak
   pod, and a pod's log is lost with the pod; the exported copy in the audit archive is not part
   of the database and is not touched by the restore.

### 6.3 Running it

```bash
bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg
```

The script prints what it will do and waits for the word `RESTORE` to be typed. `--yes` skips
that question (for scripted rehearsals).

**Expect:**

```
[16:25:41] Keycloak will start with the image in k8s/base/keycloak.yaml: hospital-iam-keycloak:0.7.1
[16:25:41] SHA-256 of the backup file matches the recorded value.

This REPLACES the contents of the Keycloak database in namespace hospital-iam with keycloak-20261212T161259Z.dump.gpg.
...
Type RESTORE to continue: RESTORE
[16:25:45] Decrypting the backup.
Decrypted to /var/folders/.../restore.dump (271051 bytes).
[16:25:45] Stopping Keycloak.
[16:25:49] Dropping and recreating the keycloak database.
[16:25:49] Copying the dump into the PostgreSQL pod.
[16:25:49] Running pg_restore (single transaction).
[16:25:49] Restore finished: 11 user row(s) in the database (including service accounts and the administrator).
[16:25:49] Starting Keycloak from the repository's manifests (kubectl apply -k k8s/base).
[16:25:55] Keycloak is ready.

Elapsed times (seconds):
  decrypting and preparing   0
  Keycloak stopped -> database restored   4
  database restored -> Keycloak ready     6
  Keycloak out of service in total        10
  whole script                            10
```

In order, the script:

1. checks the backup's SHA-256 against the recorded value and refuses a damaged file;
2. decrypts the backup on the workstation (never in the cluster), and checks that the result
   is a PostgreSQL archive;
3. scales Keycloak to zero, so nothing writes during the restore;
4. empties the database as chosen in 6.1;
5. copies the dump into the PostgreSQL pod and runs
   `pg_restore --no-owner --exit-on-error --single-transaction`, so the restore either
   applies completely or not at all;
6. applies the repository's manifests with `kubectl apply -k k8s/base` (the whole base, because
   the Keycloak file refers to a ConfigMap that only kustomize completes) and waits until
   Keycloak is ready;
7. removes the decrypted copies, on the workstation and in the pod.

If `pg_restore` fails, the script says so and stops with the database empty and Keycloak
stopped. Nothing is half restored. Fix the cause and run the script again with the same file.

## 7. Verifying a restore

A backup is not proven until it has been restored, and a restore is not proven until a user
has signed in. After every restore:

1. The script ended with `Keycloak is ready.` and a plausible number of user rows.
2. `bash scripts/verify_phase5.sh` reports `0 failure(s)`.
3. An administrator signs in at `https://iam-admin.hospital.test/`.
4. A user who had enrolled an authenticator before the backup signs in with the password and
   a code from the existing authenticator, and is **not** asked to enroll again or to change
   the password.
5. Users, password changes and authenticator enrollments made after the backup are gone, as
   expected. Make a list of what was done since the backup and repeat it: new staff need
   their accounts created again and a user who enrolled a device after the backup has to
   enroll again.
6. `python3 scripts/test_sso.py grid` passes (sign-in, single sign-on and the role matrix for
   every role).

The rehearsal automates items 3 and 4 and adds the checks that matter most for an identity
system:

```bash
python3 scripts/test_restore.py prepare
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
python3 scripts/test_restore.py after-backup
bash scripts/restore_db.sh backups/keycloak-20261212T142544Z.dump.gpg --rebuild-volume
python3 scripts/test_restore.py verify
python3 scripts/test_restore.py cleanup
```

The file name in the restore command is the one that `backup_fetch.sh` printed (here, the
backup of the drill on 2026-12-12). `prepare` creates the
user `zz.drill.nurse`, signs in with password, authenticator enrollment and the forced
password change over HTTPS, then signs in a second time with only the password and a code,
and records the realm's signing key ids in `backups/restore-drill-state.json` (mode 600,
git-ignored). `after-backup` creates `zz.drill.postbackup`, the user the restore must remove.
`verify` checks five things; all five must pass:

1. the administrator signs in and the admin API answers;
2. `zz.drill.nurse` signs in with the existing authenticator, with no enrollment and no
   password change;
3. `zz.drill.postbackup` does not exist;
4. the realm's signing key ids are the ones recorded before the backup;
5. the master realm's Frontend URL is still `https://iam-admin.hospital.test`.

`cleanup` removes both users and the state file.

## 8. Recovery point and recovery time

**Recovery point (RPO): how much is lost.** A restore returns the system to the moment of
the backup. With the nightly schedule the worst case is just under 24 hours of changes (new
users, group changes, password changes, enrollments, events). It can be reduced by taking a
backup before any planned change (`scripts/backup_now.sh`, as the upgrade procedure does) or
by changing the schedule in `k8s/base/backup.yaml`.

**Recovery time (RTO): how long Keycloak is out of service.**

| Run | Mode | Backup taken | Restore started | Lost | Keycloak out of service |
|---|---|---|---|---|---|
| Restore drill | `--rebuild-volume` | 14:25:44 UTC | 14:30:51 UTC | 5 minutes of changes (the user `zz.drill.postbackup`) | 21 s (14 s to restore, 7 s for Keycloak to become ready) |
| Rollback rehearsal | default | 16:12:59 UTC | 16:25:45 UTC | 12 minutes 46 seconds of changes | 10 s (4 s to restore, 6 s for Keycloak to become ready) |
| Restore drill on the cluster rebuilt in Phase 8 | `--rebuild-volume` | 15:01:36 UTC (`keycloak-20261216T150136Z`) | 15:01:43 UTC | 7 seconds of changes (the user `zz.drill.postbackup`) | 42 s (14 s to restore, 28 s for Keycloak to become ready) |

How to read these figures:

- they are timed by the script from the moment Keycloak is stopped until it is ready; the
  decryption on the workstation (under one second) is not outage time;
- the database is small (11 user rows, a 0.27 MB dump; 14 rows in the Phase 8 drill, which had the named administrators and the demo users). Restore time grows with the data,
  and the pod and volume that the `--rebuild-volume` mode creates add to it;
- they leave out the time a person takes to notice the problem, choose a backup and type the
  command, which in a real incident is the larger part;
- the recovery point in each row is the age of the backup when the restore started, because
  the rehearsals restored soon after a backup. In the nightly schedule it is up to 24 hours.

## 9. What is not in the database

| Item | Where it lives | Recovered from | If it is lost |
|---|---|---|---|
| Keycloak and application images | Docker on the workstation and the kind node | Rebuilt from `keycloak/Dockerfile`, `app/Dockerfile` and `versions.env` in Git (`bash scripts/build_keycloak_image.sh`); base images are pinned by digest | Nothing is lost; the images are rebuilt |
| Realm structure (roles, groups, clients, password policy, flows) | `keycloak/realm/hospital-realm.json` in Git, baked into the image | Git. It is imported only into an empty database, so a restored database already carries the realm and the import does nothing | A new, empty database starts with the structure from the file but with none of the changes made since |
| Demo users | `keycloak/demo/demo_users.json` and its loader in Git | Git, loaded into a new database with the Phase 3 loader | Only demo data; a restore brings back the users that existed at the backup |
| Master realm Frontend URL | The database | The backup. In a new, empty database run `python3 scripts/set_admin_frontend_url.py` again | The administration console's sign-in ends at a 404 page until it is set |
| Kubernetes Secrets (`keycloak-db`, `postgres-superuser`, `client-secrets`, `app-session`, `demo-users`) | The cluster, created from the git-ignored `.env` by `scripts/create_secrets.sh` | `.env`. Keep a copy outside the repository | New values must be chosen and set in the cluster and where the same value is stored elsewhere: the `keycloak` database password lives in PostgreSQL and the three client secrets live in the realm |
| Administrator accounts (`ivy.it.admin`, `sam.it.admin`, the break-glass account) and the `iam-automation` client | The database (master realm) | The backup. The administrators' initial passwords and the break-glass credentials are in `~/.hospital-iam-admin/` on the workstation, and the client's secret is `KC_AUTOMATION_CLIENT_SECRET` in `.env` | Keep a copy of `~/.hospital-iam-admin/` outside the repository. A database restored from a backup taken before Phase 6 holds only the bootstrap administrator, and the Phase 6 steps are run again |
| The audit archive (volume `audit-archive`) | The cluster; the database backup does not include it | `bash scripts/audit_fetch.sh` copies it to the workstation, each file checked against its SHA-256 | Logs exported since the last copy are lost with the volume; the database keeps the sign-in events of the last 90 days and the administrator events of the last 365 |
| Local certificate authority and the certificate `hospital-tls` | cert-manager, in the cluster; the public certificate is exported to `cluster-ca.pem` | A rebuilt cluster issues a new authority and certificates | Browsers must trust the new `cluster-ca.pem`; nothing in the database depends on it |
| Backup private key | `~/.hospital-iam-backup/backup-private.key` on the workstation | A copy kept elsewhere, made at setup | Every existing backup becomes unreadable. Run `backup_keygen.sh --force` and take a new backup immediately |
| Backup public key | Secret `backup-gpg-public` and `backup-public.asc` | `bash scripts/backup_keygen.sh` recreates the Secret from the file | The next backup fails with `no usable public key` until the Secret exists |
| The backups | PVC `backup-data` on the node, and the copies in `backups/` on the workstation | The copy on the workstation | Lost together with the cluster, unless a copy was made |
| Pinned versions and the manifests | Git | Git | Nothing is lost |

## 10. Problems and what to do

| Symptom | Cause and action |
|---|---|
| `backup_now.sh` ends with `The backup FAILED` | Read the log it prints and `k -n hospital-iam describe job/<name>`. The Job's own messages say which step failed: `no usable public key` (Secret `backup-gpg-public` missing or wrong), `the dump has no data for table ...` (the database is empty or damaged), or an error from `pg_dump` (the database is not reachable: `k -n hospital-iam get pods`, `k -n hospital-iam get networkpolicy`) |
| The nightly Job failed and nobody noticed | `k -n hospital-iam get jobs` shows the last three failed Jobs. Nothing alerts on a failed backup; `verify_phase5.sh` reports the age of the newest backup, warns when it is more than 36 hours old and fails when there is none, and `python3 scripts/routine_checks.py daily` fails when the newest backup is more than 36 hours old or a Job failed after the last success (`docs/runbooks/routine-checks.md`) |
| No Job ran at all: `k -n hospital-iam get cronjob postgres-backup` shows `LAST SCHEDULE` as `<none>` or an old time, and there is no failed Job | The cluster was not running at 02:30 UTC. A cluster on a workstation does not run while the workstation is asleep or Docker is stopped, and a run missed for more than the 12-hour start window is skipped. This was seen in Phase 7, when the window was one hour: the newest backup was 3.0 days old while the node container reported `Up 7 days`. Take a backup now with `bash scripts/backup_now.sh`, and keep the workstation awake at 21:30 New York time or accept a recovery point of more than a day |
| `Decryption failed (wrong key for this file, or the file is damaged)` | The private key is not the one the file was encrypted to, for example after `--force`. Point `BACKUP_KEY_DIR` at the folder holding the old key, or use `backup-private.key.<stamp>` from the renamed pair |
| `The SHA-256 of ... does not match` | The file is damaged or incomplete. Fetch it again; if it is still wrong, use the previous backup |
| `pg_restore failed. The database is empty and Keycloak is stopped.` | The restore is one transaction, so nothing partial exists. Read the error above the message, fix the cause and run the script again with the same file |
| Keycloak does not become ready after a restore | `k -n hospital-iam get pods`. If the pod is at `Init:0/1`, read `k -n hospital-iam describe pod -l app.kubernetes.io/name=keycloak`: the event `configmap "keycloak-password-blocklist" not found` means Keycloak was applied without the rest of the base, and `k apply -k k8s/base` repairs it; otherwise the init container is waiting for PostgreSQL (`k -n hospital-iam logs deploy/keycloak -c wait-for-postgres`). Otherwise `k -n hospital-iam logs deploy/keycloak`. Check that the image named in `k8s/base/keycloak.yaml` exists on the node (`docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images`) and is not older than the backup's Keycloak version |
| The backup volume is full | Seven backups of about 0.3 MB use well under 1 % of the 2 Gi volume. If it is full, something else is writing to it: `bash scripts/backup_fetch.sh --list` |

## 11. Limitations

- *Same failure domain.* `backup-data` is a second volume, but on the same node as the
  database. A lost node or a deleted cluster takes both. The copies in `backups/` on the
  workstation are the only copies outside the cluster, and they are on the same computer as
  the cluster. Real deployments copy backups to separate storage.
- *The private key is unprotected at rest.* No passphrase, one copy on the workstation by
  default (section 3).
- *Nightly, not continuous.* A logical dump gives a recovery point of up to 24 hours.
  Point-in-time recovery needs continuous archiving of the database's write-ahead log, which
  is not set up.
- *The backup does not record the Keycloak version that wrote it.* The file name carries only
  the time. Match the time against the upgrade record, or read the live version with
  `k -n hospital-iam exec postgres-0 -c postgres -- psql -U keycloak -d keycloak -Atc "select version from migration_model order by update_time desc limit 1"`.
- *No alert for a failed or missing backup.* Failures are visible only to someone who looks
  (`verify_phase5.sh`, `k -n hospital-iam get jobs`, and the daily check
  `python3 scripts/routine_checks.py daily` of `docs/runbooks/routine-checks.md`, which a person
  runs; no scheduler runs it).
- *A cluster on a workstation misses backups while the workstation is off.* The schedule is
  02:30 UTC, and a run missed for longer than the start window is not made up. In Phase 7 the
  window was one hour and the CronJob had not fired for three days; it was then widened to 12 hours,
  so a workstation that wakes by 14:30 UTC (09:30 in New York in winter) takes the missed backup on
  waking. A workstation that stays off past that still skips the night. The wider window was not
  tested by putting the workstation to sleep. A node that is always on does not have the problem.
- *The backup uses Keycloak's database role,* which can also write to the database. A role
  limited to reading was not created.
- *Rehearsed on a small database,* and the whole-cluster case was not rehearsed.
