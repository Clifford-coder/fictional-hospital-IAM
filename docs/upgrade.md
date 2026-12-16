# Upgrading Keycloak

How the Keycloak version of this system is chosen, upgraded and, if the upgrade goes wrong,
rolled back. The commands run from the repository root with `. scripts/k8s_env.sh` loaded.
The procedure was rehearsed on 2026-12-12: a patch upgrade (26.7.4 to 26.7.5), a minor
upgrade (26.7.5 to 26.8.2), a rollback, and the minor upgrade again. Section 2 lists what
each rehearsal showed; the build record is in `docs/build-process.md` (Part 2, Phase 5).

**Rollback is not rewind.** When a new Keycloak starts, it changes the database schema. The
old image cannot be assumed to run against the changed database. In a test outside the
cluster, Keycloak 26.7.4 started against a database that 26.8.2 had migrated: its health
check stayed up and the admin API worked, but every sign-in returned HTTP 500, because the
26.8 migration had removed a column that 26.7 reads. The only reliable rollback is to restore
a backup taken before the upgrade and run the old image. The pre-upgrade backup is therefore
a step of the upgrade itself, and nothing else in the procedure comes before it.

## 1. Version policy

**Where the version is decided.** `versions.env` holds `KEYCLOAK_VERSION`, `KEYCLOAK_IMAGE`
(the official image, pinned by tag and digest) and `KEYCLOAK_LOCAL_IMAGE` (the tag of the
image this project builds from it). The default of `ARG KEYCLOAK_IMAGE` in
`keycloak/Dockerfile` and the `image:` line in `k8s/base/keycloak.yaml` repeat them, and
`scripts/set_keycloak_version.sh` changes all three files together. `scripts/verify_phase5.sh`
fails if they disagree or if the running Deployment, the server log or the database schema
report a different version. The image is never referenced by a tag alone or by `latest`.

