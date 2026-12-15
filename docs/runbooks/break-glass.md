# Runbook: the break-glass administrator account, and an identity system that is down

The break-glass account is the way into the administration console when no named
administrator can sign in. It exists so that a lost authenticator, a locked account or an
absent administrator cannot leave the hospital unable to change who has access. Its use is
rare, witnessed, recorded and followed by a new password and authenticator.

| | |
|---|---|
| **Account** | `break-glass`, in the master realm, with the administrator role |
| **Credentials** | A password and an authenticator secret in the sealed file `break-glass.txt` in `~/.hospital-iam-admin/` of the IT Director's designated workstation (mode 600), and one sealed printed copy in the IT Director's safe. They exist nowhere else: not in the repository, the cluster, a ticket, a chat or an email |
| **Who may use it** | The IT Director, or the administrator on call with the IT Director's (or the Compliance Officer's) agreement by telephone, with a second person present who watches the use and signs the ticket |
| **When** | Only when neither `ivy.it.admin` nor `sam.it.admin` can sign in **and** a change cannot wait: both authenticators lost, both accounts locked or disabled, both administrators unavailable during an urgent offboarding, or the named accounts refused for a reason being investigated |
| **Not for** | Convenience, a forgotten password that the other administrator can reset, or routine work |

## 1. Before using it

1. Try the other named administrator. Reset a named administrator's authenticator or password
   from the other named account (`mfa-reset.md`) in preference to using this account.
2. Open a ticket **before** signing in: the reason, who authorises it (by name), the second
   person present, and what you intend to change.

## 2. Using it

1. On the workstation that holds the file, read the username and password from
   `~/.hospital-iam-admin/break-glass.txt` in a text editor (on macOS,
   `open -e ~/.hospital-iam-admin/break-glass.txt`). Do not paste them into a chat, a ticket
   or a shell history, and close the editor without saving when finished.
2. Use a browser session in which no named administrator is signed in: another browser, or
   after signing out of the console. Two private windows of one browser share a session.
3. Open `https://iam-admin.hospital.test/`, type `break-glass` and the password, and **do not
   yet** press Sign in.
4. Print the current authenticator code (the secret is not shown), press Sign in, and enter
   the code within the seconds printed:
   ```bash
   python3 scripts/admin_setup.py break-glass-code
   ```
   A code lives 30 seconds, so print it last. Keycloak refuses a code it has already seen:
   print a new one if a sign-in fails.
5. Do only what the ticket names. The second person records each change as it is made.
6. Choose the user menu at the top right and **Sign out** when finished.

## 3. Detection

There is no alert. Use is found by:

- the daily check: `python3 scripts/routine_checks.py daily` reports `[FAIL] the break-glass
  account was used or tried N time(s) in the last 24 hours` until a reason is recorded;
- the full record at any time:
  ```bash
  python3 scripts/audit_query.py breakglass
  ```
  which lists every sign-in, failure and sign-out of the account and every administrator
  action taken under it, from the live pod log, the archive and Keycloak's stored events.

Every sign-in is therefore expected to match a ticket opened under step 1. A sign-in without a
ticket is a security incident for the Security Officer.

## 4. Afterwards (within 24 hours)

1. **Compare** `python3 scripts/audit_query.py breakglass` with the ticket. Every action in
   the record must be one the ticket names.
2. **Restore normal access:** reset the named administrator's authenticator or password
   (`mfa-reset.md`) so the break-glass account is not needed again.
3. **Rotate** the credentials, because they were exposed on a screen and a keyboard. Sign-in
   of a named administrator is asked for; the script takes its password and current code at
   a prompt:
   ```bash
   python3 scripts/admin_setup.py rotate-break-glass
   ```
   It sets a new password, removes the old authenticator, enrols a new one, writes the new
   `break-glass.txt` (mode 600), ends the account's sessions and proves the new credentials
   with one console sign-in. The rotation is itself recorded as break-glass sign-ins
   (the enrolment and the proof); note their times in the ticket.
4. **Replace the sealed copy:** print the new file, seal it in the safe, destroy the old
   printed copy and shred any other copy of the old file.
5. **Close the ticket** with the times, the people, the actions and the comparison of step 1.
   The Compliance Officer reads these tickets at the quarterly access review.

