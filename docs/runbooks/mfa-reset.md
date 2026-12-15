# Runbook: resetting a user's authenticator (MFA)

Used when a staff member has lost, replaced or reset the phone that holds their authenticator
application and can no longer sign in. The reset removes the old authenticator; the user
enrols a new one at the next sign-in. Because the reset is the one step that lets someone
sign in without the second factor, the identity check comes first and is written down.

| | |
|---|---|
| **Trigger** | A request from the user (telephone, in person or the service desk) that they cannot produce an authenticator code |
| **Who performs it** | A named administrator |
| **Who approves** | The identity check of step 1 is the approval. The user's manager confirms by a second channel |
| **Result** | The user has no authenticator and no open session; at the next sign-in Keycloak asks them to enrol a new one; the password is unchanged unless the phone may be in someone else's hands |

## 1. Identity check (before touching the account)

Do one of the following. A request by email, chat or an unrecognised telephone number is not
enough on its own.

- **In person:** the user shows their hospital badge and a second photo identification. The
  administrator compares the name with the Human Resources roster.
- **By telephone:** the administrator ends the call and calls back **the number on the Human
  Resources roster**, never the number the request came from. The user states their full
  name, employee number and manager's name, and the manager confirms the request by a message
  from their own account or a call.

Write in the ticket: who was checked, the method, who confirmed, and the time. If the check
fails or is doubtful, do not continue; tell the Security Officer.

## 2. Remove the old authenticator

Open `https://iam-admin.hospital.test/`, sign in with your own named account, choose **Manage
realms** and **hospital**, then **Users** and open the person. Before any step in the console, check that the name at the top left of the left menu reads `Hospital IAM (Fictional)` (the master realm shows `Keycloak`) and that the address contains `#/hospital/`. The master realm holds only administrators; a user created there has no department groups to join.

1. On the **Credentials** tab find the row of type **Otp** (it carries the name the user gave
   the device). Open its menu and choose **Delete**, then **Delete** in the dialog
   `Delete credentials?`. The message is `The credentials has been deleted successfully`.
2. On the **Sessions** tab choose **Logout all sessions** and confirm. Sessions that are
   already open survive the removal of the authenticator, so they are ended here.
3. **If the phone was lost or stolen** (not only replaced), also set a new temporary password
   so that whoever holds the phone cannot use a saved password: **Credentials**, **Set
   password**, a new value from the generator below, **Temporary** left on, **Save**, **Save
   password**. Hand it over as in `onboarding.md`, step 5.
   ```bash
   python3 -c "import secrets,string;a=string.ascii_letters+string.digits;print(''.join(secrets.choice(a) for _ in range(20))+'-Aa1')"
   ```

## 3. Check

```bash
. scripts/k8s_env.sh
python3 scripts/user_status.py taylor.quinn --expect enabled,no-otp,no-sessions
```

Every line must be `[ OK ]`.

## 4. The user enrols a new authenticator

Keep the user on the line, or beside you, and have them sign in **now** (until they do, anyone
who knows the password could enrol their own device):

1. Open `https://iam.hospital.test/realms/hospital/account/` and sign in with the password
   (the new temporary one, if step 2.3 was done).
2. On **Mobile Authenticator Setup** scan the code with the new phone, enter the six-digit
   code, name the device and choose **Submit**. If step 2.3 was done, Keycloak then asks for
   a new password.
3. The account page opens.

```bash
python3 scripts/user_status.py taylor.quinn --expect enabled,otp,no-actions
```

## 5. What the audit log shows

```bash
python3 scripts/audit_query.py admin-actions 1
python3 scripts/audit_query.py signins taylor.quinn
```

The administrator events hold `ACTION USER users/taylor.quinn/credentials/<id>` (the
authenticator's removal) under your name. The user's events hold `UPDATE_TOTP` and `LOGIN` for
the new enrolment.

## 6. Record

In the ticket: the identity check (step 1), the time of the removal, whether the password was
also reset, the result of step 3 and of step 4.

## Problems

| Symptom | Cause and action |
|---|---|
| The user signs in and is not asked to enrol | The authenticator was not removed. Open **Credentials** and look for the **Otp** row |
| The new code is refused | The new phone's clock is wrong. Set the phone to automatic time |
| The user is locked out after wrong codes | Five failures lock the account for up to 15 minutes. On the **Details** tab the **Temporarily locked** switch can be turned off once step 1 is done |
| The user cannot be reached | The reset waits; nothing is done on a request that cannot be checked |

## Rehearsal record

Performed on the cluster, with fictional users. Times are America/New_York local time; every row was performed by the named administrator `ivy.it.admin`.

| Date | Performed by | Subject | Start | End | Elapsed | Changes made to the runbook |
|---|---|---|---|---|---|---|
| 2026-12-15 | ivy.it.admin | `casey.morgan` (phone replaced) | 15:08:43 | 15:20:40 | 11 min 57 s: identity check about 4 min, authenticator removed 15:12:50, sessions ended 15:13:02, new enrolment 15:17:48 | Added the realm check |
