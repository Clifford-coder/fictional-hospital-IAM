# Role and Permission Matrix

Defines the access each hospital role has in each of the three systems. All users and records are fictional.

## How access is granted

Access is assigned to **roles**, roles are carried by **groups**, and people
receive access only by **group membership**. No role is assigned directly to a
user. Each application reads the user's roles from the token Keycloak issues and
maps them to its own page-level permissions.

| Group | Realm role |
|---|---|
| Nursing | `nurse` |
| Medicine | `physician` |
| Front Desk | `scheduler` |
| Analytics | `report-analyst` |
| Compliance | `compliance-auditor` |
| IT | `it-admin` |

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
HTTP 403. Access was verified by signing in as each user and comparing the
allowed and denied pages with this matrix.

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

## Operating the platform: Kubernetes roles

The matrices above govern what hospital staff may do in the clinical applications. A second,
smaller matrix governs the people and accounts that operate the platform the applications run
on. It is defined in `k8s/base/rbac.yaml`, bound to groups, and checked by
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

### Keycloak administrator accounts

| Account | Purpose | Controls |
|---|---|---|
| `ivy.it.admin`, `sam.it.admin` | Day-to-day administration of the identity system, one account per person | Temporary password, mandatory TOTP enrollment at first sign-in, password policy, brute-force protection; every action is recorded under the person's name |
| Break-glass account | Use only when the named accounts cannot be used | Sealed credentials kept outside the repository; tested by one console sign-in; its use is recorded like any other |
| `iam-automation` | The repository's scripts | Service-account client; manages the `hospital` realm and reads the master realm; its secret is not in the cluster |

The bootstrap administrator that Keycloak creates at first start was deleted once these were
working.
