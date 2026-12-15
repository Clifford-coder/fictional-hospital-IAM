# Runbook: onboarding a new staff member

Gives a new employee an account that reaches exactly the pages their job needs, and shows
that it does. Used by the IT administrator on duty. All names in the examples are fictional.

| | |
|---|---|
| **Trigger** | A ticket from the new employee's manager, confirmed by Human Resources |
| **Who performs it** | A named administrator (`ivy.it.admin`, `sam.it.admin`) |
| **Who approves** | The approver of the department group (table below) |
| **Result** | An enabled account in exactly one department group, no direct role, a temporary password, an authenticator enrolled and a new password chosen by the employee at the first sign-in |

## 1. Request and approval

The request is a ticket. It is not actioned until it names:

1. the employee's full name and start date, confirmed by Human Resources;
2. the department group wanted, approved by the person in the right-hand column;
3. a telephone number for the employee taken from the Human Resources roster (used in step 5).

| Group | Role it carries | Approved by |
|---|---|---|
| Nursing | `nurse` | Director of Nursing |
| Medicine | `physician` | Chief Medical Officer |
| Front Desk | `scheduler` | Patient Access Manager |
| Analytics | `report-analyst` | Director of Quality and Analytics |
| Compliance | `compliance-auditor` | Compliance Officer |
| IT | `it-admin` | IT Director, and the Compliance Officer |

Rules that do not change:

- **Exactly one department group.** A person who needs the duties of two groups is a decision
  for both approvers and is recorded in the ticket; it is not done by adding a role.
- **Never a role assigned directly to the user.** Roles come from the group only. The
  quarterly access review reports any direct role as a finding.
- **Accounts for administrators of the identity system** (the master realm) are not created
  with this runbook.

## 2. Choose the username

| Part | Rule | Example |
|---|---|---|
| Username | `firstname.lastname`, lower case, ASCII letters only (accents, hyphens and apostrophes dropped) | `taylor.quinn` |
| Duplicate, only if the plain name is already taken | Add a numeral to the later account | `taylor.quinn2` |
| Email | `username@example.org` | `taylor.quinn@example.org` |
| First and last name | As on the Human Resources record | Taylor, Quinn |

Check the name is free before choosing it: `python3 scripts/user_status.py taylor.quinn` answers
`No user named taylor.quinn in realm hospital.` when it is. Use the plain form in that case;
the numbered form is only for a name that command finds.

## 3. Create the account

Open `https://iam-admin.hospital.test/` and sign in with your own named account. In the left
menu choose **Manage realms**, then **hospital**. Before any step in the console, check that the name at the top left of the left menu reads `Hospital IAM (Fictional)` (the master realm shows `Keycloak`) and that the address contains `#/hospital/`. The master realm holds only administrators; a user created there has no department groups to join.

1. **Users**, then **Add user**.
2. Leave **Required user actions** empty. The realm adds the authenticator enrolment itself.
3. Turn **Email verified** on. Fill **Username**, **Email**, **First name** and **Last name**.
4. Choose **Join Groups**, tick the one approved group and choose **Join**.
5. Choose **Create**. The message is `The user has been created`.
6. Open the **Credentials** tab and choose **Set password**. Enter a temporary password in
   both fields, leave **Temporary** on and choose **Save**, then **Save password**. The message
   is `The password has been set successfully`.

Generate the temporary password in a terminal; do not invent one:

```bash
python3 -c "import secrets,string;a=string.ascii_letters+string.digits;print(''.join(secrets.choice(a) for _ in range(20))+'-Aa1')"
```

## 4. Check the account before handing it over

From the repository root, with the environment loaded:

```bash
. scripts/k8s_env.sh
python3 scripts/user_status.py taylor.quinn --expect enabled,one-group,group=Nursing,role=nurse,no-direct-roles,no-otp,action=UPDATE_PASSWORD
```

