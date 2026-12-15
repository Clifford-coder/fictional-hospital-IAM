# Role and Permission Matrix

Defines the access each hospital role has in each of the three systems, and the access of the
people and accounts that operate the identity system and the platform it runs on. All users
and records are fictional.

## How access is granted

Access is assigned to **roles**, roles are carried by **groups**, and people
receive access only by **group membership**. No role is assigned directly to a
user. Each application reads the user's roles from the token Keycloak issues and
maps them to its own page-level permissions. A person belongs to exactly one department
group; the quarterly access review reports any person in none, in more than one, or holding a
role directly.

### Role, group and pages

| Role | Group | Approver of membership | Pages allowed (of 13) |
|---|---|---|---|
| `nurse` | Nursing | Director of Nursing | 5: EHR demographics, chart notes and vitals; wiki read, edit nursing pages; dashboard view schedule |
| `physician` | Medicine | Chief Medical Officer | 7: EHR demographics, chart notes and vitals, sign orders; wiki read, edit clinical pages; dashboard view schedule, reports |
| `scheduler` | Front Desk | Patient Access Manager | 4: EHR demographics; wiki read; dashboard view schedule, edit schedule |
| `report-analyst` | Analytics | Director of Quality and Analytics | 2: wiki read; dashboard reports |
| `compliance-auditor` | Compliance | Compliance Officer | 3: EHR audit views; wiki read; dashboard reports |
| `it-admin` | IT | IT Director, and the Compliance Officer | 7: EHR platform administration; wiki read, wiki administration; dashboard view schedule, edit schedule, reports, administration |

## Access by role

| Role | EHR | Internal wiki | Scheduling / reporting dashboard |
|---|---|---|---|
| `nurse` | Read and write chart notes and vitals; cannot sign orders | Read; edit nursing pages | Read own unit's schedule |
| `physician` | Read and write chart; sign orders | Read; edit clinical pages | Read schedule; reports on own patients |
| `scheduler` | No chart access (demographics only) | Read | Write schedules |
| `report-analyst` | None (de-identified extracts only) | Read | Read all reports; no schedule writes |
| `compliance-auditor` | Read-only audit views | Read | Read reports and audit summaries |
| `it-admin` | None to clinical data; platform administration | Admin | Admin |

## Enforcement in the sample applications

Each application enforces access on the server from the `roles` claim in the
validated ID token. Roles map to pages as follows; any other role receives
HTTP 403.

| System | Page | Roles allowed |
|---|---|---|
| EHR | Patient demographics | `nurse`, `physician`, `scheduler` |
| EHR | Chart notes and vitals | `nurse`, `physician` |
| EHR | Sign orders | `physician` |
| EHR | Audit views (read-only) | `compliance-auditor` |
| EHR | Platform administration | `it-admin` |
| Wiki | Read pages | all six roles |
| Wiki | Edit nursing pages | `nurse` |
| Wiki | Edit clinical pages | `physician` |
| Wiki | Wiki administration | `it-admin` |
| Dashboard | View schedule | `nurse`, `physician`, `scheduler`, `it-admin` |
| Dashboard | Edit schedule | `scheduler`, `it-admin` |
| Dashboard | Reports | `physician`, `report-analyst`, `compliance-auditor`, `it-admin` |
| Dashboard | Dashboard administration | `it-admin` |

Enforcement is at page level. Narrower limits named in the matrix, such as
"own unit" and "own patients", are not modeled in the proof-of-concept
applications.

## Test results: every role against every page, over HTTPS

`python3 scripts/test_sso.py grid` creates one fictional user per role (`zz.grid.<role>`),
signs in as each through `https://apps.hospital.test/ehr/` over HTTPS (password, authenticator
enrolment, forced password change), opens the wiki and the dashboard without a second sign-in,
and requests each of the 13 pages. A page that the role may use must answer 200 and be listed
`Allowed` on the application's home page; every other page must answer 403 and be listed
`Denied`. The run on the cluster ended `20 passed, 0 failed`: for each role three checks (the
sign-in steps, single sign-on, all 13 pages), plus the sign-out of the `nurse` and the check
that the address Keycloak records for a sign-in equals the one nginx logged. The test users
are deleted at the end.

