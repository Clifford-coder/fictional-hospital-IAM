# Runbook: offboarding and role changes

Ends a person's access to all three systems in one procedure, and moves a person from one
role to another. Used by the IT administrator on duty. All names in the examples are fictional.

| | |
|---|---|
| **Trigger** | Scheduled: Human Resources' notice of a departure date. Urgent: dismissal for cause, a suspected compromise of the account, or an instruction from the Security Officer or the Compliance Officer |
| **Who performs it** | A named administrator. On the urgent path the first two steps may start on a spoken request; the ticket follows the same day |
| **Who approves** | Scheduled: Human Resources' notice is the approval. Urgent: the person who gave the instruction is named in the ticket |
| **Result** | The account is disabled, signed out everywhere, in no group, with a password nobody knows; the record is kept for 365 days, then deleted |

## How long an application session lasts after the account is disabled

Disabling an account stops every new sign-in at once. It does **not** end what is already
open, so two more things are done: Keycloak's sessions are ended, and the applications are
told about it. Measured by `python3 scripts/test_sso.py revocation` on the cluster:

| Case | What was done | Result |
|---|---|---|
| A | Account disabled and all Keycloak sessions ended | The EHR still served the user at 297 seconds and refused at 302 seconds. This is the realm's 300-second access token lifespan: each application keeps its own session until that token expires |
| B | The same, then the applications restarted | The EHR refused the user 4 seconds after |

**Scheduled departure:** the window of up to 5 minutes is accepted.

**Urgent:** use the emergency lever as soon as the account is disabled and signed out:

```bash
. scripts/k8s_env.sh
k -n hospital-iam rollout restart deploy/sample-app
k -n hospital-iam rollout status deploy/sample-app
```

The applications keep their sessions in memory, so the restart signs every user out of all
three applications. Other staff sign in again without typing anything, because their Keycloak
session is still open; the interruption lasts a few seconds. On this cluster the restart
finished in 2 seconds, and the user's next request was refused as soon as `rollout status`
reported `successfully rolled out`. Members of the `iam-operators`
group may run it (`docs/role-matrix.md`).

## Scheduled path

Open `https://iam-admin.hospital.test/`, sign in with your own named account, choose **Manage
realms** and **hospital**, then **Users** and open the person. Before any step in the console, check that the name at the top left of the left menu reads `Hospital IAM (Fictional)` (the master realm shows `Keycloak`) and that the address contains `#/hospital/`. The master realm holds only administrators; a user created there has no department groups to join. Do the steps at the
time the departure takes effect.

1. **Disable.** On the **Details** tab turn **Enabled** off. In the dialog `Disable user?`
   choose **Disable**. The message is `The user has been saved`.
