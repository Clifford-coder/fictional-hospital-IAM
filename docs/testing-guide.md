# Testing Guide

A step-by-step walkthrough for trying out the project without reading the build
process. Everything here uses fictional users and data. It describes the system as
run on branch `part2` (README, "Running the Phase 1 images"). The single-container
Part 1 system is on the `part1-complete` tag. The Kubernetes cluster foundation
(Part 2, Phase 2), the PostgreSQL and Keycloak deployment (Part 2, Phase 3) and the
sample application, proxy and network policies (Part 2, Phase 4), the backups, the restore
drill and the Keycloak upgrade (Part 2, Phase 5), and the audit logging and hardening (Part 2,
Phase 6), the runbooks, access review and routine checks (Part 2, Phase 7), and the system rebuilt from
a clean checkout (Part 2, Phase 8) are checked separately, in the sections that follow the manual tests; they do not need the containers
described here. The manual tests below were written for the containers at `localhost`; "Running the
manual tests on the cluster (HTTPS names)" says how to run them against the cluster.

## Before you begin

Complete the three steps in the README section "Running the Phase 1 images", so
that all of these are running (`docker ps` lists the containers `pg`, `keycloak`
and `app`):

- Keycloak at http://localhost:8080, with the demo users loaded
- The sample applications at http://localhost:5050

Always use `localhost` in the browser, not `127.0.0.1`. Use a private (incognito)
window for the sign-in tests so earlier sessions do not interfere.

An authenticator app is needed for multi-factor authentication. Any app that
supports time-based codes works (for example Google Authenticator, Microsoft
Authenticator, or Apple Passwords). One app can hold a separate entry for each
user.

## Accounts

**Administrator.** Sign in at http://localhost:8080 with the
`KC_BOOTSTRAP_ADMIN_USERNAME` and `KC_BOOTSTRAP_ADMIN_PASSWORD` values from your
`.env` file. This account belongs to Keycloak's `master` realm. A banner saying
it is a temporary admin user is expected. (This is the account of the container flow. In the
cluster, Part 2, Phase 6 replaces it with named administrators; see the last section.)

After signing in, switch to the hospital realm: open **Manage realms** at the top
of the left sidebar and choose **hospital**. The sidebar then shows
"Hospital IAM (Fictional)" as the current realm.

**Hospital users.** Every user is created with the same temporary password, the
value of `DEMO_USER_PASSWORD` in your `.env` file. It is not stored anywhere else.
Each user must replace it at first sign-in (see "First sign-in" below).

| Username | Role | Notes |
|---|---|---|
| `nina.nurse` | nurse | |
| `paul.physician` | physician | |
| `sam.scheduler` | scheduler | |
| `rita.reports` | report-analyst | |
| `carl.compliance` | compliance-auditor | |
| `ivy.it` | it-admin | |
| `new.hire` | nurse | Keep unused until test 5 |
| `no.group` | none | Can sign in but has no role |
| `former.employee` | nurse (disabled) | Account is disabled |

Hospital users sign in through the applications, or at
http://localhost:8080/realms/hospital/account. They cannot sign in to the admin
console, which only accepts the administrator.

## First sign-in

All demo users are created with a temporary password, so each user's first
sign-in has two extra steps:

1. Enroll an authenticator: scan the QR code and enter the 6-digit code.
2. Choose a new password of at least 14 characters that is not the username or the
   email address.

Do this once for each user used in the tests below: `nina.nurse`, `paul.physician`,
`sam.scheduler`, `rita.reports`, `carl.compliance`, `ivy.it`, and `no.group`. Leave
`new.hire` for test 5. Afterwards, every sign-in takes the new password and the
current authenticator code. Any fictional password will do; the tests that follow
call it "the user's password".

## What to look at in the admin console

With the **hospital** realm selected:

| Where | What to see |
|---|---|
| Realm roles | Six job roles |
| Groups | Six department groups; open one and its **Role mapping** tab shows its role |
| Users | Nine users; open one and its **Groups** and **Role mapping** tabs show how access is granted |
| Clients | `ehr-demo`, `wiki-demo`, and `dashboard-demo` |
| Authentication > Flows | `browser-mandatory-otp`, used as the browser flow |
| Authentication > Policies | Password policy (minimum 14 characters) and OTP policy |
| Realm settings > Security defenses | Brute-force detection |
| Realm settings > Sessions, Tokens | 15-minute idle timeout, 12-hour maximum, 5-minute access tokens |
| Realm settings > Events | User and admin event saving, with the `jboss-logging` listener |

## Tests

Each test lists what to do and what you should see.

### 1. Single sign-on with mandatory multi-factor authentication

1. Open http://localhost:5050 and choose **EHR**.
2. Sign in as `nina.nurse`. At her first sign-in, use the temporary password and
   complete the two first-sign-in steps; afterwards use her password and the
   current authenticator code.

**Expect:** you arrive at the EHR page. Then, in the same window, open the
**Internal wiki** and the **Scheduling and reporting dashboard** from the top bar:
neither asks for a password or code. That is single sign-on.

### 2. Role-based access

Each application's home page lists its pages as Allowed or Denied for the
signed-in user. Sign in as each user below and check the three home pages.

| User | EHR | Wiki | Dashboard |
|---|---|---|---|
| `nina.nurse` | Patient demographics, Chart notes and vitals | Read pages, Edit nursing pages | View schedule |
| `paul.physician` | Patient demographics, Chart notes and vitals, Sign orders | Read pages, Edit clinical pages | View schedule, Reports |
| `sam.scheduler` | Patient demographics | Read pages | View schedule, Edit schedule |
| `rita.reports` | none | Read pages | Reports |
| `carl.compliance` | Audit views | Read pages | Reports |
| `ivy.it` | Platform administration | Read pages, Wiki administration | View schedule, Edit schedule, Reports, Dashboard administration |

**Expect:** exactly the pages listed are Allowed; everything else is Denied.
The full matrix is in `role-matrix.md`.

To test enforcement directly, signed in as `nina.nurse` open
http://localhost:5050/ehr/p/orders. **Expect:** an "Access denied" page (HTTP 403).

### 3. A user with no role

Sign in as `no.group` (after its first sign-in). **Expect:** sign-in succeeds, but
every page in every application is Denied.

### 4. A disabled account

Try to sign in as `former.employee`. **Expect:** sign-in is refused because the
account is disabled.

### 5. First sign-in and password policy

1. Sign in as `new.hire` with the temporary password.
2. Enroll an authenticator. You are then asked to choose a new password. Try a
   short one (for example `short123`). **Expect:** it is rejected by the password
   policy.
3. Choose a new password of at least 14 characters. **Expect:** you arrive at the
   application.

### 6. Lockout after repeated failures

Enter a wrong password five times for one user (for example `sam.scheduler`).
**Expect:** the user's correct password is then also refused for about a minute.

### 7. MFA cannot be bypassed

1. In the admin console (hospital realm), open **Users > nina.nurse >
   Credentials** and delete her one-time-password credential.
2. Sign in as `nina.nurse` again.

**Expect:** you are sent back to the authenticator setup page; a password alone
does not get you in.

### 8. Revoking access

1. Sign in as `paul.physician` and open the dashboard. Note the line "Session
   ends in about N seconds".
2. In the admin console, open **Users > paul.physician** and turn **Enabled** off.
3. Keep refreshing the dashboard.

**Expect:** the dashboard keeps working until that countdown reaches zero (at
most about five minutes), then redirects to Keycloak, which refuses the sign-in.
Turn the account back on afterwards.

### 9. Sign-out

Sign out of one application. **Expect:** Keycloak's session ends, so opening
another application leads to the sign-in page, either immediately or once that
application's own session expires (within about five minutes).

### 10. Audit log

In a terminal:

```bash
docker logs keycloak 2>&1 | grep "org.keycloak.events"
```

**Expect:** entries for the actions above, including successful sign-ins
(`LOGIN`), failures (`LOGIN_ERROR`), sign-outs (`LOGOUT`), and your administrator
changes. The same events are also visible under **Events** in the admin console.

## Starting over

Remove the containers and the network, then repeat the README steps:

```bash
docker rm -f app keycloak pg
docker network rm iam-net
```

The database is discarded with the `pg` container, so everything returns to the
state in the repository: the realm is imported again, the demo users are created
again with the temporary password, and no authenticator is enrolled. Restarting
only Keycloak (`docker restart keycloak`) keeps the database, so users, enrollments
and password changes survive; the realm is not imported a second time.

