# Testing Guide

A step-by-step walkthrough for trying out the project without reading the build
process. Everything here uses fictional users and data. It describes the system as
run on branch `part2` (README, "Running the Phase 1 images"). The single-container
Part 1 system is on the `part1-complete` tag. The Kubernetes cluster foundation
(Part 2, Phase 2), the PostgreSQL and Keycloak deployment (Part 2, Phase 3) and the
sample application, proxy and network policies (Part 2, Phase 4), and the backups, the restore
drill and the Keycloak upgrade (Part 2, Phase 5) are checked separately, in the last four
sections; they do not need the containers described here.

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
it is a temporary admin user is expected.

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
for s in keycloak-admin keycloak-db postgres-superuser client-secrets app-session demo-users; do
  printf '%-20s' "$s"
  k -n hospital-iam get secret "$s" -o json | python3 -c 'import sys,json,base64; d=json.load(sys.stdin)["data"]; print(", ".join("%s(%d chars)"%(k,len(base64.b64decode(v))) for k,v in sorted(d.items())))'
done
```

**Expect:** six lines, each listing the keys in the Secret table of `docs/build-process.md`
(Part 2, Phase 2, decision 7), with a length above zero.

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
| The Keycloak pod restarts with `Failed to obtain JDBC connection` or an authentication error | PostgreSQL is not Ready, or `KEYCLOAK_DB_PASSWORD` in `.env` was changed after PostgreSQL first started. The role is created once, so the password in the database does not follow `.env` |
| `verify_phase3.sh` reports `OOMKilled` | Keycloak's memory limit in `k8s/base/keycloak.yaml` is too low for its heap |
| The administrator sign-in is refused (HTTP 401) | The values in `.env` differ from those in Secret `keycloak-admin`, or the bootstrap administrator was created earlier with other values |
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

**Expect:** six `[ OK ]` lines (the master realm's form posts to the admin name; the bootstrap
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
`https://iam-admin.hospital.test/` shows the administration console's sign-in (use the
bootstrap administrator from `.env`) and `https://iam.hospital.test/admin/` shows a 404 page.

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
k apply -f k8s/base/keycloak.yaml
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