**Who watches.** The identity administrator (the IT role that owns this system) reads
Keycloak's release announcements at least weekly (the posts titled "Keycloak 26.8.2 released"
on <https://www.keycloak.org/>; each lists its security fixes) and, before any upgrade, the
upgrading guide for the target version (for 26.8.2:
<https://www.keycloak.org/docs/26.8.2/upgrading/>). Security fixes are the reason for
watching: patch releases routinely carry them.

**How quickly.** These intervals are the policy of this project.

| Release | Apply within | Reason |
|---|---|---|
| A patch with a security fix in something the system uses (sign-in, OpenID Connect, the admin API, authenticators, groups and roles, brute-force protection) | 7 days | These are the fixes the system exists to benefit from |
| Any other patch | 30 days | Bug fixes; less urgent, but each skipped patch makes the next upgrade larger |
| A minor release (26.7 to 26.8) | Within 60 days, after its first patch release is out | A minor line stops receiving fixes once the next one is released |

The last row is not hypothetical. 26.7.5 (30 September 2026) was the last 26.7 release
when 26.8.2 came out. Keycloak 26.8.1 (13 October) and 26.8.2 (5 November) carry security
fixes, 18 and 33 CVEs in the notes as counted by an independent advisory tracker, that no 26.7
release contains, and no 26.7.6 had been released. Staying on 26.7.5 would have meant running
without them, which is why this project's rehearsal ends on 26.8.2. 26.8.2 is the newest
release found on 12 December 2026.

**One step at a time.** For each version between the one running and the target, read its
"Migrating to" section in the upgrading guide. Upgrade from a minor release to the next minor
release; do not skip one without rehearsing it.

## 2. What was rehearsed

| Rehearsal | Versions and image tags | Backup taken first | What the log showed | Checks afterwards | Time |
|---|---|---|---|---|---|
| Patch upgrade | 26.7.4 to 26.7.5; `0.7.0` to `0.7.1` | `keycloak-20261212T144202Z.dump.gpg` (at 26.7.4) | `Keycloak 26.7.5 on JVM (powered by Quarkus 3.33.4)` and `Updating database`; no `Migrating older model` line | `verify_phase5.sh` 0 failures; `test_restore.py verify` 5 passed; `test_sso.py grid` 20 passed; `admin` 6 passed | Not timed |
| Minor upgrade | 26.7.5 to 26.8.2; `0.7.1` to `0.8.0` | `keycloak-20261212T161259Z.dump.gpg` (at 26.7.5) | `Migrating older model to 26.8.0` and `to 26.8.2`, with the `master` and `hospital` realms migrated at each; the migration took about 2.6 s; the dump grew from 100 to 101 tables with data | The same four checks: 0 failures, 5 passed, 20 passed, 6 passed | Keycloak reported ready 3.4 s after the JVM started; the outage was not timed |
| Rollback | 26.8.2 to 26.7.5; `0.8.0` to `0.7.1` | Restored `keycloak-20261212T161259Z.dump.gpg` | `Keycloak 26.7.5 ... started in 2.538s`; no migration line | `test_restore.py verify` 5 passed; `grid` 20 passed; `verify_phase5.sh` 0 failures | Keycloak out of service 10 s; 12 minutes 46 seconds of changes lost (the age of the backup) |
| Minor upgrade again | 26.7.5 to 26.8.2 on the restored database | The rollback's backup | The same migration lines as the first run, about 3 s | `verify_phase5.sh` and `verify_phase4.sh` 0 failures | 16 s from the pod's creation to Ready, not counting the old pod's shutdown |

What survived both upgrades: the authenticator enrollment of the test user `zz.drill.nurse`
(it signed in with its existing authenticator and was not asked to enroll again), the realm's
signing keys (same key ids), the master realm's Frontend URL, and the role matrix for all
six roles (20 checks).

The figures are for a small database (11 user rows, a dump of 0.27 MB). A larger database
takes longer to migrate and to back up. Time the real database on a copy before a production
window.

## 3. Pre-flight checklist

Do not start until every line is true.

- [ ] The release notes of the target version and the upgrading guide's "Migrating to"
      section for every version in between have been read, and each change has been judged
      against this system (section 9 shows how it was done for 26.7.5 and 26.8).
- [ ] `bash scripts/verify_phase5.sh` and `bash scripts/verify_phase4.sh` both report
      `0 failure(s)`: the upgrade starts from a healthy system.
- [ ] The version in the database is the version that `versions.env` names. The first command
      prints the database's version, the second the pins:
      `k -n hospital-iam exec postgres-0 -c postgres -- psql -U keycloak -d keycloak -Atc "select version from migration_model order by update_time desc limit 1"`
      and `grep ^KEYCLOAK_ versions.env`.
- [ ] The backup private key is on this computer (`ls -l ~/.hospital-iam-backup/`), and a
      copy of it exists elsewhere.
- [ ] The users have been told (section 4).
- [ ] The previous image is still on the node, which is what a rollback uses:
      `docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images | grep hospital-iam-keycloak`
- [ ] A person is available for the time it takes to upgrade, verify and, if needed, roll back.

## 4. Notice to users

The upgrade stops the only Keycloak pod before the new one starts (the Deployment's
strategy is `Recreate`), so sign-in is unavailable for the duration of the rollout, and sign-in
flows that are in progress when it starts fail and have to be repeated. Send this before the
window:

> **Planned maintenance of the hospital sign-in service**
> When: the date and time of the window, with its time zone (allow 15 minutes).
> What: the sign-in service is being upgraded from the old version to the new one.
> Effect: during the window nobody can sign in to the EHR, the wiki or the dashboard. Anyone
> in the middle of signing in when it starts will need to start again.
> What to do: finish and save work before the window and sign in again afterwards. Contact
> IT if sign-in still fails once the window has ended.

## 5. Procedure

The same steps serve a patch and a minor upgrade. The examples upgrade to 26.8.2 with the
image tag `0.8.0`, the tag of the rehearsal in Part 2, Phase 5 (the build that runs after Part 2,
Phase 6 is `0.8.1`, which has the same content); for another version, use its number and the
next tag. Tags follow the
Keycloak minor version in their middle number (`0.7.x` for 26.7, `0.8.x` for 26.8) and count
the builds on that minor in the last number. A tag is never reused for a different build.

1. **Prepare the authenticator check (recommended).** It creates a test user with an
   enrolled authenticator, so that step 9 can prove that enrollments survive.

   ```bash
   python3 scripts/test_restore.py prepare
   ```

   **Expect:** `3 passed`.

2. **Take the pre-upgrade backup and copy it to this computer.**

   ```bash
   bash scripts/backup_now.sh
   bash scripts/backup_fetch.sh
   ```

   **Expect:** `Backup finished.` and `Copied backups/keycloak-<time>.dump.gpg ... SHA-256
   matches`. Write down the file name and the version it was taken at (the change record).
   Keep the file until step 10 is complete.

   Also export the logs, because the restart in step 6 replaces the pod and a pod's log is lost
   with it (the hourly export cannot have copied what was written since its last run):

   ```bash
   bash scripts/audit_export_now.sh
   ```

   **Expect:** the Job's log ending in a line such as `{"pods": 7, "files": 5, "lines": 118}`.

3. **Send the notice** (section 4) and wait for the window.

4. **Change the pins.** This edits `versions.env`, the Dockerfile's `ARG KEYCLOAK_IMAGE`
   default and the image line of `k8s/base/keycloak.yaml`, and nothing else. It pulls the
   official image to read its digest; a full pinned reference given as a third argument skips
   the pull.

   ```bash
   bash scripts/set_keycloak_version.sh 26.8.2 0.8.0
   git diff --stat
   ```

   **Expect:** five lines naming `KEYCLOAK_VERSION`, `KEYCLOAK_IMAGE`, `KEYCLOAK_LOCAL_IMAGE`,
   the Dockerfile's `ARG` and the manifest's `image:`, and `git diff --stat` showing the
   three files.

5. **Build the image and load it into the cluster.**

   ```bash
   bash scripts/build_keycloak_image.sh
   ```

   **Expect:** `The image reports: Keycloak 26.8.2` and `The node has
   hospital-iam-keycloak:0.8.0.` The script stops if the image does not report the version in
   `versions.env`. Older images stay on the node.

6. **Deploy.** The old pod stops and the new one starts; the new one migrates the database
   when it starts.

   ```bash
   k apply -k k8s/base
   time k -n hospital-iam rollout status deploy/keycloak --timeout=600s
   ```

   The command applies the whole base with kustomize and not the Keycloak file on its own,
   because the file names the password blocklist as a ConfigMap whose name kustomize completes
   with a hash. Applied alone, the new pod stays at `Init:0/1` with the event
   `configmap "keycloak-password-blocklist" not found`.

   **Expect:** `deployment "keycloak" successfully rolled out`. Note the `time` figure; it is
   the outage.

7. **Read the log for the migration.**

   ```bash
   k -n hospital-iam logs deploy/keycloak | grep -iE "Keycloak 26|Updating database|Migrat"
   ```

   **Expect (patch):** `Keycloak <version> on JVM` and `Updating database`, with no
   `Migrating older model` line.
   **Expect (minor):** the same, then one `Migrating older model to <version>` line for each
   version the migration passes (here 26.8.0 and 26.8.2), each followed by a
   `migrated realm master to <version>` line and a `migrated realm hospital to <version>` line.

8. **Verify the system.**

   ```bash
   bash scripts/verify_phase5.sh
   bash scripts/verify_phase4.sh
   python3 scripts/test_sso.py grid
   python3 scripts/test_sso.py admin
   ```

   **Expect:** `0 failure(s)` twice, `20 passed, 0 failed.` and `6 passed, 0 failed.`
   `verify_phase5.sh` confirms the Deployment's image, the version in the server log and
   the version in the database schema. `grid` signs in as each of the six roles, checks
   single sign-on and all 13 pages against the role matrix, and checks that the audit events
   carry the client address. Then open the administration console at
   `https://iam-admin.hospital.test/`, realm `hospital`, Events, and confirm that the sign-ins
   just made are listed.

9. **Verify that enrollments survived (if step 1 was done).**

   ```bash
   python3 scripts/test_restore.py verify
   ```

   **Expect:** `5 passed, 0 failed.`: the user signs in with the existing authenticator and
   is not asked to enroll again, and the realm's signing key ids are unchanged.

10. **Finish.** Remove the test users, take a backup at the new version, and keep the
    pre-upgrade backup from step 2 outside the cluster until the next upgrade.

    ```bash
    python3 scripts/test_restore.py cleanup
    bash scripts/backup_now.sh
    bash scripts/verify_phase5.sh
    ```

    **Expect:** `0 failure(s)`, with the newest backup under an hour old.

Only after step 10 is the pre-upgrade backup optional. Until then it is the rollback.

## 6. If a check fails

| Symptom | Likely cause and action |
|---|---|
| `rollout status` times out | `k -n hospital-iam logs deploy/keycloak` and `k -n hospital-iam describe pod -l app.kubernetes.io/name=keycloak`. An image that is not on the node shows `ErrImagePull`: repeat step 5 |
| `set_keycloak_version.sh` says `Cannot write` | One of the three files is read-only. The message names it; `ls -lO versions.env keycloak/Dockerfile k8s/base/keycloak.yaml` shows whether a permission or a file flag is the cause. Nothing was changed |
| `build_keycloak_image.sh` says the image does not report the version | The pinned digest does not match the tag. Do not continue; repeat step 4 so that the digest is read again |
| The new pod stays at `Init:0/1` | Either the init container is waiting for PostgreSQL (`k -n hospital-iam logs deploy/keycloak -c wait-for-postgres`), or the Keycloak file was applied without the rest of the base and the ConfigMap `keycloak-password-blocklist` was not found (`k -n hospital-iam describe pod -l app.kubernetes.io/name=keycloak`). Run `k apply -k k8s/base` |
| The log shows migration errors, or Keycloak restarts repeatedly | Do not retry the upgrade in place. Roll back (section 7), then read the error |
| `verify_phase5.sh` fails on the schema version | The new Keycloak has not finished migrating, or did not run. Read the log and the pod's state before anything else |
| Sign-in works but a check in step 8 fails | Decide with the release notes whether it is a configuration change that the new version needs (section 9) or a defect; if it cannot be fixed within the window, roll back |

## 7. Rollback

Roll back when the upgrade cannot be verified within the window. The pre-upgrade backup is
the only way back, and everything written after it is lost: new users, password changes,
enrollments and the events since then. Put the cost to the system's owner before choosing a
rollback over a fix.

```bash
bash scripts/set_keycloak_version.sh 26.7.5 0.7.1
bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg
```

Use the old version and tag, and the file written down in step 2. The first command points
the repository back at the old image (it pulls the official image to read its digest; the
full pinned reference of the old image is also in the earlier commit of `versions.env`, and can
be given as a third argument instead). The second stops
Keycloak, recreates the database from the backup and starts the image the repository now
names. The old image is still on the node, so nothing is built. The script asks for the word
`RESTORE`.

Then verify, as in section 5:

```bash
k -n hospital-iam logs deploy/keycloak | grep -iE "Keycloak 26|Updating database|Migrat"
python3 scripts/test_restore.py verify
python3 scripts/test_sso.py grid
bash scripts/verify_phase5.sh
```

**Expect:** the old version in the log and no `Migrating older model` line; `5 passed`;
`20 passed`; `0 failure(s)`. Record the rollback, the reason and the changes that were lost.

To try again later, repeat the procedure from step 4. In the rehearsal the upgrade ran again
on the restored database with the same migration lines.

Do not restore a backup written by a newer Keycloak under an older image. A backup from 26.8.2
restored under 26.7.5 gives the sign-in failures described at the top of this document.
The backup file name carries only the time, so match it with the change record.

## 8. After the upgrade

1. Commit the three changed files with a message that names the versions.
2. Update the pinned versions in `README.md` (the Keycloak row and the local image tag) and the
   version references in the documents that name them.
3. Tag the commit that records the new version, for example `keycloak-26.8.2`, so the
   repository state that matches a deployed version can be found again.
4. Record in the change record: the old and new versions, the backup file taken first, the
   time of the upgrade, the `time` figure from step 6 and the results of step 8.
5. Delete the old images from Docker and the node only when no rollback to them is
   conceivable (that is, after the next upgrade has been verified).
6. Walk the console steps of the runbooks in `docs/runbooks/` again on a test account, because
   they use the console's own wording (`Logout all sessions`, `Set password`, `Leave`), which a
   Keycloak minor release can change, and record any correction in the runbook.

## 9. Release-note review for this system

Each change in the upgrading guide was judged against what this system uses: the OpenID Connect
clients of the three applications, groups mapped to roles, mandatory TOTP, brute-force
protection, and the admin API used by the scripts. The system has no SAML client or broker,
no external identity providers, no X.509 authentication, no email delivery (credentials are
handed over out of band), no authorization services and no custom providers or themes.

| Version | Change in the guide | Effect here |
|---|---|---|
| 26.7.5 | Client policy "source groups" condition matches full group paths | No client policies are defined |
| 26.7.5 | Disabled or removed clients are left out of `aud` and `resource_access` | All three clients are enabled |
| 26.7.5 | Generated certificate names are truncated to 64 characters | Keycloak generates no certificates; TLS ends at nginx |
| 26.8.0 | The SCIM API and client secret rotation are on by default | Neither is used; the hospital realm has `scimApiEnabled` set to false. Switching the SCIM feature off for the whole server is a decision for the hardening phase |
| 26.8.0 | Brute-force counters ("login failures") are stored in the database by default | Applies: the realm locks an account for up to 15 minutes after 5 failures. The settings did not change; see the limitations |
| 26.8.0 | Callers with only `view-clients` no longer see client secrets | No such callers |
| 26.8.0, 26.8.1 | Upstream identity-provider logout, IdP mappers, X.509 and back-channel logout changes | No identity providers or X.509 |
| 26.8.1 | StartTLS is required when enabled for email | No email is configured |
| 26.8.2 | Admin REST tokens must carry the `kc-admin-api` scope and audience, or get 401 | Applies to the scripts. `test_sso.py admin` (6 passed) and the administrator checks of `test_restore.py verify` passed on 26.8.2 |
| 26.8.2 | Creating or changing protocol mappers through the admin API needs realm-management permission | The scripts act through the `iam-automation` client, whose roles cover the `hospital` realm and read-only access to the master realm (Part 2, Phase 6); the bootstrap administrator no longer exists |
| 26.8.2 | SAML SOAP request limit; SAML broker and adapter checks; token-exchange expiry | No SAML or token exchange |

The rehearsal ran against the real system on both versions and every check in section 5
passed, which is the stronger evidence; the table records why nothing was expected to fail.

## 10. Other components

Only Keycloak is covered here. Each of these has its own upgrade path, its own release notes
and its pin in `versions.env`, and none was rehearsed in this phase:

- **Kubernetes and the kind node image** (`K8S_NODE_IMAGE`, `KIND_VERSION`): moving the node
  image means recreating the cluster, which loses the database volume and the backup volume.
  Fetch a backup to the workstation first.
- **Calico** (`CALICO_VERSION`): enforces the network policies; follow Calico's upgrade guide
  and run `bash scripts/test_isolation.sh` afterwards.
- **cert-manager** (`CERT_MANAGER_VERSION`): issues the certificates; follow its upgrade guide.
- **PostgreSQL** (`POSTGRES_IMAGE`): a new patch release of the same major version is a tag
  change. A new major version cannot read the old data directory; it needs a dump and a restore
  into a new database (or `pg_upgrade`). The backup job runs the same image, so it follows the
  server.
- **nginx and the Python base image** (`NGINX_IMAGE`, `PYTHON_IMAGE`): image changes; rebuild
  or re-apply and run `bash scripts/verify_phase4.sh`.

## 11. Limitations

- *One replica, so every upgrade is an outage.* Keycloak supports rolling updates for patch
  releases within a minor version, but only when more than one node runs. This system runs
  one, with the `Recreate` strategy.
- *The outage was timed for one run only.* The second 26.8.2 upgrade took 16 seconds from the
  new pod's creation to Ready; the patch upgrade and the first minor upgrade were not timed.
- *Rollback loses data.* Whatever was written after the pre-upgrade backup is gone. Keep the
  window quiet, or take the backup as close to the start as possible.
- *Brute-force lockout was not repeated after the upgrade to 26.8.2.* The 26.8 release moved
  its counters into the database. The realm's settings are unchanged, and sign-in, single
  sign-on and the role matrix passed, but the lockout itself was not re-tested on the
  cluster.
- *A real database takes longer.* The migration, the backup and the restore were measured on
  eleven users.
- *The local image tag is a convention, not enforced.* Rebuilding under an existing tag
  changes what the tag names; the procedure assigns a new tag for every build.
- *No automatic notice of new releases.* The version policy depends on a person reading the
  release announcements.