To recreate only the demo users, run `python3 keycloak/demo/load_demo_users.py
--remove` and then `python3 keycloak/demo/load_demo_users.py` (with `.env` loaded).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| The admin console shows only the `master` realm | Switch realm with **Manage realms** and choose **hospital** |
| A hospital user cannot sign in to the admin console | Expected; only the administrator from `.env` can |
| The `app` container exits at startup with "... is not set" | A value in `.env` is empty, or `.env` was not loaded in that terminal. Load it with `set -a; . ./.env; set +a`, fix the value, and recreate the container |
| Sign-in fails with `invalid_client` | The secrets in `.env` changed after the realm was first imported. The realm is imported once per database, so remove the containers (see "Starting over") and start again |
| A demo user's temporary password is refused | `DEMO_USER_PASSWORD` in `.env` changed after the users were loaded. Remove and reload the users (see "Starting over") |
| `load_demo_users.py` reports that Keycloak refused the admin sign-in | The admin values in `.env` must match those the Keycloak container was started with. `bash scripts/verify_realm.sh` prints Keycloak's reason |
| Redirect or cookie errors | Use `http://localhost:5050`, not `127.0.0.1` |
| Authenticator codes are rejected | Make sure the phone's clock is set automatically |
| An authenticator entry stops working after removing the containers | Expected; the database, and with it every enrollment, is discarded |

## Running the manual tests on the cluster (HTTPS names)