| Role | Allowed | Denied | Cells that matched the matrix |
|---|---|---|---|
| `nurse` | 5 | 8 | 13 of 13 |
| `physician` | 7 | 6 | 13 of 13 |
| `scheduler` | 4 | 9 | 13 of 13 |
| `report-analyst` | 2 | 11 | 13 of 13 |
| `compliance-auditor` | 3 | 10 | 13 of 13 |
| `it-admin` | 7 | 6 | 13 of 13 |
| **All** | **28** | **50** | **78 of 78** |

Every cell of the grid, with the reason for it:

### `nurse` (group Nursing): 5 allowed, 8 denied

| System | Page | Result | Why |
|---|---|---|---|
| EHR | Patient demographics | Allowed (200) | Identifies the patient being cared for. |
| EHR | Chart notes and vitals | Allowed (200) | Documents care: reads and writes notes and vitals. |
| EHR | Sign orders | Denied (403) | Documents care but may not sign orders. |
| EHR | Audit views (read-only) | Denied (403) | A clinician does not review their own activity. |
| EHR | Platform administration | Denied (403) | Administration is for IT. |
| Wiki | Read pages | Allowed (200) | Policies and procedures are for all staff. |
| Wiki | Edit nursing pages | Allowed (200) | Nursing staff own and maintain nursing procedures. |
| Wiki | Edit clinical pages | Denied (403) | Reads clinical pages; does not edit them. |
| Wiki | Wiki administration | Denied (403) | Administration is for IT. |
| Dashboard | View schedule | Allowed (200) | Needs to see shifts and assignments. |
| Dashboard | Edit schedule | Denied (403) | Reads the schedule but may not change it. |
| Dashboard | Reports | Denied (403) | Reports are not part of nursing duties in this system. |
| Dashboard | Dashboard administration | Denied (403) | Administration is for IT. |

### `physician` (group Medicine): 7 allowed, 6 denied

| System | Page | Result | Why |
|---|---|---|---|
| EHR | Patient demographics | Allowed (200) | Identifies the patient being treated. |
| EHR | Chart notes and vitals | Allowed (200) | Reads and writes the chart for treatment. |
| EHR | Sign orders | Allowed (200) | Signing orders is a physician responsibility. |
| EHR | Audit views (read-only) | Denied (403) | A clinician does not review their own activity. |
| EHR | Platform administration | Denied (403) | Administration is for IT. |
| Wiki | Read pages | Allowed (200) | Policies and procedures are for all staff. |
| Wiki | Edit nursing pages | Denied (403) | Reads nursing pages; does not edit them. |
| Wiki | Edit clinical pages | Allowed (200) | Physicians own and maintain clinical guidelines. |
| Wiki | Wiki administration | Denied (403) | Administration is for IT. |
| Dashboard | View schedule | Allowed (200) | Needs to see the schedule for rounds and clinics. |
| Dashboard | Edit schedule | Denied (403) | Reads the schedule but may not change it. |
| Dashboard | Reports | Allowed (200) | Reads reports on their own practice. |
| Dashboard | Dashboard administration | Denied (403) | Administration is for IT. |

### `scheduler` (group Front Desk): 4 allowed, 9 denied

| System | Page | Result | Why |
|---|---|---|---|
| EHR | Patient demographics | Allowed (200) | Needs name and contact details to book appointments; the page holds no clinical data. |
| EHR | Chart notes and vitals | Denied (403) | Booking appointments does not need the clinical record. |
| EHR | Sign orders | Denied (403) | Not a prescriber. |
| EHR | Audit views (read-only) | Denied (403) | Not part of the job. |
| EHR | Platform administration | Denied (403) | Administration is for IT. |
| Wiki | Read pages | Allowed (200) | Policies and procedures are for all staff. |
| Wiki | Edit nursing pages | Denied (403) | Reads only. |
| Wiki | Edit clinical pages | Denied (403) | Reads only. |
| Wiki | Wiki administration | Denied (403) | Administration is for IT. |
| Dashboard | View schedule | Allowed (200) | Maintains the schedule, so must see it. |
| Dashboard | Edit schedule | Allowed (200) | Writing the schedule is the role's job. |
| Dashboard | Reports | Denied (403) | Writes schedules; does not need reports. |
| Dashboard | Dashboard administration | Denied (403) | Administration is for IT. |