A drill (`python3 scripts/admin_setup.py drill-break-glass`) proves that the sealed credentials
still work. It is a use of the account and appears in the record; run it after a rotation and
once a year, with a ticket.

## 5. When the identity system itself is down

The three applications ask Keycloak for a sign-in and keep what it returns for the lifetime
of the access token, 5 minutes. When Keycloak is unreachable, people already signed in lose
the applications within 5 minutes and no one can sign in. The applications have no local
login: this is by design, because a local login would be a second password to manage. The
break-glass account is no help here (it too signs in through Keycloak); the way out is to
restore Keycloak.

| Step | Who | Action |
|---|---|---|
| 1 | The administrator on call | Look: `python3 scripts/routine_checks.py daily` (it reports `workload(s) not serving`, a pod `terminating`, and `the Keycloak checks stopped` when Keycloak does not answer), then `k -n hospital-iam get pods`, `k -n hospital-iam logs deploy/keycloak --tail=50` and `k -n hospital-iam logs postgres-0 --tail=50` |
| 2 | The administrator on call | A pod not Ready: follow its error. A pod that is stuck: `k -n hospital-iam rollout restart deploy/keycloak`. No Keycloak pod at all (`get deploy` shows `0/0`): `k -n hospital-iam patch deploy/keycloak -p '{"spec":{"replicas":1}}'`, then `k -n hospital-iam rollout status deploy/keycloak` |
| 3 | The administrator on call | Data lost or the database damaged: `docs/backup-restore.md`, section 6. The measured outage of the restore itself was 10 to 21 seconds; finding and choosing the backup is the longer part |
| 4 | **The IT Director and the clinical operations lead, together** | Decide at once, if service will not be back in minutes, to declare downtime. During downtime the wards use the paper downtime procedures (printed charts, order forms and schedules), and the clinical operations lead tells the units. The IT Director tells them when to return |
| 5 | The administrator on call | After recovery: `python3 scripts/routine_checks.py daily`, then `python3 scripts/test_sso.py grid` outside clinical hours, and the data entered on paper is the units' to re-enter |
| 6 | The IT Director | A written account of the outage for the Compliance Officer: when it began, what was lost (up to 24 hours of identity changes if a backup was restored), what was done |

If a restore returns the system to an earlier time, users created, disabled or moved since
that backup are re-done from the tickets of that period. **A restore can bring back an
account that was disabled after the backup: re-run the offboarding check
(`user_status.py USER --expect disabled,no-groups`) for every offboarding ticket since the
backup before declaring recovery.**

## Problems

| Symptom | Cause and action |
|---|---|
| The sign-in is refused with the right password | The code was already used or the 30-second step ended. Print the code again and use it at once |
| `break-glass-code` says the file is not in the expected format | The file was edited. Restore it from the sealed copy |
| The account is locked | Five wrong attempts lock it for up to 15 minutes. Wait; do not retry in a loop |
| `rotate-break-glass` is refused at its first step | The named administrator's password or code was wrong, or the code was used within the last 30 seconds |
| `rotate-break-glass` stopped after the password changed | The new password is not yet saved. Run it again: it sets another, and writes the file only after the new authenticator is enrolled |

## Rehearsal record

Performed on the cluster, with fictional users. Times are America/New_York local time; every row was performed by the named administrator `ivy.it.admin`.

| Date | Performed by | Subject | Start | End | Elapsed | Changes made to the runbook |
|---|---|---|---|---|---|---|
| 2026-12-15 | ivy.it.admin | Use, detection, rotation and outage drill of the `break-glass` account | 16:36:05 | 16:51:31 | 15 min 26 s overall; console session 16:43:59 to 16:44:27 (28 s); the first outage drill took under 1 min | The first attempt used a code printed too early and expired, so the code is now printed last and a separate browser session is required. The outage drill crashed `routine_checks.py` (a dropped connection) and missed a Deployment scaled to zero; both fixed, and the break-glass outage table now names the lines the check prints |
| 2026-12-15 | ivy.it.admin | Outage drill repeated after the fix: Keycloak scaled to zero and back | 17:04:10 | 17:04:19 | 9 s from scaling down to `successfully rolled out`; the daily check showed the terminating pod, the scaled-to-zero workload and `the Keycloak checks stopped`, with no traceback | None |