The ten tests above were written for the containers of the README section "Running the Phase 1
images", at `localhost`. On the cluster the same tests run unchanged against the HTTPS names that
the nginx proxy serves, with the local authority trusted (`cluster-ca.pem`, README "Building the
cluster foundation", step 4). Use a private window for each user, as before.

| In the tests above | On the cluster |
|---|---|
| Sample applications at `http://localhost:5050` | `https://apps.hospital.test/` |
| Hospital user sign-in at `http://localhost:8080/realms/hospital/account` | `https://iam.hospital.test/realms/hospital/account` |
| Admin console at `http://localhost:8080`, signed in as the bootstrap administrator | `https://iam-admin.hospital.test/`, signed in as a named administrator (`ivy.it.admin` or `sam.it.admin`, each with an authenticator). The bootstrap administrator no longer exists. The console answers only from the allow-listed address; the realm to choose is **Hospital IAM (Fictional)** (`#/hospital/` in the address) |
| Admin console accounts (the `.env` administrator) | The named administrators' first passwords are in `~/.hospital-iam-admin/initial-passwords.txt` on the workstation, and each person changes theirs at the first sign-in |
| `docker logs keycloak 2>&1 \| grep "org.keycloak.events"` (test 10) | `k -n hospital-iam logs deploy/keycloak` for the JSON log, or `python3 scripts/audit_query.py signins nina.nurse` and `python3 scripts/audit_query.py admin-actions 1` |
| `http://localhost:9000/health/ready` | Not published. `k -n hospital-iam get pods` shows readiness, and `python3 scripts/routine_checks.py daily` reports it |
| Always use `localhost`, not `127.0.0.1` | Always use the three names; the proxy refuses any other name during the TLS handshake, and a browser shows no certificate warning when `cluster-ca.pem` is trusted |

What differs in the expected results:

- Test 8 (revoking access) is the measured window: the dashboard redirects within about five minutes
  (the measured figures are 297 seconds served and 302 seconds refused), and an application restart
  removes access at once (`docs/runbooks/offboarding.md`).
- Test 10 is answered by the JSON log and `scripts/audit_query.py`, and the events in the administration
  console are the same as before.
- The users of "Accounts" exist in the cluster after `keycloak/demo/load_demo_users.py`, with the password
  `DEMO_USER_PASSWORD` from `.env`, and the first sign-in is the same two steps.
- The automated equivalents of tests 1 to 9, run over HTTPS, are `python3 scripts/test_sso.py grid`,
  `python3 scripts/test_sso.py admin` and `python3 scripts/test_sso.py revocation`.

## Checking the cluster foundation (Part 2, Phase 2)

These checks cover the Kubernetes cluster built in the README section "Building the
cluster foundation". They use no demo users and need none of the containers above.
Docker must be running, and every terminal needs the shortcut loaded first:

```bash
. scripts/k8s_env.sh
```

### Everything at once

```bash
bash scripts/verify_phase2.sh
```

**Expect:** `[ OK ]` lines in the sections Cluster, Network plugin, Namespace and Pod
Security, Certificates, Secrets and Nothing leaked into Git, then the versions in use
and a last line of `0 failure(s)`. A `[WARN]` line is not a failure; it names a
point to look at, for example macOS not reporting the certificate as trusted (see test
F). The script takes about a minute, because it runs the network test below.

### One part at a time

**A. The node and the published ports.**

```bash
k get nodes
docker ps --filter name=hospital-iam-control-plane --format '{{.Ports}}'
```

**Expect:** one node, `hospital-iam-control-plane`, `Ready`, version v1.36.4. The ports
include `127.0.0.1:443->30443/tcp` and `127.0.0.1:80->30080/tcp`. A node that is
`NotReady` means the network plugin is missing or still starting.

**B. The network plugin.**

```bash
k get tigerastatus
k -n calico-system get pods
k get ippools
```

**Expect:** every `tigerastatus` row has AVAILABLE `True` and DEGRADED `False`, every pod
in `calico-system` is `Running`, and the pool `default-ipv4-ippool` is `192.168.0.0/16`.

**C. NetworkPolicy is really enforced.**

```bash
bash scripts/test_netpol.sh
```

**Expect:** three `[ OK ]` lines (the client reaches the server before any policy; after
`deny-all-ingress` the connection is blocked; after `allow-client` access returns) and
`3 passed, 0 failed.` The test namespace is removed afterwards (`k get ns netpol-test`
reports it as not found or terminating). A `[FAIL]` on the second line means the cluster
accepts policies without enforcing them.

**D. Pod Security.**

```bash
k get ns hospital-iam --show-labels
k -n hospital-iam run pss-privileged --image="$NGINX_IMAGE" --dry-run=server \
  --overrides='{"spec":{"containers":[{"name":"pss-privileged","image":"'"$NGINX_IMAGE"'","securityContext":{"privileged":true}}]}}'
k -n hospital-iam run pss-plain --image="$NGINX_IMAGE" --dry-run=server
```

**Expect:** the labels show `enforce=baseline`, `warn=restricted` and `audit=restricted`,
each with a `-version=v1.36` label. The privileged pod is refused with `violates
PodSecurity "baseline:v1.36": privileged`. The plain pod is accepted as a dry run
(`pod/pss-plain created (server dry run)`) after a warning that it would violate
`restricted:v1.36`, naming `allowPrivilegeEscalation`, `capabilities.drop`, `runAsNonRoot`
and `seccompProfile`. Nothing is created in either case.

**E. The certificates.**

```bash
k -n hospital-iam get issuer,certificate
k -n hospital-iam get secret hospital-tls -o jsonpath='{.data.tls\.crt}' | base64 -d > /tmp/leaf-chain.pem
openssl x509 -in /tmp/leaf-chain.pem -noout -issuer -dates
openssl x509 -in /tmp/leaf-chain.pem -noout -text | grep -A1 'Subject Alternative Name'
```

**Expect:** both issuers and both certificates `True`. The issuer is `Hospital IAM Local
CA (fictional)`, the validity is 90 days, and the Subject Alternative Names are
`iam.hospital.test`, `apps.hospital.test` and `iam-admin.hospital.test`. The subject is
empty; that is intended (README and build process, Part 2, Phase 2).

**F. The workstation trusts the CA (macOS).**

```bash
openssl x509 -in /tmp/leaf-chain.pem > /tmp/leaf.pem
security verify-cert -c /tmp/leaf.pem -p ssl -s iam.hospital.test
rm /tmp/leaf.pem /tmp/leaf-chain.pem
```

**Expect:** the output contains `certificate verification successful`. The lines about
extended validation and Certificate Transparency that follow apply only to public
certificate authorities and can be ignored.

**G. The Secrets hold the expected keys.** This prints key names and value lengths,
never values:

```bash
for s in keycloak-db postgres-superuser client-secrets app-session demo-users; do
  printf '%-20s' "$s"
  k -n hospital-iam get secret "$s" -o json | python3 -c 'import sys,json,base64; d=json.load(sys.stdin)["data"]; print(", ".join("%s(%d chars)"%(k,len(base64.b64decode(v))) for k,v in sorted(d.items())))'
done
```

**Expect:** five lines, each listing the keys in the Secret table of `docs/build-process.md`
(Part 2, Phase 2, decision 7), with a length above zero. A sixth Secret, `keycloak-admin`, held the
bootstrap administrator's credentials until Part 2, Phase 6 deleted it; on a cluster that still has
it, add it to the list.

### Troubleshooting the cluster

| Symptom | Cause and fix |
|---|---|
| `zsh: command not found: k` | `k` is a shell function that exists only in the terminal that loaded it. Run `. scripts/k8s_env.sh` from the repository root |
| `failed to get docker info`, or `connection refused` on `127.0.0.1:<port>` | Docker is not running, and the cluster is a Docker container. Start Docker Desktop, wait until `docker info` works, and try again; the existing cluster resumes |
| `kind create cluster` fails because a port is in use | Something else listens on host port 443 or 80. Choose other ports, set the same two values as `hostPort` in `k8s/cluster/kind-config.yaml` and as `HOST_HTTPS_PORT` and `HOST_HTTP_PORT` in `versions.env`, and carry the port into every later URL |
| `tigerastatus` shows `Degraded` with "failed calling webhook ... connection refused" right after the install | The operator created resources before the webhook pods were listening. Wait a minute and read the table again; it settles without action |
| A node stays `NotReady` | No network plugin is installed yet, or Calico's pods are still starting: `k -n calico-system get pods` |
| `scripts/create_secrets.sh` prints `.env: NAME contains a character other than ...` or `NAME is empty` | Nothing was created. Correct that value in `.env` (letters, digits, `.`, `_`, `-` only) and run the script again |
| `Namespace hospital-iam does not exist` from `create_secrets.sh` | Apply the namespace first: `k apply -f k8s/base/namespace.yaml` |
| `unknown option -ext` from `openssl` | macOS ships LibreSSL. Use `openssl x509 -noout -text` and `grep`, as in test E |
| `security verify-cert` reports the certificate as untrusted | The trust step was not completed or the prompt was dismissed. Repeat the `security add-trusted-cert` command from the README. After the cluster is recreated, the new CA must be trusted again |
| `preflight.sh` reports something listening on port 443 or 80 | Another program holds the port. The cluster's own node container is accepted and reported as such |

## Checking PostgreSQL and Keycloak on the cluster (Part 2, Phase 3)

These checks cover the workloads deployed in the README section "Deploying PostgreSQL
and Keycloak". They need the cluster foundation (previous section) and use the
fictional demo users that `load_demo_users.py` created in the cluster's Keycloak. The
Phase 1 containers are not needed. Every terminal needs the shortcut loaded first:

```bash
. scripts/k8s_env.sh
```

Tests F and G reach Keycloak through a port-forward, which stays open in a second
terminal. It is bound to one pod, so it must be started again whenever the pod is
replaced:

```bash
k -n hospital-iam port-forward deploy/keycloak 18080:8080 19000:9000
```

### Everything at once

```bash
bash scripts/verify_phase3.sh
```

**Expect:** `[ OK ]` lines in the sections Manifests and pinned images, PostgreSQL,
Keycloak workload and Keycloak through a temporary port-forward, and a last line of
`0 failure(s)`. The script starts its own port-forward on other local ports, so it can run
while the one above is open. A `[WARN]` line is not a failure; it names a point to look at,
such as a container restart or an image that could not be confirmed on the node.

### Restart tests

**A. PostgreSQL keeps its data when its pod is deleted.**

```bash
bash scripts/test_restart_persistence.sh postgres
```

**Expect:** four `[ OK ]` lines (a row is written to a scratch database; a replacement pod
becomes Ready on its own; the row is still there; the scratch database is removed) and
`4 passed, 0 failed.`

**B. Keycloak keeps its data when its pod is deleted.**

```bash
bash scripts/test_restart_persistence.sh keycloak
```

**Expect:** five `[ OK ]` lines (port-forward works; a scratch user is created in the
hospital realm; a replacement pod becomes Ready on its own; the user is still there; the
user is removed) and `5 passed, 0 failed.` This takes one to three minutes. Run it with
`all` instead to do both tests in order.

### One part at a time

**C. The workloads and the volume.**

```bash
k -n hospital-iam get pods,pvc,svc
```

**Expect:** `postgres-0` and the `keycloak` pod are `1/1 Running`; the claim
`data-postgres-0` is `Bound` at 5Gi; Service `postgres` exposes 5432 and Service
`keycloak` exposes 8080 only.

**D. Keycloak's database account.**

```bash
k -n hospital-iam exec postgres-0 -- psql -U postgres -c '\du keycloak' -c '\l keycloak'
```

**Expect:** the role `keycloak` has no attributes (no Superuser, Create role or Create DB),
and the database `keycloak` is owned by `keycloak`.

**E. Pod Security.**

```bash
k apply --dry-run=server -f k8s/base/postgres.yaml -f k8s/base/keycloak.yaml
```

**Expect:** each resource reported as `configured` or `unchanged` (server dry run) and no
line containing `would violate PodSecurity`.

**F. Health endpoints** (port-forward open):

```bash
for h in started ready live; do curl -s http://localhost:19000/health/$h | grep status; done
```

**Expect:** `"status": "UP"` three times. Port 9000 is not in the Service; confirm with
`k -n hospital-iam get svc keycloak`, which lists 8080 only.

**G. The discovery document** (port-forward open):

```bash
curl -s http://localhost:18080/realms/hospital/.well-known/openid-configuration | python3 -m json.tool | grep -E '"(issuer|authorization_endpoint|token_endpoint|jwks_uri)"'
curl -s -H 'Host: keycloak:8080' http://localhost:18080/realms/hospital/.well-known/openid-configuration | python3 -m json.tool | grep -E '"(issuer|authorization_endpoint|token_endpoint|jwks_uri)"'
```

**Expect:** in both outputs the `issuer` and `authorization_endpoint` are on
`https://iam.hospital.test`. The `token_endpoint` and `jwks_uri` use the address of the
request: `localhost:18080` in the first output, `keycloak:8080` in the second, which is
how an application inside the cluster will see them.

**H. The realm import happens once.** After any restart of the Keycloak pod:

```bash
k -n hospital-iam logs deploy/keycloak --tail=-1 | grep "Realm 'hospital'"
```

**Expect:** `Realm 'hospital' already exists. Import skipped`. A pod that started against an
empty database shows `Realm 'hospital' imported` instead.

### Troubleshooting PostgreSQL and Keycloak

| Symptom | Cause and fix |
|---|---|
| The Keycloak pod is `ErrImagePull` or `ImagePullBackOff` | The image is not on the node. Load it again with `kind load docker-image "$KEYCLOAK_LOCAL_IMAGE" --name "$KIND_CLUSTER_NAME"`, or with the archive method in the README |
| `curl` to `localhost:18080` or `19000` returns nothing (HTTP status 000) | The port-forward is not running or is bound to a replaced pod. Stop it and start it again |
| The Keycloak pod restarts with `Failed to obtain JDBC connection` or an authentication error | PostgreSQL is not Ready, or `KEYCLOAK_DB_PASSWORD` in `.env` was changed after PostgreSQL first started. The role is created once, so the password in the database does not follow `.env`. (A restart because PostgreSQL was still starting no longer happens: the init container makes Keycloak wait.) |
| The Keycloak pod stays at `Init:0/1` | Read the init container's log: `k -n hospital-iam logs deploy/keycloak -c wait-for-postgres`. `waiting for postgres` repeating means PostgreSQL does not accept connections yet (`k -n hospital-iam get pods`; it is Ready when `postgres-0` shows `1/1`). No log at all, and the event `MountVolume.SetUp failed for volume "password-blocklist" : configmap "keycloak-password-blocklist" not found` (`k -n hospital-iam describe pod -l app.kubernetes.io/name=keycloak`), means the Keycloak file was applied on its own: apply the whole base with `k apply -k k8s/base` |
| `verify_phase3.sh` reports `OOMKilled` | Keycloak's memory limit in `k8s/base/keycloak.yaml` is too low for its heap |
| The administrator sign-in is refused (HTTP 401) | Before Part 2, Phase 6: the values in `.env` differ from those in Secret `keycloak-admin`, or the bootstrap administrator was created earlier with other values. After Phase 6 the scripts sign in with the `iam-automation` client; see the troubleshooting table of the last section |
| The admin console in a browser redirects to `iam-admin.hospital.test` | Expected: that is the admin console's own hostname, served by the proxy once Phase 4 is deployed (next section). Before that, use the admin REST API through the port-forward |
| Edited `hospital-realm.json` but the running realm did not change | Expected: the realm is imported only when it does not exist (test H) |
| `load_demo_users.py` cannot reach Keycloak | Set `KEYCLOAK_URL=http://localhost:18080` and keep the port-forward open |

## Checking the application, proxy and network policies on the cluster (Part 2, Phase 4)

These checks cover the workloads deployed in the README section "Deploying the application,
proxy and network policies". They need the previous section's deployment with the demo users
loaded, the three hostnames in `/etc/hosts`, and `cluster-ca.pem` in the repository root,
trusted by the browser. Every terminal needs the shortcut loaded first:

```bash
. scripts/k8s_env.sh
```

### Everything at once

```bash
bash scripts/verify_phase4.sh
```

**Expect:** `[ OK ]` lines in the sections Manifests and pinned images, Workloads, Services
and exposure, Network policies, TLS and proxy behaviour, Proxy log and Network isolation, and
a last line of `0 failure(s)`. A `[WARN]` line is not a failure; it names a point to look at,
such as an image that could not be confirmed on the node or an error line in the proxy log.
The script creates and removes one throwaway pod (it is the isolation test below).

### The automated tests

**A. Network isolation.**

```bash
bash scripts/test_isolation.sh
```

**Expect:** sixteen `[ OK ]` lines and `16 passed, 0 failed.` It tries connections from the
nginx pod, the application pod and a throwaway pod: the allowed paths open, everything else
times out (about a minute in all), the admin name answers the throwaway pod with 403, the
public name answers it with 200, `/admin/` with 404, and an unknown host name on port 8080
gets no answer.

**B. Sign-in and the role matrix, over HTTPS.**

```bash
python3 scripts/test_sso.py grid
```

**Expect:** for each of the six roles three `[ OK ]` lines (first sign-in with the steps
password, authenticator enrollment, password change; the wiki and the dashboard open with no
second sign-in; all 13 pages match `docs/role-matrix.md`), one more for the sign-out of the
`nurse`, one for the audit address, and `20 passed, 0 failed.` Two `[INFO]` lines report that
the wiki session stays open after signing out of the EHR and that the test users were removed.
The test users are named `zz.grid.<role>`; they are created and deleted in the hospital
realm, and Keycloak's admin events record both.

**C. The administration console through the admin name.**

```bash
python3 scripts/test_sso.py admin
```

**Expect:** six `[ OK ]` lines (the master realm's form posts to the admin name; an
administrator reaches the console; the admin REST API answers through the proxy; the public
name answers 404 for the console, the API and the master realm's sign-in endpoint) and
`6 passed, 0 failed.`

**D. How long a revoked account keeps its access.**

```bash
python3 scripts/test_sso.py revocation
```

**Expect:** about six minutes of output ending `4 passed, 0 failed.` Case A reports how long
the EHR kept serving a user whose account was disabled and whose Keycloak sessions were ended:
close to the realm's 300-second access token lifespan (the script requests the page every 5
seconds). Case B repeats it and restarts the application: access ends within seconds.

### One part at a time

**E. HTTPS and the redirect.**

```bash
curl -sI http://iam.hospital.test/realms/hospital | head -3
curl -s --cacert cluster-ca.pem https://iam.hospital.test/realms/hospital/.well-known/openid-configuration | python3 -m json.tool | head -4
echo | openssl s_client -connect iam.hospital.test:443 -servername iam.hospital.test 2>/dev/null | grep -Eo 'TLSv1\.[23]' | head -1
```

**Expect:** `301` with `Location: https://iam.hospital.test/realms/hospital`; the discovery
document's `issuer` as `https://iam.hospital.test/realms/hospital`, with no certificate error;
`TLSv1.3` (or `TLSv1.2`).

**F. The administration side is hidden on the public name.**

```bash
for p in /admin/ /admin/master/console/ /realms/master; do curl -s -o /dev/null -w "$p %{http_code}\n" --cacert cluster-ca.pem https://iam.hospital.test$p; done
curl -s -o /dev/null -w '%{http_code}\n' --cacert cluster-ca.pem https://iam-admin.hospital.test/
```

**Expect:** `404` three times, then `302` from the admin name. In a browser,
`https://iam-admin.hospital.test/` shows the administration console's sign-in (use a named
administrator, see the last section) and `https://iam.hospital.test/admin/` shows a 404 page.