2. **End all sessions.** On the **Sessions** tab choose **Logout all sessions** and confirm.
   The dialog's wording speaks of "active subjects in this realm"; it ends this user's
   sessions only (checked: another user's session survived).
3. **Remove the group.** On the **Groups** tab choose **Leave** on the department group and
   confirm. The user then holds no role.
4. **Replace the password.** On the **Credentials** tab choose **Set password**, enter a
   random value that is not written down, switch **Temporary** off, save and confirm. This
   also makes the old password useless if the account is ever enabled by mistake.
   ```bash
   python3 -c "import secrets,string;a=string.ascii_letters+string.digits;print(''.join(secrets.choice(a) for _ in range(30))+'-Aa1')"
   ```
   Keep the value on the screen for step 6 and then close the terminal.
5. **Check the state.**
   ```bash
   python3 scripts/user_status.py taylor.quinn --expect disabled,no-groups,no-role,no-direct-roles,no-sessions,no-offline-sessions
   ```
   Every line must be `[ OK ]`. This also reports the offline sessions of the three
   applications; the realm does not issue offline tokens, so none are expected.
6. **Verify with a refused sign-in.** In a private browser window open
   `https://iam.hospital.test/realms/hospital/account/` and sign in as the user with the
   password of step 4. The page must answer `Account is disabled, contact your
   administrator.` and the account page must not open. Then:
   ```bash
   python3 scripts/audit_query.py signins taylor.quinn
   ```
   The newest line is `LOGIN_ERROR` with `error=user_disabled`.
7. **Record** in the ticket the time of each step, the output of step 5 and the refused
   sign-in of step 6.

## Urgent path

1. Steps 1 and 2 of the scheduled path, at once.
2. The emergency lever (above), and wait for `successfully rolled out`.
3. Steps 3 to 6 of the scheduled path.
4. Name in the ticket who gave the instruction, the time it was given and the time the
   lever was used. If the cause is a suspected compromise, also list the user's recent
   sign-ins (`python3 scripts/audit_query.py signins taylor.quinn`) and send the list to the
   Security Officer.

## Retention of the disabled record

The disabled account is kept for **365 days** after the departure date, which matches the
retention of administrator events, so that an event naming the user can be read against the
account. At the quarterly access review (`access-review.md`) an account that has been
disabled for more than 365 days is deleted: **Users**, the account, **Action**, **Delete**.
Named administrators and the break-glass account are never deleted, because an
administrator's identifier in an audit record resolves to a name only while the account exists.
A person who returns is given a new account; the old one is not re-enabled.

## Role change (mover)

A change of role is a change of group. The old group is left and the new one joined in the
same sitting, so the person is never in both.

1. The ticket names the new group and is approved by its approver (`onboarding.md`, step 1),
   with the person's former manager informed.
2. **Groups** tab: **Leave** the old group, confirm; **Join Group**, tick the new group,
   **Join**.
3. **Sessions** tab: **Logout all sessions**, so that the next sign-in carries the new role.
4. Check:
   ```bash
   python3 scripts/user_status.py taylor.quinn --expect enabled,one-group,group=Medicine,role=physician,no-direct-roles,no-sessions
   ```
5. The person signs in again and opens the pages of the new role.

An application keeps the roles from the token it was given at sign-in until that token
expires. A person who moves to a role with **less** access can therefore still use the old
access for up to 5 minutes after step 3. If that matters (the old role could sign orders or
see audit views), use the emergency lever once step 3 is done.

## Problems

| Symptom | Cause and action |
|---|---|
| `user_status.py` shows `1 active` session after step 2 | The person signed in again between the steps. The account is disabled, so that cannot happen after step 1; repeat step 2 and look at the session's time |
| The refused sign-in in step 6 says `Invalid username or password` | The password typed is not the one set in step 4, or the user name is wrong. Set the password again |
| `no-offline-sessions` fails | An offline session exists, which this realm does not issue. Report it to the Security Officer before ending it (**Sessions** page of the realm, filter *All session types*) |

## Rehearsal record

Performed on the cluster, with fictional users. Times are America/New_York local time; every row was performed by the named administrator `ivy.it.admin`.

| Date | Performed by | Subject | Start | End | Elapsed | Changes made to the runbook |
|---|---|---|---|---|---|---|
| 2026-12-15 | ivy.it.admin | Scheduled path: `taylor.quinn` | 14:49:14 | 14:57:25 | 8 min 11 s from the first console action: console steps 1 min 38 s, refused sign-in 3 min 29 s after disabling (`LOGIN_ERROR`, `user_disabled`) | Added the realm check |
| 2026-12-15 | ivy.it.admin | Role change: `casey.morgan`, Nursing to Medicine | 15:04:49 | 15:06:17 | 1 min 28 s | None to the steps; the sessions were ended between leaving and joining, which the outcome check accepted |
| 2026-12-15 | ivy.it.admin | Urgent path: `casey.morgan` | 16:15:22 | 16:21:35 | 6 min 13 s; the application restart took 2 s (16:27:26 to 16:27:28 on a repeat), and the open EHR page asked for a sign-in afterwards; the refused sign-in followed at 16:22:19 | Added the measured restart time |