### `report-analyst` (group Analytics): 2 allowed, 11 denied

| System | Page | Result | Why |
|---|---|---|---|
| EHR | Patient demographics | Denied (403) | Works from de-identified extracts, so identifying details are withheld. |
| EHR | Chart notes and vitals | Denied (403) | Works from de-identified extracts, not the chart. |
| EHR | Sign orders | Denied (403) | Not a prescriber. |
| EHR | Audit views (read-only) | Denied (403) | Not part of the job; aggregate data only. |
| EHR | Platform administration | Denied (403) | Administration is for IT. |
| Wiki | Read pages | Allowed (200) | Policies and procedures are for all staff. |
| Wiki | Edit nursing pages | Denied (403) | Reads only. |
| Wiki | Edit clinical pages | Denied (403) | Reads only. |
| Wiki | Wiki administration | Denied (403) | Administration is for IT. |
| Dashboard | View schedule | Denied (403) | Works on reports, not the operational schedule. |
| Dashboard | Edit schedule | Denied (403) | Cannot alter schedules. |
| Dashboard | Reports | Allowed (200) | Reads all reports; this is the role's job. |
| Dashboard | Dashboard administration | Denied (403) | Administration is for IT. |

### `compliance-auditor` (group Compliance): 3 allowed, 10 denied

| System | Page | Result | Why |
|---|---|---|---|
| EHR | Patient demographics | Denied (403) | Reviews activity through the audit views, not through patient records. |
| EHR | Chart notes and vitals | Denied (403) | Has read-only audit views; reading charts is not part of the review. |
| EHR | Sign orders | Denied (403) | Reviews without the ability to change records. |
| EHR | Audit views (read-only) | Allowed (200) | Reviews who did what; the views are read-only. |
| EHR | Platform administration | Denied (403) | Reviews without changing the platform. |
| Wiki | Read pages | Allowed (200) | Policies and procedures are for all staff. |
| Wiki | Edit nursing pages | Denied (403) | Reads only; reviewing does not include changing content. |
| Wiki | Edit clinical pages | Denied (403) | Reads only; reviewing does not include changing content. |
| Wiki | Wiki administration | Denied (403) | Administration is for IT. |
| Dashboard | View schedule | Denied (403) | Reviews reports and audit summaries, not the operational schedule. |
| Dashboard | Edit schedule | Denied (403) | Read-only. |
| Dashboard | Reports | Allowed (200) | Reads reports and audit summaries. |
| Dashboard | Dashboard administration | Denied (403) | Administration is for IT. |

### `it-admin` (group IT): 7 allowed, 6 denied

| System | Page | Result | Why |
|---|---|---|---|
| EHR | Patient demographics | Denied (403) | Administers the platform without access to clinical data. |
| EHR | Chart notes and vitals | Denied (403) | Clinical and administrative access are kept separate. |
| EHR | Sign orders | Denied (403) | Clinical and administrative access are kept separate. |
| EHR | Audit views (read-only) | Denied (403) | Review is independent of the people who administer the platform. |
| EHR | Platform administration | Allowed (200) | Administers the platform. |
| Wiki | Read pages | Allowed (200) | Policies and procedures are for all staff. |
| Wiki | Edit nursing pages | Denied (403) | Administers the wiki; does not author clinical content. |
| Wiki | Edit clinical pages | Denied (403) | Administers the wiki; does not author clinical content. |
| Wiki | Wiki administration | Allowed (200) | Administers spaces and permissions. |
| Dashboard | View schedule | Allowed (200) | Supports the dashboard and must see what users see. |
| Dashboard | Edit schedule | Allowed (200) | Administers the dashboard and may correct the schedule. |
| Dashboard | Reports | Allowed (200) | Supports the dashboard and must see what users see. |
| Dashboard | Dashboard administration | Allowed (200) | Administers data sources and refresh jobs. |