**G. Single sign-on in a browser.** Open `https://apps.hospital.test/` in a private window and
choose the EHR. Sign in as `nina.nurse` with the temporary password from `DEMO_USER_PASSWORD`;
Keycloak asks for an authenticator first and then for a new password of at least 14
characters. Then open the wiki and the dashboard from the top bar.

**Expect:** no certificate warning; the EHR home page lists roles `nurse`; the wiki and the
dashboard open without asking again. In the EHR "Sign orders" is Denied, and opening
`https://apps.hospital.test/ehr/p/orders` returns a 403 page.

**H. Roles per user.** In separate private windows sign in as `paul.physician` and `ivy.it`
(both are asked for an authenticator and a new password on first use).

**Expect:** `paul.physician` can open "Sign orders" in the EHR; `ivy.it` sees "Platform
administration" as Allowed in all three applications and "Chart notes and vitals" as Denied.
The full table is in `docs/role-matrix.md`.

**I. Network isolation by hand.**

```bash
k -n hospital-iam exec deploy/nginx -- curl -s -o /dev/null -m 5 -w '%{http_code}\n' http://keycloak:8080/realms/hospital
k -n hospital-iam exec deploy/nginx -- curl -s -o /dev/null -m 5 -w '%{http_code}\n' http://keycloak:9000/health/ready
k -n hospital-iam exec deploy/sample-app -- python -c "import socket; socket.create_connection(('postgres', 5432), timeout=4)"
```

