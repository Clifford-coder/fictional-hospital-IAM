# Runbook: quarterly access review

Once a quarter the people who own each department confirm, against the Human Resources roster,
that every account in the identity system belongs to a current employee in the right group, and
the administrators of the system confirm who administers it. The result is the evidence the
Compliance Officer's team reads.

| | |
|---|---|
| **When** | The first week of January, April, July and October; also after a reorganisation |
| **Who performs it** | A named administrator produces and acts on the export. Each department manager confirms their group. The Compliance Officer (or a delegate holding the `compliance-auditor` role) signs the result |
| **Input** | The Human Resources roster of current employees: a CSV file with a column named `username` (one account name per employee, in the form `firstname.lastname`), or a text file with one name per line |
| **Result** | A dated folder with the export and the findings, every finding resolved or explained in the ticket, and the Compliance Officer's sign-off |

## 1. Produce the export

Place the roster in the review folder (it is git-ignored, with the export), then run:

```bash
. scripts/k8s_env.sh
mkdir -p access-review && chmod 700 access-review
cp ~/Downloads/roster.csv access-review/roster.csv
python3 scripts/access_review.py --roster access-review/roster.csv
```

The script only reads. It writes `access-review/<date>-<time>/` (UTC; folder mode 700, files mode 600; one folder per run, so a second run never overwrites the first):

| File | Content |
|---|---|
| `users.csv` | Every user: name, email, enabled, groups, hospital roles, direct roles, authenticator, pending actions, last sign-in seen, findings |
| `groups.csv` | Every group: its role, its members and how many are enabled |
| `administrators.csv` | Every account in the master realm: the administrators of the identity system |
| `findings.txt` | The findings, which the command also prints |

"Last sign-in seen" is limited to the days Keycloak keeps events (90). A person who has not
signed in during that time shows `no sign-in in the stored events`.

## 2. Deal with each finding

A finding is a question, not a decision. For each, act as the table says and write the result
in the ticket.

| Finding | Meaning | Action |
|---|---|---|
| `disabled but still in group G` | Offboarding was not completed | Open the user, leave the group, then `python3 scripts/user_status.py USER --expect disabled,no-groups,no-sessions` |
| `enabled, in no group` | No access, or a missed step of onboarding | Ask the manager. Either join the approved group (`onboarding.md`) or offboard the account |
| `enabled, in N groups` | The policy is exactly one department group | Ask both approvers; leave the group not approved |
| `role assigned directly: R` | A role is assigned to the user instead of through a group | **Role mapping** tab: unassign it, and give the access through the right group if it is approved |
| `no authenticator` (with `(first sign-in pending)` when the account has never signed in) | The employee never finished the first sign-in, or lost the authenticator | Contact them; if the account is more than a week old and unused, offboard it |
| `no sign-in in the stored events` | Nobody has used the account in 90 days | Ask the manager whether the person still works there or is on leave; offboard if not |
| `not on the roster` | An **enabled** account for a person Human Resources does not list (a disabled account of a person who has left is expected to be off the roster and is dealt with in step 4) | Ask Human Resources. If the person has left, offboard now: this is the case the review exists for |
| `on the roster, no account` | An employee with no account | Not an error if they need none; otherwise onboard them |

The roster file may have a header row with a `username` column (alone or with other columns) or be a plain list of names; letter case is ignored. The roster compares names, not roles. The manager's confirmation of step 3 covers whether each
person is in the right group.

## 3. Managers confirm their group

Send each approver the member list of their group from `groups.csv` (not the whole export).
They answer in the ticket, for each member: correct, or move, or remove. A silent approver is
reminded once and then reported to the Compliance Officer, and the group's members are treated
as unconfirmed.

| Group | Confirmed by |
|---|---|
| Nursing | Director of Nursing |
| Medicine | Chief Medical Officer |
| Front Desk | Patient Access Manager |
| Analytics | Director of Quality and Analytics |
| Compliance | Compliance Officer |
| IT | IT Director |

## 4. Disabled accounts and the retention rule

The command prints `Disabled accounts:` and `Accounts in no group:`. Every disabled account
must be one of the departures in the tickets. For each, find the date it was disabled in the
ticket, and check:

```bash
python3 scripts/audit_query.py who-disabled taylor.quinn
```

In the console, check first that the realm is `hospital`: the name at the top of the left menu reads
`Hospital IAM (Fictional)` and the address contains `#/hospital/`. If the departure is more than 365 days ago (the command then answers `No stored administrator
event shows taylor.quinn being disabled`, because administrator events are kept 365 days),
delete the account: **Users**, the account, **Action**, **Delete**.
Named administrators and the break-glass account are never deleted.

## 5. The administrators of the identity system

Read `administrators.csv`. For each account: is the person still an administrator, is an
authenticator enrolled, and is it a temporary (bootstrap) account? Findings are prefixed
`master:`. The break-glass account is expected, and its use is reviewed with
`python3 scripts/audit_query.py breakglass` (`break-glass.md`). Any other administrator
account, or any without an authenticator, is removed or completed the same day.

Also read the administrators' own actions of the quarter, with someone other than the
administrators named in them:

```bash
python3 scripts/audit_query.py admin-actions 90
```

## 6. Run it again

When the last action is done, run step 1 again. The findings that remain are written in the
ticket with the reason each stands (for example, an employee on leave with no sign-in).

## 7. Hand over to the compliance team

The ticket holds: the date, the roster's date, the first and second `findings.txt`, each
manager's confirmation, the list of deleted accounts, and the Compliance Officer's sign-off.
The export folder is zipped, encrypted with the hospital's standard file encryption and attached
to the ticket; the folder on the workstation is then deleted, because it lists names and
group membership. Reviews are kept for six years with the hospital's other security records, the
same period as the audit archive.

## Problems

| Symptom | Cause and action |
|---|---|
| Master-realm sign-in times say they are not readable | The `iam-automation` client lacks the master-realm role `view-events`. In the console, realm **master**, **Clients**, `iam-automation`, **Service account roles**, **Assign role**, filter by **Client roles**, search `view-events`, tick the `master-realm` row and choose **Assign** |
| Every user shows `no sign-in in the stored events` | The sign-in events of the realm are switched off or expired. Run `python3 scripts/apply_realm_settings.py --check` |
| The roster is refused | It has no `username` column. Add one, or give a plain list of names |

## Rehearsal record

Performed on the cluster, with fictional users. Times are America/New_York local time; every row was performed by the named administrator `ivy.it.admin`.

| Date | Performed by | Subject | Start | End | Elapsed | Changes made to the runbook |
|---|---|---|---|---|---|---|
| 2026-12-15 | ivy.it.admin | Realm `hospital`, roster of 9 names | 17:09 | 17:37 | 28 min from the first run to the final run, almost all of it waiting between the second run and the console step, which took seconds (17:37:32); 21 findings at first, 16 at the end, of which 15 are demo accounts that never signed in and 1 is `ghost.person` | The roster reader counted a one-column header as a name; departed (disabled) users were reported as not on the roster; a second run on the same day overwrote the first. All three fixed, with one dated folder per run, and the realm check added |