Replace the group and role with those of the ticket. Every line must be `[ OK ]` and the last
line `All conditions hold.` A `[FAIL]` line names the condition; correct it in the console and
run the command again. The command shows the **effective** role and the group it comes from,
which is the check that the account will receive the access the ticket approved.

## 5. Hand over the credentials

- The **username** may be sent to the employee's manager by email.
- The **temporary password** is given by telephone, to the number on the Human Resources
  roster, or in person. It is never sent by email or chat, and never in the same message as
  the username.
- Tell the employee what will happen at the first sign-in (step 6) and that the authenticator
  is an application on their own phone.

## 6. The employee's first sign-in

The employee opens `https://iam.hospital.test/realms/hospital/account/` and:

1. enters the username and the temporary password;
2. on **Mobile Authenticator Setup**, scans the code with an authenticator application (or
   chooses *Unable to scan* and types the key), enters the six-digit code, gives the device a
   name and chooses **Submit**;
3. on **Update password**, chooses a new password of at least 14 characters (the policy also
   refuses the user's name, the last five passwords and the hospital's list of common
   passwords) and chooses **Submit**.

The account page opens. The sign-in is complete only after all three steps.

## 7. Check the access

Confirm the account state:

```bash
python3 scripts/user_status.py taylor.quinn --expect enabled,otp,no-actions,one-group,role=nurse
```

Then, with the employee (or signed in as them on their first day), open
`https://apps.hospital.test/ehr/`, then the wiki and the dashboard. The second and third
applications must open without asking for a password again. Each application's home page
lists every page with `Allowed` or `Denied`; compare it with the role's row in
`docs/role-matrix.md`, open one allowed page and confirm that one denied page answers 403.

## 8. What the audit log shows

```bash
python3 scripts/audit_query.py admin-actions 1 | grep taylor.quinn
```

The command lists every administrator event of the day, so the `grep` keeps the new user's lines.
Events from before the bootstrap administrator was removed are labelled `an account that no
longer exists`; that is expected. The list holds, under your name, `CREATE USER users/taylor.quinn` and `ACTION USER
users/taylor.quinn/reset-password`. A group chosen on the Add user form is part of the create
event; a group joined later from the Groups tab is a separate `GROUP_MEMBERSHIP` event. The
employee's own sign-in steps appear with `python3 scripts/audit_query.py signins
taylor.quinn` (`LOGIN`, `UPDATE_TOTP`, `UPDATE_PASSWORD`).

## 9. Record

In the ticket: the approver, the group, the time of creation, the result of step 4, how the
password was handed over, the result of step 7. Close the ticket when the employee has signed
in.

## Problems

| Symptom | Cause and action |
|---|---|
| The password is refused at creation | It breaks the policy (14 characters or more, not the username, not on the blocklist). Use the generator in step 3 |
| The user can sign in but every page is denied | The account is in no group. Open the user's **Groups** tab and join the approved group, then ask the user to sign in again |
| A page is denied that the role should reach | The user's session predates the group change. Choose **Logout all sessions** on the **Sessions** tab and sign in again |
| The employee's code is refused | The phone's clock is wrong. Set the phone to automatic time and use the next code |
| The employee is locked out after wrong passwords | Five failures lock the account for a while (`Temporarily locked` switch on the **Details** tab). Wait, or switch it off after the identity check of the MFA reset runbook |

## Rehearsal record

Performed on the cluster, with fictional users. Times are America/New_York local time; every row was performed by the named administrator `ivy.it.admin`.

| Date | Performed by | Subject | Start | End | Elapsed | Changes made to the runbook |
|---|---|---|---|---|---|---|
| 2026-12-15 | ivy.it.admin | `taylor.quinn`, Nursing | 13:46:28 | 14:26:40 | 40 min 12 s overall; about 9 min from the account's creation to the final check on the corrected path | Two mistakes cost most of the time (the master realm chosen instead of hospital, then a username with a numeral added). Added the realm check, reworded the naming table, filtered the audit output with `grep`, and noted that events before the bootstrap administrator's removal carry the label `an account that no longer exists` |