**Expect:** `200` for the first (nginx may reach Keycloak's port 8080); `000` after a wait of
five seconds for the second (the management port is closed to every pod); a `TimeoutError`
traceback after four seconds for the third (the application may not reach the database).

**J. The proxy log holds no query strings.**

```bash
k -n hospital-iam logs deploy/nginx --tail=15
```

**Expect:** lines of the form `time client-address "host" "GET /path" status bytes seconds
"user agent"`; paths such as `/ehr/callback` without `?code=...`.

**K. Revocation by hand.** Sign in as `sam.scheduler` and open the EHR home page, which shows
"Session ends in about N seconds". In the admin console (`https://iam-admin.hospital.test/`,
realm `hospital`, Users) open `sam.scheduler`, switch **Enabled** off and, on the Sessions
tab, sign the user out. Reload the EHR page in the signed-in window several times.

**Expect:** the page is still served, with the countdown running, until it reaches zero (at
most 300 seconds after sign-in); the next reload shows the sign-in form, and signing in as
`sam.scheduler` is refused. Switch **Enabled** back on afterwards.

**L. Restarting the application.**

```bash
k -n hospital-iam rollout restart deploy/sample-app
k -n hospital-iam rollout status deploy/sample-app
```

**Expect:** after the restart a signed-in browser's next request is sent to Keycloak, because
the application's sessions are gone. A user whose Keycloak session is still valid is signed
back in silently; a user whose account was disabled gets the sign-in form (test K).

### Troubleshooting the application, proxy and network policies

| Symptom | Cause and fix |
|---|---|
| `cluster-ca.pem not found` from `verify_phase4.sh` or `test_sso.py` | The file is exported in the cluster foundation (README, "Building the cluster foundation") and has to be in the repository root |
| The browser warns about the certificate | The local CA is not trusted. Repeat the `security add-trusted-cert` step of the cluster foundation; Firefox keeps its own store and needs the CA imported. After the cluster is recreated the new CA has to be trusted again, and a browser that remembers the HSTS header will not offer to continue past the warning |
| `crictl: command not found` | `crictl` is inside the node container: `docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images` |
| The `sample-app` pod is `ErrImagePull` or `ImagePullBackOff` | The image is not on the node. Load it again (README, step 1 of the Phase 4 section) |
| Sign-in ends with `Invalid parameter: redirect_uri` | The realm's clients are registered for another address, for example `http://localhost:5050` from the container flow. The cluster needs the HTTPS registration of Phase 3 |
| nginx answers `502 Bad Gateway` | The upstream is not Ready or is blocked: `k -n hospital-iam get pods`, `k -n hospital-iam logs deploy/nginx`. During a restart of the application a 502 for a few seconds is normal |
| Pods become NotReady after the network policies are applied | The kubelet's probes are not getting through. `k -n hospital-iam describe pod <name>` shows the failing probe; the policies in `k8s/base/networkpolicies.yaml` need no rule for probes, so check that the Calico pods in `calico-system` are healthy |
| `https://iam-admin.hospital.test` answers 403 | The address nginx sees for this computer is outside `nginx-admin-allow`. `k -n hospital-iam logs deploy/nginx \| grep iam-admin` shows it; add its range to the ConfigMap in `k8s/base/nginx.yaml`, apply the file and run `k -n hospital-iam rollout restart deploy/nginx` |
| The admin console's sign-in ends at a 404 page | The master realm's Frontend URL is not set. Run `scripts/set_admin_frontend_url.py` (README, step 3 of the Phase 4 section); `--check` reports the current value |
| `verify_phase4.sh` warns about error lines in the proxy log | Refusals by the admin allow-list are not counted. Show the others with `k -n hospital-iam logs deploy/nginx \| grep -E '\[(emerg\|alert\|crit\|error)\]'` |
| `test_isolation.sh` reports a "blocked" path as open | A policy is missing or Calico is not enforcing it: `k -n hospital-iam get networkpolicy` and `bash scripts/test_netpol.sh` |
| `test_sso.py` stops with `Could not open a port-forward` | `kubectl` cannot reach the cluster or the `keycloak` pod is not running. Set `KEYCLOAK_ADMIN_URL` to the address of a separately started port-forward to use that instead |

## Checking the backups, the restore drill and the Keycloak upgrade (Part 2, Phase 5)

These checks cover the backup and upgrade tooling of the README section "Backup, restore and
upgrade". They need the cluster of the previous section with the demo users loaded, the three
hostnames in `/etc/hosts`, `cluster-ca.pem` in the repository root, and the backup key pair
(`bash scripts/backup_keygen.sh`). Every terminal needs the shortcut loaded first:

```bash
. scripts/k8s_env.sh
```

### Everything at once

```bash
bash scripts/verify_phase5.sh
```

**Expect:** `[ OK ]` lines in the sections Manifests and pinned versions, Backup objects, Backups
on the volume, Restorability of the newest backup and Keycloak version, and a last line of
`0 failure(s)`. A `[WARN]` line is not a failure; it names a point to look at, such as the
newest backup being more than 36 hours old, a backup file whose mode is not 600, or the private
key being absent from this computer (then the newest backup is not test-decrypted). A `[FAIL]`
for "no backup on the volume" is answered by `bash scripts/backup_now.sh`. The script starts one
short-lived pod that mounts the backup volume read-only, and, when the key is present, decrypts
the newest backup in a temporary folder on this computer that is removed before it ends. It
restarts nothing.

### The automated tests

**A. The restore drill.**

```bash
python3 scripts/test_restore.py prepare
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
python3 scripts/test_restore.py after-backup
bash scripts/restore_db.sh backups/keycloak-20261212T142544Z.dump.gpg --rebuild-volume
python3 scripts/test_restore.py verify
```

The file name in the restore command is the one that `backup_fetch.sh` printed (here, the
drill of 2026-12-12). The restore asks for the word `RESTORE`.

**Expect:** `prepare` prints three `[ OK ]` lines (the first sign-in with authenticator enrollment
and the forced password change, the second sign-in with only a password and a code, the realm's
signing keys recorded) and `3 passed, 0 failed.`; `after-backup` prints one `[ OK ]` and
`1 passed, 0 failed.`; the restore prints its steps with times, `Keycloak is ready.`, and the
elapsed times (about 20 seconds out of service in the drill); `verify` prints five `[ OK ]` lines
(the administrator and the admin API; the existing authenticator with no new enrollment; the
post-backup user absent; the same signing key ids; the master realm's Frontend URL) and
`5 passed, 0 failed.` If the restore did not run, the third line is a `[FAIL]` that
`zz.drill.postbackup` still exists. The test users are named `zz.drill.<name>`; `python3
scripts/test_restore.py cleanup` removes them and the state file `backups/restore-drill-state.json`.

**B. An upgrade.** With the drill user in place, take and copy a backup, then upgrade and check:

```bash
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
bash scripts/set_keycloak_version.sh 26.8.2 0.8.0
bash scripts/build_keycloak_image.sh
k apply -k k8s/base
k -n hospital-iam rollout status deploy/keycloak --timeout=600s
k -n hospital-iam logs deploy/keycloak | grep -iE "Keycloak 26|Updating database|Migrat"
bash scripts/verify_phase5.sh
python3 scripts/test_restore.py verify
python3 scripts/test_sso.py grid
```

**Expect:** the build prints `The image reports: Keycloak 26.8.2` and `The node has
hospital-iam-keycloak:0.8.0.`; the log shows `Keycloak 26.8.2 on JVM`, `Updating database` and,
for a minor upgrade, `Migrating older model to 26.8.0` and `to 26.8.2`, each followed by
`migrated realm master` and `migrated realm hospital` lines (a patch upgrade shows no
`Migrating` line); `verify_phase5.sh` ends `0 failure(s)`, `test_restore.py verify` ends
`5 passed, 0 failed.` and `grid` ends `20 passed, 0 failed.`

**C. A rollback.** The restore uses the backup taken before the upgrade, and the repository
names the old image first:

```bash
bash scripts/set_keycloak_version.sh 26.7.5 0.7.1
bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg
k -n hospital-iam logs deploy/keycloak | grep -iE "Keycloak 26|Updating database|Migrat"
python3 scripts/test_restore.py verify
bash scripts/verify_phase5.sh
```

**Expect:** `Keycloak is ready.` after about 10 seconds out of service; the log reports
`Keycloak 26.7.5` and no `Migrating older model` line; `5 passed, 0 failed.` and `0 failure(s)`.

### One part at a time

**D. The backup objects.**

```bash
k -n hospital-iam get cronjob,pvc,networkpolicy
k -n hospital-iam get secret backup-gpg-public -o jsonpath='{.data.public\.asc}' | base64 --decode | head -1
```

**Expect:** CronJob `postgres-backup` with schedule `30 2 * * *` and `SUSPEND False`; claim
`backup-data` `Bound` with capacity 2Gi; six NetworkPolicies, among them
`allow-postgres-from-backup`; the first line of the key is `-----BEGIN PGP PUBLIC KEY BLOCK-----`.

**E. The private key is not in the cluster.**

```bash
k -n hospital-iam get secret backup-gpg-public -o jsonpath='{.data.public\.asc}' | base64 --decode | grep -c 'PRIVATE KEY'
```

**Expect:** `0`.

**F. A backup is encrypted and intact.**

```bash
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
f=$(ls -1 backups/keycloak-*.dump.gpg | tail -1)
head -c 5 "$f" | od -c | head -1
(cd backups && shasum -a 256 -c "$(basename "$f").sha256")
```

**Expect:** a log ending `backup: N backup(s) on the volume` and `Backup finished.`; `Copied
backups/keycloak-<time>.dump.gpg ... SHA-256 matches`; the first five bytes are not the letters
`PGDMP` (an unencrypted dump starts with them); `keycloak-<time>.dump.gpg: OK`.

**G. A backup can be read with the private key.**

```bash
bash scripts/backup_decrypt.sh "$f" /tmp/check.dump
head -c 5 /tmp/check.dump; echo
rm -f /tmp/check.dump
```

**Expect:** `Decrypted to /tmp/check.dump (<bytes> bytes).` and `PGDMP`. The decrypted file holds
password hashes and authenticator secrets, which is why the last command removes it.

**H. The version is the same everywhere.**

```bash
grep ^KEYCLOAK_ versions.env
k -n hospital-iam get deploy keycloak -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'
k -n hospital-iam exec postgres-0 -c postgres -- psql -U keycloak -d keycloak -Atc "select version from migration_model order by update_time desc limit 1"
k -n hospital-iam logs deploy/keycloak | grep -o "Keycloak 26[0-9.]* on JVM" | tail -1
```

**Expect:** the version in `versions.env`, the image tag in the Deployment, the database's
migration version and the server's log line all name the same Keycloak version.

### Troubleshooting the backups and the upgrade

| Symptom | Cause and fix |
|---|---|
| `verify_phase5.sh` says `versions.env and .env must both exist` | Run it from the repository root; `.env` is the git-ignored file of Part 2, Phase 2 |
| `[FAIL] volume claim backup-data reads 'Pending'` | The claim binds when something first uses it. Run `bash scripts/backup_now.sh` |
| `CronJob postgres-backup does not exist` | The manifests were not applied: `k apply -k k8s/base` |
| `[WARN] the private key ... is not on this computer` | The key pair is in `~/.hospital-iam-backup/` (or `BACKUP_KEY_DIR`). Without it a backup cannot be test-decrypted or restored |
| `backup_now.sh` reports `The backup FAILED` | The Job's log is printed above the message. `no usable public key` means the Secret `backup-gpg-public` is missing (`bash scripts/backup_keygen.sh`); a `pg_dump` error means the database cannot be reached (`k -n hospital-iam get pods`, `k -n hospital-iam get networkpolicy`) |
| `restore_db.sh` says the SHA-256 does not match | The copy is damaged. Fetch it again with `bash scripts/backup_fetch.sh <file name>`, or use the previous backup |
| `Decryption failed (wrong key for this file, or the file is damaged)` | The backup was encrypted to another key pair, for example before `backup_keygen.sh --force`. Point `BACKUP_KEY_DIR` at the folder with the old key |
| `test_restore.py` says `restore-drill-state.json not found` | `prepare` has not been run, or `cleanup` was run. The drill starts again at `prepare` |
| `test_restore.py verify` fails on `zz.drill.postbackup` | The restore did not run or used a backup taken after that user was created. Check the file name that was given to `restore_db.sh` |
| `set_keycloak_version.sh` reports `Cannot write` | The file named in the message is read-only. `ls -lO` on the three files shows whether a permission or a flag is the cause; nothing was changed |
| `kind load docker-image` fails | `build_keycloak_image.sh` then loads a single-platform archive by itself. If that fails too, check that the cluster's node container is running (`docker ps`) |
| After an upgrade, sign-in fails with HTTP 500 | The image is older than the database's schema. Restore the backup taken before the upgrade (`docs/upgrade.md`, section 7) |

## Checking audit logging and hardening (Part 2, Phase 6)

These checks cover the audit logging, the administrator accounts, the Kubernetes roles and the
image scan of the README section "Audit logging and hardening". They need the cluster of the
previous sections with the demo users loaded, the three hostnames in `/etc/hosts`,
`cluster-ca.pem` in the repository root, `KC_AUTOMATION_CLIENT_SECRET` in `.env`, and Docker running
(the scan runs in a container). Every terminal needs the shortcut loaded first:

```bash
. scripts/k8s_env.sh
```

### Everything at once

```bash
bash scripts/verify_phase6.sh
```

**Expect:** `[ OK ]` lines in the sections Manifests and pinned versions, Running workloads, Logs,
Audit export, Realm and administrators, Kubernetes roles and Image scan, and a last line of
`0 failure(s)`. A `[WARN]` line is not a failure: after Phase 6 one is expected, `CRITICAL findings
remain in: postgres (2)`, which names the findings accepted in `docs/image-security.md`. Other
warnings name a point to look at, such as the last export being more than 130 minutes old, or a
bootstrap password still in `.env` or in the shell. The script changes nothing in the cluster.

### The automated tests

**A. The five audited actions.**

```bash
python3 scripts/test_audit.py
```

**Expect:** a test user is created, signs in, fails once with a wrong password and once with a wrong
authenticator code, is moved to another group and is disabled, and each of the five is found in the
Keycloak log as a JSON object (`LOGIN`; `LOGIN_ERROR` with `invalid_user_credentials`; a second
`LOGIN_ERROR`; a `GROUP_MEMBERSHIP` administrator event; a `USER` administrator event with
`previous_enabled` true and `updated_enabled` false). Every nginx access-log line has a request id, no nginx line
has a query string (the error-log lines nginx writes for a refused address are set aside for the request id), and no stored administrator event holds a password. The last line is `15 passed, 0
failed.` The test user is removed at the end.

**B. Nothing that must not be logged is in a log.**

```bash
bash scripts/check_logs_clean.sh
```

**Expect:** a line per search (tokens, authorization codes, passwords, session cookies and the
values of the secrets in `.env`) and a last line of `11 passed, 0 failed.` A match is shown with the
matched text replaced by `[MATCH]` and the exit status is 1.

**C. The live realm and the realm file agree.**

```bash
python3 scripts/apply_realm_settings.py --check
python3 scripts/apply_realm_settings.py --file keycloak/realm/hospital-realm.json
```

**Expect:** every line `[ OK ]` and exit status 0 for both. The first reads the running realm and the
second the file; a `[FAIL]` line names the setting that differs and the exit status is 1. Running the
script without `--check` applies the values that differ.

**D. The administrators.**

```bash
python3 scripts/admin_setup.py status
```

**Expect:** no `[FAIL]` line and exit status 0: two named administrators each with an enrolled
authenticator, the break-glass account present, the `iam-automation` client working and the master
realm's audit settings on, and the line `the bootstrap administrator is gone: no temporary
administrator exists in the master realm`.
`python3 scripts/admin_setup.py drill-break-glass` signs in to the console once with the sealed
credentials and reports success; the sign-in appears in the master realm's events.

**E. The Kubernetes roles.**

```bash
bash scripts/test_rbac.sh
```

**Expect:** 49 lines, each ending `(ok)`, and the last line `Every answer matches the expectation.` A
line ending `(DIFFERS)` names the right that is not as designed and the exit status is 1.
`bash scripts/test_rbac.sh --markdown` prints the same results as a table.

**F. The export and the answer to "who disabled this user?".** Disable and enable a test account
in the administration console as a named administrator, then:

```bash
bash scripts/audit_export_now.sh
bash scripts/audit_fetch.sh --list
bash scripts/audit_fetch.sh
python3 scripts/audit_query.py who-disabled no.group --archive audit-archive
```

**Expect:** a log from the Job ending with a JSON line such as `{"pods": 7, "files": 5, "lines": 118}`;
a list of days with file counts and sizes; `Copied the archive to audit-archive/ (N file(s)); every
SHA-256 matches the value recorded when the file was written.`; and an answer that gives the time
(UTC and local), the administrator's name, id and realm, the address and the resource, followed by
`corroborated by N log record(s)` and the sources that hold the change. If no log record matches, it
says `not corroborated`.

**G. The images.**

```bash
bash scripts/scan_images.sh
head -12 reports/trivy/summary.txt
```

**Expect:** a table of five images with their CRITICAL and HIGH counts, split into findings with a
fix and findings without. After Phase 6 only PostgreSQL has CRITICAL findings (2).

### One part at a time

**H. The log format.**

```bash
k -n hospital-iam logs deploy/keycloak --tail=3
k -n hospital-iam logs deploy/nginx --tail=3
```

**Expect:** Keycloak lines that are JSON objects; nginx access-log lines ending `rid=` and 32 hexadecimal
characters, with no `?` in the request path. A line that begins with a date such as `2026/12/16 14:01:20 [error]` is nginx's own error log (for example `access forbidden by rule` after an address outside the allow-list was refused) and has no request id.

**I. The export objects.**

```bash
k -n hospital-iam get cronjob audit-export
k -n hospital-iam get pvc audit-archive
k -n hospital-iam get role audit-exporter -o jsonpath='{range .rules[*]}{.resources}{" "}{.verbs}{"\n"}{end}'
```

**Expect:** schedule `7 * * * *`, `SUSPEND False`; the claim `Bound` with capacity 2Gi; the Role
`["pods"] ["get","list"]` and `["pods/log"] ["get"]`, nothing else.

**J. Who mounts an API token.**

```bash
k -n hospital-iam get pods -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.automountServiceAccountToken}{"\n"}{end}'
```

**Expect:** `false` for every pod except the `audit-export-` Jobs' pods.

**K. The password blocklist.**

```bash
k -n hospital-iam exec deploy/keycloak -c keycloak -- ls /opt/keycloak/data/password-blacklists
```

**Expect:** `hospital-blocklist.txt`. In the administration console, resetting a demo user's password
to one of the file's entries (the file is lower case; Keycloak compares without regard to case) is
refused by the password policy even though it has 14 or more characters.

**L. The bootstrap administrator is gone.**

```bash
k -n hospital-iam get secret keycloak-admin
```

**Expect:** `Error from server (NotFound)`. `python3 scripts/admin_setup.py status` reports that no
temporary administrator exists.

**M. Single sign-on still works on the new images.**

```bash
python3 scripts/test_sso.py grid
python3 scripts/test_sso.py admin
curl --http2 -s -o /dev/null -w '%{http_code} HTTP/%{http_version}\n' --cacert cluster-ca.pem https://iam.hospital.test/realms/hospital/.well-known/openid-configuration
```

**Expect:** `20 passed, 0 failed.`, `6 passed, 0 failed.` and `200 HTTP/2`.

### Troubleshooting audit logging and hardening

| Symptom | Cause and fix |
|---|---|
| `audit_export_now.sh` says `CronJob audit-export does not exist` | The manifests were not applied: `k apply -k k8s/base` |
| `verify_phase6.sh` fails `every one of the last N nginx access-log lines ends with a request id` | nginx still runs the old log format, because a changed ConfigMap does not restart it: `k -n hospital-iam rollout restart deploy/nginx` |
| `verify_phase6.sh` fails `the Keycloak log is JSON` | The pod was started before `KC_LOG_CONSOLE_OUTPUT=json` was applied. Run `k apply -k k8s/base` and wait for the rollout |
| `verify_phase6.sh` fails `the live realm differs` | Run `python3 scripts/apply_realm_settings.py`, which applies the values that differ, and run the check again |
| `check_logs_clean.sh` reports a match | Run it again and read which search matched; a count above zero for tokens, codes, passwords or secrets is a real finding: find the line with `k -n hospital-iam logs <pod>` and the matched search term, and fix the component that logs it |
| `admin_setup.py create` or `retire-bootstrap` says the bootstrap administrator is needed | Both sign in with the bootstrap credentials, so `KC_BOOTSTRAP_ADMIN_USERNAME` and `KC_BOOTSTRAP_ADMIN_PASSWORD` must be in `.env` and loaded into the shell (`set -a; . ./.env; set +a`). `status`, `drill-break-glass` and every other script use the `iam-automation` client |
| Scripts fail with HTTP 401 or 400 on the token request | `KC_AUTOMATION_CLIENT_SECRET` in `.env` is empty or differs from the one the client was created with. `admin_setup.py status` shows whether the client works |
| `audit_query.py who-disabled` prints `not corroborated` | Only one of the database events, the live log and the archive holds the change. Run `bash scripts/audit_export_now.sh` and `bash scripts/audit_fetch.sh`, then add `--archive audit-archive` |
| `audit_query.py` shows an id and not a username for the actor | The administrator's account no longer exists. Disable accounts and do not delete them |
| `scan_images.sh` stops at the Docker socket | Docker is not running or the socket is not mounted; start Docker Desktop and run it again |
| `scan_images.sh` fails to download the database | It needs the network on the first run; the database is then kept in the volume `hospital-iam-trivy-cache` |
| `pin_image.sh` reports that the tag does not exist | Check the repository name: nginx's unprivileged images are `nginx/nginx-unprivileged` from 1.30.7 and `nginxinc/nginx-unprivileged` before |
| `sync_image_pins.py --check` reports a difference | `python3 scripts/sync_image_pins.py` writes the pinned references into `k8s/base` and `app/Dockerfile` |
| `test_rbac.sh` reports `error` in place of yes or no | `kubectl` cannot reach the cluster, or the context `kind-hospital-iam` does not exist |

## Checking runbooks, access review and routine checks (Part 2, Phase 7)

These checks cover the six runbooks in `docs/runbooks/`, the final role matrix and the scripts the
runbooks use (README section "Runbooks, access review and routine checks"). They need the cluster
of the previous sections with the demo users loaded, the three hostnames in `/etc/hosts`,
`cluster-ca.pem` in the repository root and `KC_AUTOMATION_CLIENT_SECRET` in `.env`. Every terminal
needs the shortcut loaded first:

```bash
. scripts/k8s_env.sh
```

Every script in this section only reads. The runbooks themselves change the system and are
performed by a named administrator; their rehearsal records are the evidence that they were run.

### Everything at once

```bash
bash scripts/verify_phase7.sh
```

**Expect:** `[ OK ]` lines in the sections Runbooks, Role matrix, Scripts, Against the cluster (read-only)
and Rehearsals, and a last line of `0 failure(s)`. A `[WARN]` line is not a failure. Two kinds
are expected: a rehearsal record whose table has no filled row (the script counts the rows of every
runbook's "Rehearsal record"), and the break-glass account's sign-ins in the last 24 hours when the
runbook was rehearsed that day. The script checks that each runbook exists with its summary table and
rehearsal record, that the offboarding runbook states the measured revocation window (297 and 302
seconds) and the emergency lever, that the authenticator reset begins with an identity check, that
every script a runbook names exists, that the 78 cells of the role matrix equal the table in
`scripts/test_sso.py`, that the scripts compile, and that `access-review/` is git-ignored.

### The helper scripts

**A. A user's state, with expectations.**

```bash
python3 scripts/user_status.py no.group
python3 scripts/user_status.py no.group --expect enabled,no-groups,no-role,no-sessions
python3 scripts/user_status.py former.employee --expect disabled,no-sessions,no-offline-sessions
echo "exit status $?"
```

**Expect:** the first call prints the account state, groups, roles and where each comes from, the
authenticator, pending required actions, sessions and the last events. In the second and third,
every condition is printed with `[ OK ]` and the exit status is 0. A condition that does not hold
prints `[FAIL]` and the exit status is 1: for example `--expect enabled` on `former.employee`.
`user_status.py` of a name that does not exist in the hospital realm says so and does not guess; the
same name in the master realm needs `--realm master`.

**B. The access review.**

```bash
python3 scripts/access_review.py
ls -l access-review/
```

**Expect:** a count of users and groups, a list of findings, and `Files written to access-review/<date-time>/`
with `users.csv`, `groups.csv`, `administrators.csv` and `findings.txt`. The folder is mode 700 and
each file mode 600 (`ls -l access-review/*/`). Each run writes its own folder, so a second run on the
same day does not replace the first. On the demo realm the findings are the demo accounts that have
never signed in; each is a question for the reviewer.

To test the roster comparison, make a file with one username per line, one of them a name that has
no account:

```bash
printf 'username\nnina.nurse\nghost.person\n' > /tmp/roster-test.csv
python3 scripts/access_review.py --roster /tmp/roster-test.csv --out /tmp/review-test
rm -rf /tmp/roster-test.csv /tmp/review-test
```

**Expect:** `ghost.person` with `on the roster, no account` among the findings, and an enabled account that is
not in the file reported as `not on the roster`. A disabled account of someone who left is not
reported as missing from the roster.

**C. Audit questions for the runbooks.**

```bash
python3 scripts/audit_query.py admin-actions 1
python3 scripts/audit_query.py signins no.group
python3 scripts/audit_query.py signins ivy.it.admin --realm master
python3 scripts/audit_query.py breakglass
```

**Expect:** the administrator events of the last day with the acting administrator's name; the
sign-in events of the user; the same for an administrator in the master realm; and every sign-in,
failure and sign-out of the break-glass account, with the line `Stored master realm events for the account: N.`
The last needs the master-realm role `view-events` on the `iam-automation` client; without it the
script says which role is missing and shows what the pod log holds.

**D. The daily and weekly checks.**

```bash
python3 scripts/routine_checks.py daily
python3 scripts/routine_checks.py weekly
```

**Expect:** a line for the pods, the four workloads, the age of the last backup, the age of the last
audit export, and the Keycloak checks (failed sign-ins, break-glass use, administrator actions),
each `[ OK ]`, `[WARN]`, `[FAIL]` or `[info]`; the weekly run adds the certificates, volume use,
the archive's projected size and the age of the last scan. On a healthy cluster everything is
`[ OK ]` except that the break-glass account is reported as `[FAIL]` while its sign-ins in the last
24 hours are counted: that is the check working. The exit status is 1 if any line is `[FAIL]`. The
daily run took 2 seconds and the weekly run 4 seconds on the cluster.

**E. The checks report an outage.** This drill takes Keycloak down for about a minute and
brings it back. Run it when nobody is using the system.

```bash
k -n hospital-iam scale deploy/keycloak --replicas=0
python3 scripts/routine_checks.py daily
k -n hospital-iam scale deploy/keycloak --replicas=1
k -n hospital-iam rollout status deploy/keycloak --timeout=300s
python3 scripts/routine_checks.py daily
```

**Expect:** while Keycloak is stopped, the first run prints `keycloak is scaled to zero` (or a pod
`terminating` while it shuts down) and `the Keycloak checks stopped: Keycloak did not answer`, with
a pointer to `docs/runbooks/break-glass.md` section 5, and does not end in a traceback. After the
rollout the second run shows the pods and workloads `[ OK ]` again.

**F. The break-glass code and rotation.** These two change the sealed credential of the account and
are run only as the break-glass runbook's rehearsal, by a named administrator.

```bash
python3 scripts/admin_setup.py break-glass-code
python3 scripts/admin_setup.py status
```

**Expect:** a six-digit code and the seconds it remains valid (the secret is never printed), and a
status that lists the two named administrators and the break-glass account each with a password and
an authenticator and no temporary administrator. `rotate-break-glass` asks for the named
administrator's password and code at a prompt, replaces the account's password and authenticator,
writes a new sealed file and proves the new credentials with one sign-in; its steps and the record
are in `docs/runbooks/break-glass.md` section 4.

### The role matrix

**G. Every cell of the role matrix is the tested behaviour.**

```bash
python3 scripts/test_sso.py grid
```

**Expect:** `20 passed, 0 failed.` The matrix in `docs/role-matrix.md` lists 78 cells (six roles
against thirteen pages: 28 allowed, 50 denied) and `verify_phase7.sh` compares each cell with the page
table that this test enforces.

### Troubleshooting runbooks, access review and routine checks

| Symptom | Cause and fix |
|---|---|
| `routine_checks.py daily` fails `the last successful backup is ... old` | The nightly backup did not run. On a cluster that runs on a workstation this happens when the workstation is asleep or Docker is stopped at the scheduled time (02:30 UTC) and stays so for more than the 12-hour start window; the run is then not made up. `bash scripts/backup_now.sh` takes one now |
| `routine_checks.py daily` fails on the audit export | The hourly export missed its 3-hour window for the same reason. `bash scripts/audit_export_now.sh` runs it now |
| `routine_checks.py` fails `the break-glass account was used or tried` | The account signed in during the last 24 hours. If nobody was meant to use it, treat it as an incident (`docs/runbooks/break-glass.md`, section 3); after a recorded use, rotate the credentials. The line clears when the sign-ins are older than 24 hours |
| `user_status.py` says `No user named ... in realm hospital` | The name is wrong, or the account was created in another realm. In the console, the realm name must read `Hospital IAM (Fictional)` and the address must contain `#/hospital/` |
| A new account's Join Groups dialog is empty | The account is being created in the master realm, which has no department groups. Switch the realm to `Hospital IAM (Fictional)` |
| `access_review.py` reports `username on the roster, no account` for the header line | The roster has a header without a column named `username`; name the column `username`, or use a plain list with one name per line |
| `audit_query.py breakglass` says a role is missing | Grant `view-events` on the master realm to the `iam-automation` service account in the console (realm master, Clients, `iam-automation`, Service account roles) |
| `admin_setup.py rotate-break-glass` stops with `The password has already changed` | The sign-in page or the enrolment page did not behave as the script expects, or Keycloak did not answer. The new password was not saved anywhere, so run `rotate-break-glass` again (not `drill-break-glass`), signing in again as the named administrator |
| `verify_phase7.sh` warns that a rehearsal record is empty | The table at the foot of that runbook has no completed row; it is filled in when the runbook is rehearsed |

## Checking the system rebuilt from a clean checkout (Part 2, Phase 8)

These checks cover the README section "Rebuilding the whole system from a clean checkout" and the Phase 8
documents. Run them from the repository root with `. scripts/k8s_env.sh` loaded. The commands of each phase
section above still apply; this section adds what is specific to a rebuild. The README section ends with a
table of the results to expect.

**A. What each step of the rebuild should give.**

| Step | Check | Expect |
|---|---|---|
| 1 | `bash scripts/preflight.sh` | `0 failure(s), 0 warning(s)` |
| 2 | `k get tigerastatus` | Every row `True` under `AVAILABLE` (it prints `No resources found` for the first seconds) |
| 3 | `bash scripts/verify_phase2.sh \| tail -6` | `0 failure(s), 0 warning(s)` |
| 5 | `k -n hospital-iam get pods` | `postgres-0`, `keycloak`, `sample-app` and `nginx` each `1/1 Running`, Keycloak with `0` restarts |
| 6 | `curl -s -o /dev/null -w "%{http_code}\n" http://localhost:18080/realms/master` through the port-forward | `200`, then nine users created and the frontend URL set |
| 7 | `bash scripts/backup_now.sh` and `backup_fetch.sh` | A `.dump.gpg` file copied to the workstation, with `SHA-256 matches the value recorded at backup time` |
| 8 | `python3 scripts/admin_setup.py status` before the first sign-ins | `[FAIL]` for each named administrator (`has not finished enrolment`): expected |
| 8 | `retire-bootstrap` before both have enrolled | `Fewer than two named administrators have finished enrolment`: expected, and nothing is deleted |
| 8 | `python3 scripts/admin_setup.py status \| grep -E "FAIL"` after both have enrolled | No output; `retire-bootstrap` then reports the bootstrap administrator deleted and its credentials refused (HTTP 400) |
| 9 | The checks of the README step 9 | The results of the table that ends that section |
| 10 | The restore drill | `Keycloak is ready.` and `test_restore.py verify` `5 passed, 0 failed` |

**B. Keycloak waits for PostgreSQL.** This stops the database, restarts Keycloak while it is down, and brings
the database back. The volume stays, so no data is lost.

```bash
k -n hospital-iam scale statefulset/postgres --replicas=0
k -n hospital-iam wait --for=delete pod/postgres-0 --timeout=120s
k -n hospital-iam delete pod -l app.kubernetes.io/name=keycloak
sleep 25
k -n hospital-iam get pods -l app.kubernetes.io/name=keycloak
k -n hospital-iam logs deploy/keycloak -c wait-for-postgres --tail=2
k -n hospital-iam scale statefulset/postgres --replicas=1
k -n hospital-iam rollout status statefulset/postgres --timeout=300s
k -n hospital-iam rollout status deploy/keycloak --timeout=600s
k -n hospital-iam get pods
```

**Expect:** after the `sleep`, the Keycloak pod shows `Init:0/1` and the log shows `waiting for postgres`.
After PostgreSQL returns, both rollouts finish and the Keycloak pod is `1/1 Running` with `RESTARTS` `0`.

**C. The documents point at things that exist.** Every repository path that `docs/hipaa-mapping.md` and
`docs/demo-script.md` name with a directory exists:

```bash
for d in docs/hipaa-mapping.md docs/demo-script.md; do
  grep -o '`[A-Za-z0-9_./-]*/[A-Za-z0-9_./-]*\.\(md\|py\|sh\|yaml\|json\|env\|pem\)`' $d | tr -d '`' | sort -u |
    while read f; do [ -e "$f" ] || echo "missing: $f"; done
done
```

**Expect:** no output.

**D. The mapping's evidence runs.** The commands the mapping names as evidence are the checks of the earlier
sections: `python3 scripts/test_sso.py grid` (20 passed), `python3 scripts/test_sso.py revocation`,
`bash scripts/test_isolation.sh`, `bash scripts/test_rbac.sh`, `python3 scripts/test_audit.py`,
`bash scripts/check_logs_clean.sh`, `python3 scripts/admin_setup.py status` and `python3 scripts/test_restore.py`.
`docs/hipaa-mapping.md` ends its mapping with a table of the results of these checks on the rebuilt cluster.

### Troubleshooting the rebuild

| Symptom | Cause and fix |
|---|---|
| `k get tigerastatus` prints `No resources found` | Calico was created seconds ago; run it again until every row is `True` |
| The Keycloak pod stays at `Init:0/1` | See the table "Troubleshooting PostgreSQL and Keycloak": PostgreSQL is not accepting connections, or Keycloak was applied without the rest of the base |
| `verify_phase6.sh` reports `Secret keycloak-admin still exists` | The cleanup after `retire-bootstrap` was not done: `k -n hospital-iam delete secret keycloak-admin` |
| `verify_phase6.sh` warns that the shell still has `KC_BOOTSTRAP_ADMIN_PASSWORD` | Run `unset KC_BOOTSTRAP_ADMIN_USERNAME KC_BOOTSTRAP_ADMIN_PASSWORD`, or open a new terminal |
| `verify_phase6.sh` or `sync_image_pins.py --check` reports that an image differs from `versions.env` | A manifest carries an older pin: `python3 scripts/sync_image_pins.py` writes the pinned references into `k8s/base` and `app/Dockerfile` |
| `restore_db.sh` ends with `Keycloak did not become ready` | `k -n hospital-iam describe pod -l app.kubernetes.io/name=keycloak`; a missing ConfigMap in the events means Keycloak was not applied with `kubectl apply -k k8s/base` |
| `retire-bootstrap` says `Fewer than two named administrators have finished enrolment` | Each named administrator must sign in once at `https://iam-admin.hospital.test/`, set a password and enrol an authenticator |