## Rationale

| Role | Reasoning |
|---|---|
| `nurse` | Needs to document care but orders are a physician responsibility, so order signing is withheld. |
| `physician` | Needs full chart access and authority to sign orders. |
| `scheduler` | Manages appointments and needs only demographic details, not clinical records. |
| `report-analyst` | Works from aggregate or de-identified data, so has no direct chart access and cannot alter schedules. |
| `compliance-auditor` | Reviews activity without being able to change records, so access is read-only. |
| `it-admin` | Administers platforms without needing clinical data, keeping administrative and clinical access separate. |

## Principle

Each role receives only the access its job requires (least privilege), and
clinical access is kept separate from administrative access.

## Operating the platform

The matrices above govern what hospital staff may do in the clinical applications. A second
matrix governs the people and accounts that operate the identity system and the platform it
runs on. Two things are administered: **Keycloak** (users, groups, authentication settings and
the audit record) and **Kubernetes** (the workloads, the database and its backups). The
bootstrap administrator that Keycloak creates at its first start was deleted once the
accounts below were working; no shared administrator password remains.

### Who may do what

| Right | Named administrators (`ivy.it.admin`, `sam.it.admin`) | Break-glass account | `iam-automation` | Kubernetes `iam-viewers` | Kubernetes `iam-operators` | Cluster administration |
|---|---|---|---|---|---|---|
| Create, move and disable hospital users | Yes | Yes | Yes (API) | No | No | Not by itself |
| Reset a user's password or authenticator | Yes | Yes | Yes (API) | No | No | Not by itself |
| Change the hospital realm's settings (password policy, MFA, sessions) | Yes | Yes | Yes (API) | No | No | Not by itself |
| Read user and administrator events in Keycloak | Yes | Yes | Yes | No | No | Not by itself |
| Read Keycloak's and the database's logs (the audit record in the pod) | No | No | No | Yes | Yes | Yes |
| Administer the master realm (create or remove administrators) | Yes | Yes | Read only | No | No | Not by itself |
| Restart Keycloak, the applications, the proxy | No | No | No | No | Yes | Yes |
| Run the backup and the audit export on demand | No | No | No | No | Yes | Yes |
| Restore the database from a backup | No | No | No | No | No | Yes |
| Read Kubernetes Secrets (database password, keys) | No | No | No | No | No | Yes |
| Use the console through `iam-admin.hospital.test` | Yes, from an allowed address | Yes, from an allowed address | No (uses the API) | No | No | No |

The columns are accounts and groups, not people: a person may hold a named administrator
account in Keycloak and, independently, belong to a Kubernetes group. "Not by itself" means
the role does not grant the right; a cluster administrator could obtain it by other means (for
example by reading a Secret), which is why that role is kept for break-glass use.

How each account is controlled:

| Account | Purpose | Controls |
|---|---|---|
| `ivy.it.admin`, `sam.it.admin` | Day-to-day administration of the identity system, one account per person | Temporary password, mandatory TOTP enrolment at first sign-in, password policy, brute-force protection; every action is recorded under the person's name. At least two exist so that one person leaving never locks the others out |
| Break-glass account | Use only when the named accounts cannot be used | Sealed credentials kept outside the repository; every use needs a ticket, a witness and a rotation afterwards (`docs/runbooks/break-glass.md`); its use is recorded like any other and reported by the daily check |
| `iam-automation` | The repository's scripts | Service-account client; manages the `hospital` realm; reads the master realm's users, realm settings and events (`view-realm`, `view-users`, `view-events`); cannot create administrators; its secret is not in the cluster |
| Bootstrap administrator | Created by Keycloak at first start | Deleted; `scripts/admin_setup.py status` reports that no temporary administrator exists |

Who is placed in the Kubernetes groups, and who may use cluster administration, is a decision of
the IT Director. Cluster administration is not granted to anyone by the manifests and is kept
for break-glass use.

## Kubernetes roles

The roles that operate the platform's workloads are defined in `k8s/base/rbac.yaml`, bound to groups, and checked by
`scripts/test_rbac.sh`, which asks the cluster `kubectl auth can-i --as ... --as-group ...` for
each right below (49 questions; every answer matched). Cluster administration (`cluster-admin`)
is not granted to anyone by these files and is kept for break-glass use.

| Group | Role | Purpose |
|---|---|---|
| `iam-viewers` | `iam-viewer` | Read the state and logs of the identity system, for example to investigate a fault or review the configuration |
| `iam-operators` | `iam-operator` | Everything a viewer can do, and restart the workloads and run the scheduled Jobs on demand |

### Rights of the two roles, in the `hospital-iam` namespace

| Right | `iam-viewer` | `iam-operator` |
|---|---|---|
| Read pods, pod logs, events, services, endpoints, ConfigMaps, claims, ServiceAccounts | Yes | Yes |
| Read Deployments, StatefulSets, ReplicaSets, Jobs, CronJobs | Yes | Yes |
| Read NetworkPolicies and cert-manager certificates and issuers | Yes | Yes |
| Read, list or watch Secrets | No | No |
| Open a shell in a pod (`pods/exec`) or a port-forward | No | No |
| Restart Deployments and the StatefulSet (patch) | No | Yes |
| Create or delete Jobs (run a CronJob on demand) | No | Yes |
| Create or delete pods directly | No | No |
| Delete Deployments | No | No |
| Change ConfigMaps | No | No |
| Create role bindings | No | No |
| Anything outside `hospital-iam` (for example `kube-system`) | No | No |

### Accounts that are not people

| Account | May | May not |
|---|---|---|
| Audit exporter (`audit-exporter`) | Get and list pods; get pod logs | Read Secrets or ConfigMaps, open a shell in a pod, create Jobs, delete pods |
| Backup Job (`postgres-backup`) | Nothing in the Kubernetes API (no token is mounted) | Read pods or Secrets |
| A person in neither group | Nothing | Read pods or Secrets |

### Results of `scripts/test_rbac.sh`

| Who | Action | Resource | Answer |
|---|---|---|---|
| Viewer | get, list | pods | yes |
| Viewer | get | pods/log | yes |
| Viewer | list | events | yes |
| Viewer | get | deployments, statefulsets, configmaps, cronjobs, networkpolicies | yes |
| Viewer | get, list, watch | secrets | no |
| Viewer | create | pods/exec, pods/portforward, jobs | no |
| Viewer | delete | pods | no |
| Viewer | patch | deployments | no |
| Viewer | get | pods in `kube-system` | no |
| Operator | get | pods, pods/log, cronjobs | yes |
| Operator | list | events | yes |
| Operator | patch | deployments, statefulsets | yes |
| Operator | create, delete | jobs | yes |
| Operator | get, list, create | secrets | no |
| Operator | create | pods/exec, pods/portforward, pods | no |
| Operator | delete | pods, deployments | no |
| Operator | update | configmaps | no |
| Operator | create | rolebindings | no |
| Operator | patch | deployments in `kube-system` | no |
| Person in no group | get | pods, secrets | no |
| Audit exporter | get, list | pods | yes |
| Audit exporter | get | pods/log | yes |
| Audit exporter | get | secrets, configmaps | no |
| Audit exporter | create | pods/exec, jobs | no |
| Audit exporter | delete | pods | no |
| Backup Job | get | pods, secrets | no |

### What this matrix does and does not show

- "No Secrets" means the Kubernetes API will not return a Secret to these groups. An operator
  who may create a Job or patch a Deployment can still make a pod that mounts a Secret, so
  operators are trusted with what they run, and the roles do not replace review of what an
  operator changes.
- The roles were proven by impersonation. A kind cluster has no Keycloak-to-Kubernetes
  authentication, so who is placed in `iam-viewers` and `iam-operators` was not tested. A real
  deployment would have the cluster's authenticator (client certificates or an OpenID Connect
  issuer) put those group names on a person.
- Kubernetes API-server audit logging is not enabled, so the cluster does not record who used these
  rights.
