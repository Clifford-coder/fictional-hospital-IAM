# Hospital IAM (Keycloak)

A centralized identity and access management (IAM) system for a **fictional**
hospital, built on the official Keycloak container image. It replaces three
separate internal logins (an electronic health records system, an internal
wiki, and a scheduling/reporting dashboard) with a single identity provider, so
IT has one place to enforce password policy and multi-factor authentication
(MFA), and one step to revoke a staff member's access when they leave or change
roles.

## Project scope

**Included in this repository**

- Custom Keycloak image built from the official base image
- Custom realm with hospital roles (Nurse, Physician, and others), assigned
  through groups
- Password policy, brute-force protection, and mandatory TOTP-based MFA
- OpenID Connect (OIDC) single sign-on (SSO) across three sample applications,
  with role-based access enforced in each
- Audit logging of user and administrator events
- Documentation: image build process and the role/permission matrix

**Part 2: Kubernetes deployment (complete: branch `part2`, Git tag `part2-complete`)**

- Final deployment as separate workloads on a local Kubernetes (kind) cluster:
  Keycloak, PostgreSQL, the sample applications, and an nginx reverse proxy
  handling TLS
- Nightly encrypted backups of the identity database, a rehearsed restore, and
  rehearsed Keycloak upgrades with a rollback (`docs/backup-restore.md` and
  `docs/upgrade.md`)
- JSON audit logs (sign-in and administrator events, with a request id from the
  proxy to the application) exported hourly to an archive kept for six years, named
  administrator accounts with MFA in place of the bootstrap administrator, Kubernetes
  roles for viewing and operating the system, and a scan of every image
  (`docs/audit-logging.md`, `docs/image-security.md`, `docs/role-matrix.md`)
- Six runbooks for the people who run the system (onboarding, offboarding and role
  change, authenticator reset, the sealed break-glass account, the quarterly access review,
  and daily and weekly checks), each rehearsed on the cluster and timed, with the scripts that
  support them, and the completed role/permission matrix (`docs/runbooks/` and
  `docs/role-matrix.md`)
- A mapping of each design decision (MFA, audit logging, RBAC, and the others) to the HIPAA
  Security Rule provisions it supports, separating what is required today from what the January 2025
  proposed rule would add (`docs/hipaa-mapping.md`), and a five-minute demonstration script
  (`docs/demo-script.md`)
- The whole system rebuilt from a clean checkout, with the commands that worked recorded in "Rebuilding
  the whole system from a clean checkout" and the time and the gaps the rebuild found in `docs/build-process.md`

## Status

| Part | State |
|---|---|
| Part 1: single Keycloak container, realm, MFA, SSO, audit events | Complete (Git tag `part1-complete`) |
| Part 2, Phase 0: pinned versions, realm aligned with the documents, workstation checks | Complete |
| Part 2, Phase 1: optimized Keycloak image, containerized sample app, demo users separated from the realm | Complete |
| Part 2, Phase 2: kind cluster with an enforcing network plugin, Pod Security labels, local certificate authority, Secrets | Complete |
| Part 2, Phase 3: PostgreSQL and Keycloak on Kubernetes, hospital realm imported, demo users loaded | Complete |
| Part 2, Phase 4: sample application and nginx TLS proxy in the cluster, network policies, single sign-on and isolation tests, revocation window measured | Complete |
| Part 2, Phase 5: encrypted nightly backups, restore drill, Keycloak patch and minor upgrades with rollback (now on 26.8.2) | Complete |
| Part 2, Phase 6: JSON audit logs and hourly export, retention, named administrators with TOTP and the bootstrap administrator retired, Kubernetes viewer and operator roles, password blocklist, image scan and fixes | Complete |
| Part 2, Phase 7: runbooks for onboarding, offboarding, authenticator reset, break-glass, access review and routine checks, each rehearsed on the cluster; the helper scripts; the final role matrix | Complete |
| Part 2, Phase 8: HIPAA mapping, demonstration script, final documentation, clean-room rebuild, release | Complete (Git tag `part2-complete`) |

The Part 1 quick start below builds Part 1 as tagged (`git checkout part1-complete`). The quick start
for the finished Part 2 system is "Rebuilding the whole system from a clean checkout" (`git checkout
part2-complete`). The phase sections that follow record how each part was built, and the commands in them
are the ones used at that phase; where a later phase changed a command, the later form is the one to use
(for example, Keycloak is applied with `k apply -k k8s/base`, since Phase 6 gave it a generated ConfigMap).
The current images are run as described under "Running the Phase 1 images", and the
cluster foundation is built as described under "Building the cluster foundation",
PostgreSQL and Keycloak are deployed as described under "Deploying PostgreSQL and Keycloak",
and the sample application, the proxy and the network policies as described under
"Deploying the application, proxy and network policies", backup, restore and
the Keycloak upgrade as described under "Backup, restore and upgrade", and the audit logging,
administrator accounts, Kubernetes roles and image scan as described under "Audit logging and
hardening", and the runbooks, the access review and the routine checks as described under
"Runbooks, access review and routine checks". Part 2
changes are recorded in `docs/build-process.md` under "Part 2: Kubernetes
deployment".

## About the sample applications

The three "applications" (EHR, wiki, scheduling/reporting dashboard) are
**proof-of-concept stand-ins, not real software.** They exist only to show that
Keycloak's login, role enforcement, and single sign-on work end to end.

- One small Flask program serves all three under `/ehr`, `/wiki`, and
  `/dashboard`, and each is registered as its own OpenID Connect client.
- They are deliberately thin: a handful of role-gated pages each.
- Any "records" they display are hard-coded, obviously fictional placeholders.
- They have no database of their own.
- They are **not** an EHR, a wiki, or a scheduling system, and nothing here is
  suitable for handling real clinical workflows.

## Data policy

All users, roles, and records in this project are fictional. Names are
obviously fake, email addresses use `example.org`, and no real person or
patient data is ever used or stored here.

## Pinned versions

| Component | Version |
|---|---|
| Keycloak | 26.7.4 (`quay.io/keycloak/keycloak:26.7.4`) |
| Docker | 29.7.2 |
| Sample app dependencies | Pinned in `app/requirements.txt` (Flask 3.1.3; Authlib 1.6.12 at the Part 1 tag and 1.9.1 on branch `part2`); Python 3.9 or newer |

Images are always referenced by exact tag, never `latest`.

**Part 2 pins** are all in one file, `versions.env`, and every image there is
also pinned by digest (`name:tag@sha256:...`) so a moved tag cannot change what
runs.

| Component | Version |
|---|---|
| Keycloak | 26.8.2 (Part 1 and the start of Part 2 used 26.7.4; upgraded in Phase 5 through the patch release 26.7.5) |
| kind / Kubernetes node image | v0.33.0 / `kindest/node` v1.36.4 |
| Calico (NetworkPolicy enforcement) | v3.33.0 |
| cert-manager | v1.21.3 |
| PostgreSQL | 17.12 |
| nginx (`nginx/nginx-unprivileged`, Alpine) | 1.30.7 (1.30.6 until Phase 6; published as `nginxinc/nginx-unprivileged` up to that release) |
| Python (application image) | 3.13.18 (slim) |
| gunicorn (application image) | 23.0.0 on Python below 3.10, 27.0.1 on 3.10 and above |
| Authlib / urllib3 (application image) | 1.9.1 / 2.8.0 |
| Trivy (image scanner, run in a container) | 0.69.3, pinned by digest |
| Workstation used for the Phase 8 rebuild | macOS on Apple silicon, Docker 29.7.2 (7.7 GB of memory, 11 CPUs), kubectl 1.36 (client v1.36.1), kind v0.33.0, Python 3.9.6 |

Local image tags: `hospital-iam-keycloak:0.6.0` and `hospital-iam-app:0.6.0` for the
container flow, and `hospital-iam-keycloak:0.8.1` for the cluster (Keycloak 26.8.2 with the
sample-application clients registered for HTTPS and the JSON log; `0.8.0` has the same content,
and `0.7.0` and `0.7.1` were the builds on 26.7.4 and 26.7.5). The cluster runs the application
image `hospital-iam-app:0.6.2` (the access-log format without the query string, the updated
dependencies, and no `pip`). The nightly backup runs the same PostgreSQL image as the server, and
the audit export runs the same Python image as the application. The `wait-for-postgres` init container of
the Keycloak pod runs the same PostgreSQL image too, which is already on the node.

## Repository layout

```
hospital-iam/
  versions.env     every Part 2 pinned version and local setting
  keycloak/        Dockerfile (optimized, two-stage), .dockerignore,
                   realm/hospital-realm.json (structure only, no users),
                   demo/demo_users.json, demo/load_demo_users.py,
                   scripts/seed_group_roles.py, scripts/seed_clients.py,
                   scripts/split_demo_users.py
  app/             app.py, requirements.txt, Dockerfile, .dockerignore
                   (proof-of-concept sample apps)
  k8s/             cluster/kind-config.yaml, base/ (namespace.yaml, pki.yaml,
                   postgres.yaml, backup.yaml, audit.yaml, rbac.yaml, keycloak.yaml,
                   app.yaml, nginx.yaml, networkpolicies.yaml, kustomization.yaml;
                   audit/export_logs.py, blocklist/hospital-blocklist.txt),
                   overlays/local/ (empty, reserved)
  nginx/           reserved; the proxy configuration is in the ConfigMaps of
                   k8s/base/nginx.yaml
  scripts/         preflight.sh, verify_realm.sh, reconcile_realm.py,
                   k8s_env.sh, test_netpol.sh, create_secrets.sh, verify_phase2.sh,
                   test_restart_persistence.sh, verify_phase3.sh,
                   set_admin_frontend_url.py, test_isolation.sh, test_sso.py,
                   verify_phase4.sh, backup_keygen.sh, backup_lib.sh,
                   backup_now.sh, backup_fetch.sh, backup_decrypt.sh,
                   restore_db.sh, test_restore.py, set_keycloak_version.sh,
                   build_keycloak_image.sh, verify_phase5.sh, kc_auth.py,
                   admin_setup.py, apply_realm_settings.py, build_blocklist.py,
                   audit_export_now.sh, audit_fetch.sh, audit_query.py,
                   test_audit.py, check_logs_clean.sh, test_rbac.sh,
                   pin_image.sh, sync_image_pins.py, scan_images.sh,
                   trivy_where.py, build_app_image.sh, verify_phase6.sh,
                   user_status.py, access_review.py, routine_checks.py,
                   verify_phase7.sh
  cluster-ca.pem   git-ignored: the public certificate of the local authority, exported in Phase 2
  backups/         git-ignored: encrypted backup copies and the drill's state file
  audit-archive/   git-ignored: copies of the exported logs
  access-review/   git-ignored: the quarterly access review exports (names and group membership)
  reports/trivy/   the image scan summaries (the per-image JSON reports are git-ignored)
  docs/            build-process.md, role-matrix.md, testing-guide.md,
                   backup-restore.md, upgrade.md, audit-logging.md,
                   image-security.md, hipaa-mapping.md, demo-script.md,
                   runbooks/ (onboarding.md, offboarding.md, mfa-reset.md,
                   break-glass.md, access-review.md, routine-checks.md)
  .env.example     variable names only, no values; real .env is git-ignored
  README.md
```

## Quick start (Part 1, tag `part1-complete`)

These steps build and run the single-container Part 1 system. They work on the
`part1-complete` tag, not on branch `part2`, where the Keycloak image is no longer in
development mode and the realm file holds no users.

Prerequisites: Docker, and Python 3.9 or newer.

**1. Configure.** Copy the example file, then give every variable in `.env` a
value: choose an admin password, and generate each secret with
`openssl rand -hex 24`. Use no quotation marks around the values. The sample
applications refuse to start while any of their secrets is empty.

```bash
cp .env.example .env
```

**2. Start Keycloak.**

```bash
docker build -t hospital-iam-keycloak:0.5.0 ./keycloak
docker run --rm --name iam -p 8080:8080 -p 9000:9000 \
  --env-file .env hospital-iam-keycloak:0.5.0
```

**3. Start the sample applications** in a second terminal.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r app/requirements.txt
python app/app.py
```

- Sample applications: http://localhost:5050 (use `localhost`, not `127.0.0.1`)
- Admin console: http://localhost:8080 (credentials from `.env`)
- Hospital user sign-in: http://localhost:8080/realms/hospital/account
- Health check: http://localhost:9000/health/ready
- Audit events: `docker logs iam 2>&1 | grep "org.keycloak.events"`

The `hospital` realm, its fictional users, and the three application clients are
imported automatically on startup. Hospital users must enroll an authenticator
app (TOTP) at first sign-in. This runs Keycloak in development mode for local
use only, and data, including authenticator enrollments, is discarded when the
container stops. See `docs/build-process.md` for how the image is built.

## Running the Phase 1 images (branch `part2`)

Prerequisites: Docker, Python 3.9 or newer (for the loader script), and a `.env` in
which every variable has a value (see "Secrets"). Load the pinned versions and the
secrets in every new terminal:

```bash
set -a; . ./versions.env; . ./.env; set +a
```

**1. Build the images.**

```bash
docker build -t hospital-iam-keycloak:0.6.0 ./keycloak
docker build -t hospital-iam-app:0.6.0 ./app
```

**2. Start PostgreSQL and Keycloak** on a shared network.

```bash
export KC_DB_PASSWORD="$KEYCLOAK_DB_PASSWORD"
docker network create iam-net

docker run -d --name pg --network iam-net \
  -e POSTGRES_USER=keycloak -e POSTGRES_DB=keycloak -e POSTGRES_PASSWORD="$KEYCLOAK_DB_PASSWORD" \
  "$POSTGRES_IMAGE"
until [ "$(docker logs pg 2>&1 | grep -c 'ready to accept connections')" -ge 2 ]; do sleep 2; done

docker run -d --name keycloak --network iam-net -p 8080:8080 -p 9000:9000 \
  -e KC_DB_URL=jdbc:postgresql://pg:5432/keycloak -e KC_DB_USERNAME=keycloak -e KC_DB_PASSWORD \
  -e KC_HOSTNAME=http://localhost:8080 -e KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true -e KC_HTTP_ENABLED=true \
  -e KC_BOOTSTRAP_ADMIN_USERNAME -e KC_BOOTSTRAP_ADMIN_PASSWORD \
  -e EHR_CLIENT_SECRET -e WIKI_CLIENT_SECRET -e DASHBOARD_CLIENT_SECRET \
  hospital-iam-keycloak:0.6.0
until curl -fs http://localhost:9000/health/ready >/dev/null; do sleep 3; done
```

**3. Load the fictional users, then start the sample applications.**

```bash
python3 keycloak/demo/load_demo_users.py

docker run -d --name app --network iam-net -p 5050:5050 \
  -e KEYCLOAK_ISSUER=http://localhost:8080/realms/hospital \
  -e KEYCLOAK_DISCOVERY_URL=http://keycloak:8080/realms/hospital/.well-known/openid-configuration \
  -e APP_BASE_URL=http://localhost:5050 \
  -e APP_SECRET_KEY -e EHR_CLIENT_SECRET -e WIKI_CLIENT_SECRET -e DASHBOARD_CLIENT_SECRET \
  hospital-iam-app:0.6.0
```

- Sample applications: http://localhost:5050 (use `localhost`, not `127.0.0.1`)
- Admin console: http://localhost:8080 (credentials from `.env`)
- Hospital user sign-in: http://localhost:8080/realms/hospital/account
- Health check: http://localhost:9000/health/ready
- Realm settings as the server reports them: `bash scripts/verify_realm.sh`
- Audit events: `docker logs keycloak 2>&1 | grep "org.keycloak.events"`

Each demo user starts with the password from `DEMO_USER_PASSWORD`, marked temporary:
the first sign-in forces enrollment of an authenticator app (TOTP) and a new password.

**To stop and start over**, remove the containers and the network. This also discards
the database, so all enrollments and password changes are lost:

```bash
docker rm -f app keycloak pg
docker network rm iam-net
```

The `part2` images are production-shaped: Keycloak runs with `start --optimized`
against PostgreSQL, and the application runs under gunicorn as a non-root user. They
are served over plain HTTP on `localhost`. In the cluster the nginx proxy of Phase 4 serves
the same application over HTTPS.

Since Phase 3 the realm file registers the sample applications' HTTPS addresses
(`https://apps.hospital.test`) for the cluster, so a sign-in through `http://localhost:5050`
is refused with an invalid redirect address. To run this container flow again, register the
local addresses and rebuild the image, and register the HTTPS addresses again before building
the cluster image:

```bash
python3 keycloak/scripts/seed_clients.py keycloak/realm/hospital-realm.json --base-url http://localhost:5050
docker build -t hospital-iam-keycloak:0.6.0 ./keycloak
```

## Building the cluster foundation (Phase 2, branch `part2`)

Prerequisites: Docker running, `kubectl` 1.36, `kind` v0.33.0, a `.env` in which every
variable has a value (see "Secrets"), and the three public hostnames in `/etc/hosts`
(see "Part 2 workstation checks"). Run every command from the repository root. In each
new terminal, load the pinned versions, the secrets and the `k` shortcut (a function for
`kubectl --context kind-hospital-iam`, so a command can never reach another cluster):

```bash
. scripts/k8s_env.sh
```

**1. Create the cluster.** One node, no built-in network plugin, host ports 443 and 80
forwarded to the NodePorts the proxy will use. The node stays `NotReady` until the
network plugin is installed.

```bash
kind create cluster --config k8s/cluster/kind-config.yaml
```

**2. Install Calico**, which enforces NetworkPolicy, and wait until every row of
`tigerastatus` is Available.

```bash
BASE="https://raw.githubusercontent.com/projectcalico/calico/${CALICO_VERSION}/manifests"
k create -f "$BASE/v3_projectcalico_org.yaml"
k create -f "$BASE/tigera-operator.yaml"
k create -f "$BASE/custom-resources.yaml"
k get tigerastatus
```

**3. Create the namespace** (Pod Security labels), **install cert-manager**, then create the
local CA and the server certificate.

```bash
k apply -f k8s/base/namespace.yaml
k apply -f "https://github.com/cert-manager/cert-manager/releases/download/${CERT_MANAGER_VERSION}/cert-manager.yaml"
k -n cert-manager wait --for=condition=Available deployment --all --timeout=240s
k apply -k k8s/base
k -n hospital-iam wait --for=condition=Ready certificate/hospital-ca certificate/hospital-tls --timeout=120s
```

**4. Trust the local CA on the workstation** (macOS, this user only, TLS only). The CA
certificate is public; `cluster-ca.pem` is git-ignored.

```bash
k -n hospital-iam get secret hospital-ca -o jsonpath='{.data.tls\.crt}' | base64 -d > cluster-ca.pem
security add-trusted-cert -p ssl -r trustRoot -k ~/Library/Keychains/login.keychain-db cluster-ca.pem
```

**5. Create the Secrets and run the check.**

```bash
bash scripts/create_secrets.sh
bash scripts/verify_phase2.sh
```

`scripts/test_netpol.sh` (also run by the check) proves that a deny policy really blocks
traffic. `docs/testing-guide.md` lists what the check covers and how to test each part by hand.

**To delete the cluster** run `kind delete cluster --name hospital-iam`. A new cluster gets a
new certificate authority, so remove the old trust with `security remove-trusted-cert
cluster-ca.pem` and repeat step 4.

## Deploying PostgreSQL and Keycloak (Phase 3, branch `part2`)

Prerequisites: the cluster foundation from the previous section (verified with
`scripts/verify_phase2.sh`), and the image tag in `versions.env` as `KEYCLOAK_LOCAL_IMAGE`
(`hospital-iam-keycloak:0.7.0` when this phase was built, `0.8.0` after Phase 5, `0.8.1` after Phase 6). Run every command from the repository root, with
`. scripts/k8s_env.sh` loaded in each terminal. The Phase 1 containers (`pg`, `keycloak`,
`app`) are best stopped first, because they use memory that the cluster's Keycloak needs.

**1. Register the sample-application clients for HTTPS, build the image and load it** into
the cluster node. The realm file is baked into the image, so this produces the tag named by
`KEYCLOAK_LOCAL_IMAGE`.

```bash
python3 keycloak/scripts/seed_clients.py keycloak/realm/hospital-realm.json --base-url https://apps.hospital.test
docker build -t "$KEYCLOAK_LOCAL_IMAGE" ./keycloak
kind load docker-image "$KEYCLOAK_LOCAL_IMAGE" --name "$KIND_CLUSTER_NAME"
```

If Docker's image store makes `kind load docker-image` fail, save the image and load the
archive instead:

```bash
docker save --platform linux/arm64 -o /tmp/kc.tar "$KEYCLOAK_LOCAL_IMAGE"
kind load image-archive /tmp/kc.tar --name "$KIND_CLUSTER_NAME" && rm /tmp/kc.tar
```

**2. Deploy PostgreSQL** and prove that it keeps its data when its pod is deleted.

```bash
k apply -f k8s/base/postgres.yaml
k -n hospital-iam rollout status statefulset/postgres --timeout=240s
bash scripts/test_restart_persistence.sh postgres
```

**3. Deploy Keycloak.** The first start creates the schema and imports the realm, which can
take one to three minutes.

```bash
k apply -f k8s/base/keycloak.yaml
k -n hospital-iam rollout status deployment/keycloak --timeout=420s
```

This is the command as it was at Phase 3. On the final branch the file also mounts the password blocklist
ConfigMap of Phase 6, whose final name (with a hash) only kustomize writes, and starts with an init container
that waits for PostgreSQL. Applied on its own, the file leaves the pod at `Init:0/1` with the event
`configmap "keycloak-password-blocklist" not found`; apply it with the rest of the base
(`k apply -k k8s/base`, as in "Rebuilding the whole system from a clean checkout").

**4. Reach Keycloak without the proxy** through a port-forward, kept open in a second terminal
(the admin API on port 18080, the health endpoints on 19000). A port-forward is bound to one
pod and has to be started again whenever the pod is replaced.

```bash
k -n hospital-iam port-forward deploy/keycloak 18080:8080 19000:9000
```

**5. Load the fictional users, then run the checks.**

```bash
set -a; . ./.env; set +a
KEYCLOAK_URL=http://localhost:18080 python3 keycloak/demo/load_demo_users.py
bash scripts/test_restart_persistence.sh keycloak
bash scripts/verify_phase3.sh
```

With `KC_HOSTNAME_ADMIN` set, the admin console is served at
`https://iam-admin.hospital.test`, which the proxy of the next section provides; until the
proxy is deployed, the admin REST API through the port-forward is the administrative path. The realm is imported only when it does not exist, so
changing `keycloak/realm/hospital-realm.json` and redeploying does not change a running
realm; `docs/build-process.md` (Part 2, Phase 3, decision 8) describes how changes reach a
live realm. `docs/testing-guide.md` lists what `verify_phase3.sh` covers and how to test each
part by hand.

## Deploying the application, proxy and network policies (Phase 4, branch `part2`)

Prerequisites: PostgreSQL and Keycloak running with the demo users loaded (previous section,
verified with `scripts/verify_phase3.sh`); the image `hospital-iam-app:0.6.0` built (see
"Running the Phase 1 images"); the three public hostnames in `/etc/hosts`; and the local CA
exported to `cluster-ca.pem` in the repository root and trusted by the browser (see "Building
the cluster foundation"). Run every command from the repository root, with
`. scripts/k8s_env.sh` loaded in each terminal.

**1. Load the application image into the cluster node.**

```bash
kind load docker-image hospital-iam-app:0.6.0 --name "$KIND_CLUSTER_NAME"
docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images | grep hospital-iam-app
```

If Docker's image store makes `kind load docker-image` fail, use `docker save --platform
linux/arm64 -o /tmp/app.tar hospital-iam-app:0.6.0` and `kind load image-archive
/tmp/app.tar --name "$KIND_CLUSTER_NAME"` instead.

**2. Deploy the application and the proxy.** The network policies are applied afterwards, so
that a failure has one possible cause.

```bash
k apply -f k8s/base/app.yaml -f k8s/base/nginx.yaml
k -n hospital-iam rollout status deploy/sample-app deploy/nginx --timeout=180s
```

**3. Point the master realm at the admin name.** The master realm is created by Keycloak, not
by the realm file; this sets its Frontend URL so that the admin console's sign-in works on
`iam-admin.hospital.test` while the public name refuses `/realms/master`. It needs a
port-forward kept open in a second terminal, and it can be run again safely.

```bash
k -n hospital-iam port-forward deploy/keycloak 18080:8080
```

```bash
KEYCLOAK_URL=http://localhost:18080 python3 scripts/set_admin_frontend_url.py
```

**4. Apply the network policies and test the isolation.**

```bash
k apply -f k8s/base/networkpolicies.yaml
bash scripts/test_isolation.sh
```

**5. Test sign-in, role enforcement, the admin console and the revocation window.**

```bash
python3 scripts/test_sso.py grid
python3 scripts/test_sso.py admin
python3 scripts/test_sso.py revocation
bash scripts/verify_phase4.sh
```

The applications are then at `https://apps.hospital.test/` (the EHR, wiki and dashboard under
`/ehr`, `/wiki` and `/dashboard`), Keycloak's sign-in pages under `https://iam.hospital.test`, and
the administration console at `https://iam-admin.hospital.test/`, which answers only the
addresses in the ConfigMap `nginx-admin-allow` (in `k8s/base/nginx.yaml`). Plain HTTP on port 80
redirects to HTTPS. The `/admin/` path and the master realm answer 404 on the public name.
`docs/build-process.md` (Part 2, Phase 4) gives the reasoning behind each setting and the
measured results, including how long a disabled account keeps its access in an application
that is already signed in. `docs/testing-guide.md` lists what each script covers and how to try
each part by hand.

## Backup, restore and upgrade (Phase 5, branch `part2`)

Prerequisites: the cluster of the previous sections, running and verified with
`scripts/verify_phase4.sh`, and Docker running (the backup key pair is made inside the pinned
PostgreSQL image). Run every command from the repository root, with `. scripts/k8s_env.sh` loaded
in each terminal.

**1. Create the key pair and give the cluster the public key.** The private key is written to
`~/.hospital-iam-backup/backup-private.key` (mode 600) and never enters the cluster; keep a copy
of it somewhere other than this computer.

```bash
bash scripts/backup_keygen.sh
```

**2. Deploy the backup CronJob and its network rule.** It takes an encrypted dump of the
identity database every night at 02:30 UTC and keeps the newest seven on a volume of its own.

```bash
k apply -k k8s/base
k -n hospital-iam get cronjob postgres-backup
```

**3. Take a backup, copy it to this computer and check the setup.**

```bash
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh --list
bash scripts/backup_fetch.sh
bash scripts/verify_phase5.sh
```

**4. Run the restore drill.** It enrolls an authenticator for a test user, takes a backup,
creates a second user, restores into a new database server and checks that the authenticator
still works and the second user is gone. The file name in the restore command is the one that
`backup_fetch.sh` printed in the previous command.

```bash
python3 scripts/test_restore.py prepare
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
python3 scripts/test_restore.py after-backup
bash scripts/restore_db.sh backups/keycloak-20261212T142544Z.dump.gpg --rebuild-volume
python3 scripts/test_restore.py verify
```

**5. Upgrade Keycloak.** Take and copy a backup first, then change the pins, build, deploy and
check. The example is the minor upgrade to 26.8.2; the patch upgrade to 26.7.5 uses the same
commands with `26.7.5 0.7.1`.

```bash
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
bash scripts/set_keycloak_version.sh 26.8.2 0.8.0
bash scripts/build_keycloak_image.sh
k apply -k k8s/base
k -n hospital-iam rollout status deploy/keycloak --timeout=600s
bash scripts/verify_phase5.sh
python3 scripts/test_restore.py verify
```

**6. Roll back an upgrade.** A rollback is a restore of the backup taken before the upgrade, with
the old image: once a newer Keycloak has migrated the database, the old one cannot be assumed to
run against it.

```bash
bash scripts/set_keycloak_version.sh 26.7.5 0.7.1
bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg
```

**7. Remove the drill's test users** when the drill and the upgrades are done:

```bash
python3 scripts/test_restore.py cleanup
```

Since this phase, `keycloak/Dockerfile` builds on the version pinned in `versions.env`
(`ARG KEYCLOAK_IMAGE`, whose default equals the pin). The earlier sections describe images built on
Keycloak 26.7.4; to build that base again, pass it as a build argument:
`docker build --build-arg KEYCLOAK_IMAGE=quay.io/keycloak/keycloak:26.7.4@sha256:82a77884f3af238beab1e7afd63b5f530e1b5c0590bd7aa60b40a40463e29b2c -t hospital-iam-keycloak:0.7.0 ./keycloak`.

`docs/backup-restore.md` covers what is backed up, who can read it, the restore commands with
their expected output, the measured recovery point and time, and where each item that is not in
the database is recovered from. `docs/upgrade.md` covers the version policy, the pre-flight
checklist, the procedure, the rollback and the review of the release notes.
`docs/build-process.md` (Part 2, Phase 5) gives the reasoning and the measured results of the
rehearsals, and `docs/testing-guide.md` lists what each script covers.

## Audit logging and hardening (Phase 6, branch `part2`)

Prerequisites: the cluster of the previous sections, running and verified with
`scripts/verify_phase5.sh`, the demo users loaded, and Docker running (the image scan runs in a
container). Run every command from the repository root, with `. scripts/k8s_env.sh` loaded in
each terminal. `.env` needs one more variable, `KC_AUTOMATION_CLIENT_SECRET`: at least 32
characters of letters and digits (for example `openssl rand -hex 24`).

**1. Deploy the logging, the export and the roles.** The Keycloak log becomes JSON, the proxy log
gains a request id, a CronJob exports every pod's log once an hour, and the Kubernetes roles and
the password blocklist are created. The proxy reads its configuration only at start, so it is
restarted.

```bash
bash scripts/build_keycloak_image.sh
k apply -k k8s/base
k -n hospital-iam rollout status deploy/keycloak --timeout=600s
k -n hospital-iam rollout restart deploy/nginx
bash scripts/audit_export_now.sh
```

**2. Replace the bootstrap administrator.** `create` makes two named administrators
(`ivy.it.admin` and `sam.it.admin`, each with a temporary password and a required authenticator
enrollment), a sealed break-glass account and the `iam-automation` client, and writes the
passwords to `~/.hospital-iam-admin/` (mode 700, files mode 600; nothing is printed). Each named
administrator signs in once at `https://iam-admin.hospital.test` to set a new password and enroll an
authenticator before `retire-bootstrap` will delete the bootstrap account.

```bash
set -a; . ./.env; set +a
python3 scripts/admin_setup.py create
python3 scripts/admin_setup.py status
python3 scripts/admin_setup.py drill-break-glass
python3 scripts/admin_setup.py retire-bootstrap
```

When the bootstrap account is gone, delete `KC_BOOTSTRAP_ADMIN_USERNAME` and
`KC_BOOTSTRAP_ADMIN_PASSWORD` from `.env` and the Secret `keycloak-admin` from the cluster
(`k -n hospital-iam delete secret keycloak-admin`); the Keycloak Deployment refers to that Secret
as optional.

**3. Apply the audit and hardening settings to the live realm.** Event retention (90 days of
sign-in events, 365 days of administrator events), the password blocklist, and the removal of
`offline_access`. The realm file is imported only into an empty database, so a script applies the
same values to an existing installation.

```bash
python3 scripts/apply_realm_settings.py
python3 scripts/apply_realm_settings.py --check
python3 scripts/apply_realm_settings.py --file keycloak/realm/hospital-realm.json
```

**4. Check that the five audited actions are logged and that nothing secret is.**

```bash
python3 scripts/test_audit.py
bash scripts/check_logs_clean.sh
```

**5. Ask who disabled a user.** Disable and enable a test account in the administration console as
a named administrator, export, copy the archive, and ask:

```bash
bash scripts/audit_export_now.sh
bash scripts/audit_fetch.sh --list
bash scripts/audit_fetch.sh
python3 scripts/audit_query.py who-disabled no.group --archive audit-archive
```

**6. Prove the Kubernetes roles.**

```bash
bash scripts/test_rbac.sh
```

**7. Scan the images.** The scanner is pinned by digest first. A fixable finding in something this
repository controls is fixed (the nginx version, the application's dependencies); the rest are
recorded in `docs/image-security.md`.

```bash
bash scripts/pin_image.sh TRIVY_IMAGE aquasec/trivy:0.69.3
bash scripts/scan_images.sh
bash scripts/pin_image.sh NGINX_IMAGE nginx/nginx-unprivileged:1.30.7-alpine
python3 scripts/sync_image_pins.py
bash scripts/build_app_image.sh
k apply -k k8s/base
k -n hospital-iam rollout status deploy/sample-app --timeout=300s
k -n hospital-iam rollout status deploy/nginx --timeout=300s
bash scripts/scan_images.sh
```

**8. Check the whole phase and that sign-in still works.**

```bash
python3 scripts/test_sso.py grid
python3 scripts/test_sso.py admin
bash scripts/verify_phase6.sh
```

Run `bash scripts/audit_export_now.sh` before anything that replaces a pod (an upgrade, a restore,
a restart): a pod's log is lost with the pod, and the hourly export cannot have copied what was
written since its last run.

`docs/audit-logging.md` covers what is recorded, the retention periods and their reasoning, how the
logs are collected, and how to answer an audit question. `docs/image-security.md` covers the scan
results, the findings that were fixed and the reasons for those that remain, and the rebuild
policy. `docs/role-matrix.md` also holds the matrix for the Kubernetes roles and the
administrator accounts. `docs/build-process.md` (Part 2, Phase 6) gives the reasoning and the
measured results, and `docs/testing-guide.md` lists what each script covers.

## Runbooks, access review and routine checks (Phase 7, branch `part2`)

Prerequisites: the cluster of the previous sections, running and verified with
`scripts/verify_phase6.sh`, the demo users loaded, and `KC_AUTOMATION_CLIENT_SECRET` in `.env`.
Run every command from the repository root, with `. scripts/k8s_env.sh` loaded in each terminal.
This phase adds no workload to the cluster; it adds procedures, and the scripts those procedures
use. The scripts only read, except `admin_setup.py rotate-break-glass`, which changes the break-glass
account's credentials.

| Runbook | When it is used | Main steps |
|---|---|---|
| `docs/runbooks/onboarding.md` | A new member of staff needs access | Ticket and approval by the group's owner, create the account in the hospital realm, join one department group, check with `user_status.py`, hand over a temporary password, first sign-in (authenticator, new password), check access, find the events in the audit log |
| `docs/runbooks/offboarding.md` | Someone leaves, or changes department | Disable, end all sessions, leave the group, replace the password, check, show that sign-in is refused; the urgent path restarts the applications; a role change is a group change; a disabled account is kept 365 days |
| `docs/runbooks/mfa-reset.md` | A user lost or replaced their authenticator device | A written identity check first, delete the authenticator, end sessions, check, the user enrols a new one |
| `docs/runbooks/break-glass.md` | Neither named administrator can sign in and a change cannot wait; the identity system is down | Authorised use with a witness, detection, rotation of the credentials afterwards, the order of recovery when Keycloak is down |
| `docs/runbooks/access-review.md` | Every quarter | `access_review.py` export, a decision on each finding, department owners confirm their groups, administrators reviewed, hand-over |
| `docs/runbooks/routine-checks.md` | Every working day, and on Mondays | `routine_checks.py daily` and `weekly`, and the audit-log review |

Each runbook ends with a rehearsal record: who performed it, when, how long it took, and what was
corrected afterwards.

**1. Check the runbooks, the role matrix and the scripts.**

```bash
bash scripts/verify_phase7.sh
```

**2. Read one user's state, with expectations.** The runbooks end each change with this call.

```bash
python3 scripts/user_status.py no.group --expect enabled,no-groups,no-role
```

**3. Ask the audit questions the runbooks use.**

```bash
python3 scripts/audit_query.py admin-actions 1
python3 scripts/audit_query.py signins ivy.it.admin --realm master
python3 scripts/audit_query.py breakglass
```

**4. Run the access review and the daily and weekly checks.**

```bash
python3 scripts/access_review.py
python3 scripts/routine_checks.py daily
python3 scripts/routine_checks.py weekly
```

The review writes `users.csv`, `groups.csv`, `administrators.csv` and `findings.txt` to a folder
named by date and time under `access-review/` (mode 700, files mode 600, git-ignored), and accepts
`--roster FILE` to compare the accounts with a list of employees. The daily check reports the pods
and workloads, the age of the last backup and of the last audit export, failed sign-ins, any use
of the break-glass account, and the administrator events by actor; the weekly check adds
certificate expiry, volume use, the projected size of the audit archive and the age of the last
image scan. Nothing runs these on a schedule; a person runs them.

The cluster runs on a workstation. When the workstation is asleep or Docker is stopped at 02:30 UTC
(the backup) or at minute 7 of an hour (the audit export), the run still happens on waking if that is
within 12 hours (backup) or 3 hours (export) of its time, and is skipped after that. The daily check reports the age of the newest backup and export, and
`bash scripts/backup_now.sh` and `bash scripts/audit_export_now.sh` take them by hand (`docs/backup-restore.md`, section 2).

`docs/role-matrix.md` is complete: the access of each of the six roles to each of the thirteen pages
(78 cells, each with its reason, 28 allowed and 50 denied), the matrix for operating the platform,
and the Kubernetes roles. `docs/build-process.md` (Part 2, Phase 7) gives the decisions, the measured
times of each rehearsal and the defects the rehearsals found, and `docs/testing-guide.md` lists
what each script covers.

## Rebuilding the whole system from a clean checkout

This section builds the complete Part 2 system from nothing but a checkout, in the order that
worked when the system was rebuilt from scratch (`docs/build-process.md`, Part 2, Phase 8, which also
records the time it took and the gaps the rebuild found). The phase sections above give the reasons and
the measured results of each step; this is the shortest path through them. Run every command from the
repository root of the checkout. In every new terminal run `. scripts/k8s_env.sh` after step 1: it loads
`versions.env` and `.env` and defines `k`, a shortcut for `kubectl --context kind-hospital-iam`.

**Prerequisites.** A macOS workstation (the trust step uses the `security` command) with Docker running
and at least 6 GB of memory given to it (`MIN_DOCKER_MEMORY_GB` in `versions.env`), `kind` v0.33.0,
`kubectl` 1.36, Python 3.9 or newer, OpenSSL and Git; ports 443 and 80 free; and the three names in
`/etc/hosts`:

```bash
echo "127.0.0.1 iam.hospital.test apps.hospital.test iam-admin.hospital.test" | sudo tee -a /etc/hosts
```

**1. Check out the release and create `.env`.** `REPOSITORY` is the clone address or the local path of this
repository. The Python command gives every empty variable in `.env` a random value of 32 letters and
digits (the bootstrap administrator's name is `bootstrap` and six lower-case letters), which meets every
rule in "Secrets".

```bash
git clone REPOSITORY hospital-iam-clean
cd hospital-iam-clean
git checkout part2-complete
cp .env.example .env
python3 - <<'PYEOF'
import re, secrets, string
alnum = string.ascii_letters + string.digits
out = []
for line in open(".env").read().splitlines():
    m = re.match(r"^([A-Z][A-Z0-9_]*)=$", line)
    if m:
        name = m.group(1)
        if name == "KC_BOOTSTRAP_ADMIN_USERNAME":
            value = "bootstrap" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(6))
        else:
            value = "".join(secrets.choice(alnum) for _ in range(32))
        line = name + "=" + value
    out.append(line)
open(".env", "w").write("\n".join(out) + "\n")
PYEOF
chmod 600 .env
grep -c '=$' .env
. scripts/k8s_env.sh
bash scripts/preflight.sh
```

`grep` prints `0` when no variable is empty, and the preflight ends with `0 failure(s), 0 warning(s)`.
The two `KC_BOOTSTRAP_ADMIN_` variables are needed until step 8. The backup key pair and the
administrators' files are written to `~/.hospital-iam-backup` and `~/.hospital-iam-admin`; on a computer
that already holds an installation's files, those two folders are moved aside before step 4, which is what
was done for the rebuild.

**2. Create the cluster, the network plugin and certificate manager** (the commands of "Building the cluster
foundation", steps 1 to 3, with only the namespace and the certificates applied now):

```bash
kind create cluster --config k8s/cluster/kind-config.yaml
BASE="https://raw.githubusercontent.com/projectcalico/calico/${CALICO_VERSION}/manifests"
k create -f "$BASE/v3_projectcalico_org.yaml"
k create -f "$BASE/tigera-operator.yaml"
k create -f "$BASE/custom-resources.yaml"
k apply -f k8s/base/namespace.yaml
k apply -f "https://github.com/cert-manager/cert-manager/releases/download/${CERT_MANAGER_VERSION}/cert-manager.yaml"
k -n cert-manager wait --for=condition=Available deployment --all --timeout=240s
k apply -f k8s/base/pki.yaml
k -n hospital-iam wait --for=condition=Ready certificate/hospital-ca certificate/hospital-tls --timeout=120s
k get tigerastatus
```

`k get tigerastatus` prints `No resources found` for the first seconds after Calico is created; run it again
until every row shows `True` under `AVAILABLE`.

**3. Trust the local authority, then create the Secrets.**

```bash
k -n hospital-iam get secret hospital-ca -o jsonpath='{.data.tls\.crt}' | base64 -d > cluster-ca.pem
security add-trusted-cert -p ssl -r trustRoot -k ~/Library/Keychains/login.keychain-db cluster-ca.pem
bash scripts/create_secrets.sh
bash scripts/verify_phase2.sh | tail -6
```

`security` prints nothing when it succeeds. `create_secrets.sh` reports six Secrets: `keycloak-admin`,
`keycloak-db`, `postgres-superuser`, `client-secrets`, `app-session` and `demo-users`, and
`verify_phase2.sh` ends with `0 failure(s), 0 warning(s)`.

**4. Build the images and make the backup key.** The first two commands load the images into the cluster
node; `backup_keygen.sh` gives the cluster the public half of the backup key and writes the private half to
`~/.hospital-iam-backup/`.

```bash
bash scripts/build_keycloak_image.sh
bash scripts/build_app_image.sh
bash scripts/backup_keygen.sh
```

**5. Deploy everything and wait.** The network policies are part of the same apply. Keycloak's pod starts
with an init container, `wait-for-postgres`, so Keycloak starts once, after the database accepts
connections, and shows `RESTARTS 0`.

```bash
k apply -k k8s/base
k -n hospital-iam rollout status statefulset/postgres --timeout=300s
k -n hospital-iam rollout status deploy/keycloak --timeout=600s
k -n hospital-iam rollout status deploy/sample-app deploy/nginx --timeout=300s
k -n hospital-iam get pods
```

**6. Load the fictional users and point the master realm at the administration name.** Both scripts use the
bootstrap administrator, so the automation client's secret is left empty for these two commands. The
port-forward is closed at the end; the `curl` prints `200` when Keycloak answers through it.

```bash
set -a; . ./.env; set +a
kubectl --context kind-hospital-iam -n hospital-iam port-forward deploy/keycloak 18080:8080 >/dev/null 2>&1 &
PF=$!
sleep 5
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:18080/realms/master
KC_AUTOMATION_CLIENT_SECRET= KEYCLOAK_URL=http://localhost:18080 python3 keycloak/demo/load_demo_users.py
KC_AUTOMATION_CLIENT_SECRET= KEYCLOAK_URL=http://localhost:18080 python3 scripts/set_admin_frontend_url.py
kill $PF
```

**7. Take the first backup and copy it to this computer.**

```bash
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
```

**8. Replace the bootstrap administrator** ("Audit logging and hardening", step 2). `create` makes the two
named administrators, the break-glass account and the `iam-automation` client. Until the two named
administrators have signed in, `status` reports them as not enrolled and `retire-bootstrap` refuses to run;
both are expected.

```bash
python3 scripts/admin_setup.py create
python3 scripts/admin_setup.py status
python3 scripts/admin_setup.py drill-break-glass
```

Each named administrator (`ivy.it.admin` and `sam.it.admin`) then signs in once at
`https://iam-admin.hospital.test/` with the temporary password in `~/.hospital-iam-admin/initial-passwords.txt`,
sets a new password (14 or more characters, not the username, not one of the last five, not in the blocklist)
and enrols an authenticator. The second person uses a private window. When both have done so:

```bash
python3 scripts/admin_setup.py status
python3 scripts/admin_setup.py retire-bootstrap
sed -i '' '/^KC_BOOTSTRAP_ADMIN_/d' .env
k -n hospital-iam delete secret keycloak-admin
unset KC_BOOTSTRAP_ADMIN_USERNAME KC_BOOTSTRAP_ADMIN_PASSWORD
```

`retire-bootstrap` signs in once more as the bootstrap administrator to delete it, so it runs before the two
variables are removed from `.env`. From here the scripts sign in with the automation client.

**9. Apply the audit settings and run the checks.** The three `test_sso.py` runs prove sign-in, role
enforcement over HTTPS, the administration console and the revocation window (the last takes about five
minutes); the rest are the phase checks.

```bash
python3 scripts/apply_realm_settings.py
python3 scripts/apply_realm_settings.py --check
bash scripts/test_isolation.sh
python3 scripts/test_sso.py grid
python3 scripts/test_sso.py admin
bash scripts/test_rbac.sh
python3 scripts/test_sso.py revocation
bash scripts/audit_export_now.sh
python3 scripts/test_audit.py
bash scripts/check_logs_clean.sh
for n in 2 3 4 5 6 7; do echo "== phase $n"; bash scripts/verify_phase$n.sh 2>&1 | grep -E "^\[(FAIL|WARN)\]|failure\(s\)"; done
```

**10. Rehearse the restore** ("Backup, restore and upgrade", step 4), using the newest file in `backups/`:

```bash
python3 scripts/test_restore.py prepare
bash scripts/backup_now.sh
bash scripts/backup_fetch.sh
python3 scripts/test_restore.py after-backup
BACKUP=$(ls -t backups/keycloak-*.dump.gpg | head -1)
bash scripts/restore_db.sh "$BACKUP" --rebuild-volume --yes
python3 scripts/test_restore.py verify
python3 scripts/test_restore.py cleanup
```

**Expected results.**

| Command | Result |
|---|---|
| `scripts/preflight.sh` | `0 failure(s), 0 warning(s)` |
| `scripts/test_isolation.sh` | `16 passed, 0 failed` |
| `test_sso.py grid`, `admin`, `revocation` | `20 passed`, `6 passed`, `4 passed`, each with `0 failed`; in the revocation case the EHR serves the disabled user for about 300 seconds (296 on the rebuilt cluster) and refuses after about 301 |
| `scripts/test_rbac.sh` | `Every answer matches the expectation.` (49 cases) |
| `scripts/test_audit.py` | `15 passed, 0 failed` |
| `scripts/check_logs_clean.sh` | `11 passed, 0 failed` |
| `verify_phase2.sh` to `verify_phase5.sh` | `0 failure(s), 0 warning(s)` |
| `verify_phase6.sh` | `0 failure(s), 1 warning(s)`: the two CRITICAL findings in the PostgreSQL image, accepted with reasons in `docs/image-security.md` |
| `verify_phase7.sh` | `0 failure(s), 1 warning(s)`: a break-glass sign-in in the last 24 hours, made by `drill-break-glass` in step 8; it clears a day later |
| `restore_db.sh` | `Keycloak is ready.` with the elapsed-times table; `test_restore.py verify` ends `5 passed, 0 failed` |

The commands that were run, the time the rebuild took and the gaps it found are in
`docs/build-process.md` (Part 2, Phase 8). `docs/testing-guide.md` (Part 2, Phase 8) lists what to check
when a step does not give the result above.

## Part 2 workstation checks

Two scripts check the workstation and the realm. Both are run from the repository root.

```bash
bash scripts/preflight.sh
```

Read-only. Checks the Git branch and tag, that `.env` is git-ignored, the realm
values against `versions.env`, the installed tools (Python, OpenSSL, Docker,
kubectl, kind), Docker's memory, that `iam.hospital.test`, `apps.hospital.test`
and `iam-admin.hospital.test` resolve to `127.0.0.1` (add them to `/etc/hosts`),
and that host ports 443 and 80 are free or are published by the cluster's own node
container. It exits with an error if a check fails.

```bash
set -a; . ./.env; set +a
bash scripts/verify_realm.sh
```

With the Keycloak container from the quick start running, signs in as the admin
and prints the realm's session and password settings as the server reports them.
If the sign-in is refused, the script prints Keycloak's reason.

The cluster has its own checks, `bash scripts/verify_phase2.sh` for the foundation,
`bash scripts/verify_phase3.sh` for PostgreSQL and Keycloak, `bash scripts/verify_phase4.sh`
for the application, the proxy and the network policies, and `bash scripts/verify_phase5.sh`
for the backups and the Keycloak version, `bash scripts/verify_phase6.sh` for the audit logging,
the administrator accounts, the Kubernetes roles and the image scan, and `bash scripts/verify_phase7.sh`
for the runbooks, the role matrix and the scripts the runbooks use, described under "Building the
cluster foundation", "Deploying PostgreSQL and Keycloak", "Deploying the application, proxy and
network policies", "Backup, restore and upgrade", "Audit logging and hardening" and "Runbooks, access
review and routine checks".

## Testing

`docs/testing-guide.md` is a step-by-step walkthrough for trying out the system as
run in "Running the Phase 1 images": the accounts to use, what to look at in the admin
console, and ten short tests with expected results. It ends with sections on checking the
cluster foundation, the PostgreSQL and Keycloak deployment, the application, proxy and
network policies, the backups, the restore drill and the Keycloak upgrade, the audit
logging and hardening, and the runbooks, access review and routine checks. The HTTPS
hostnames used on the cluster, and how they relate to the `localhost` addresses of the first ten
tests, are described in its section "Running the manual tests on the cluster (HTTPS names)".

## Hospital realm

Access is granted through groups, and each group carries one realm role.

| Group | Role |
|---|---|
| Nursing | `nurse` |
| Medicine | `physician` |
| Front Desk | `scheduler` |
| Analytics | `report-analyst` |
| Compliance | `compliance-auditor` |
| IT | `it-admin` |

`keycloak/scripts/seed_group_roles.py` writes the group-to-role mappings into the
realm file. The realm file holds no users. The nine fictional users, including one
with no group and one disabled account for testing, are listed without passwords in
`keycloak/demo/demo_users.json` and are created in a running Keycloak by
`keycloak/demo/load_demo_users.py`. That script sets every user's password from
`DEMO_USER_PASSWORD` in `.env` and marks it temporary, so no shared password is stored
in the repository or in an image. The access each role has, and how the sample
applications enforce it, is in `docs/role-matrix.md`.

## Security configuration

| Control | Setting |
|---|---|
| Password policy | Minimum 14 characters; not username or email; last 5 passwords remembered; a generated blocklist of 2242 predictable passwords of 14 or more characters |
| Multi-factor authentication | TOTP required for every hospital user; users without a device must enroll at login |
| Brute-force protection | Temporary lockout after 5 failed logins |
| Sessions | 15-minute idle timeout, 12-hour maximum; 5-minute access tokens |
| Single sign-on | OpenID Connect authorization code flow with PKCE; one confidential client per application |
| Authorization | Roles granted through groups only; enforced server-side by each application |
| Client secrets | Supplied from the environment at startup; never stored in the repository |
| Audit logging | User and administrator events in both realms, saved (90 and 365 days) and written to the server log as JSON, including successful sign-ins; every pod's log exported hourly to an archive kept six years, with a SHA-256 per file (`docs/audit-logging.md`) |
| Demo users | Not in the realm file or any image; created at load time with a temporary password taken from the environment |
| Network policy | Calico enforces NetworkPolicy; a deny policy is proven to block traffic by `scripts/test_netpol.sh` |
| Pod Security | Namespace `hospital-iam` enforces `baseline` and warns and audits at `restricted`, pinned to Kubernetes 1.36 |
| TLS certificates | A local CA (fictional) signs one server certificate for the three public hostnames; cert-manager renews it automatically |
| Cluster Secrets | One Secret per consumer, created from `.env`; values are validated and never printed or committed |
| Database account | Keycloak connects as its own role, which is not a superuser and owns only the `keycloak` database; the superuser password is used by no other workload |
| Workload privileges | PostgreSQL, Keycloak, the sample application and nginx run as non-root users with all capabilities dropped and no Kubernetes API token, and meet the `restricted` Pod Security level; the application and nginx also have read-only root filesystems |
| Identity data | Kept on a persistent volume that survives pod restarts; a restart test proves it for both workloads |
| Management port | Keycloak's health and metrics port (9000) is not in the Service, no network policy opens it, and it is reachable only by the kubelet's probes and an explicit port-forward |
| Transport security | All three names are served over HTTPS (TLS 1.2 and 1.3, ECDHE with AEAD ciphers, one `Strict-Transport-Security` header); plain HTTP only redirects, and an unknown TLS name is refused at the handshake |
| Entry point | nginx is the only exposed workload (NodePort, published on the workstation's loopback ports 443 and 80); every other Service is a ClusterIP |
| Network isolation | Default-deny ingress plus one allow policy per path (nginx to the application and Keycloak, the application to Keycloak, Keycloak to PostgreSQL); proven by `scripts/test_isolation.sh`, which also shows that a pod with no rule reaches nothing but nginx |
| Administration | The admin console, the admin API and the master realm exist only on `iam-admin.hospital.test`, restricted to an address allow-list; the public name answers 404 for them |
| Administrator accounts | Two named administrators with mandatory TOTP and one sealed break-glass account; the scripts use a service-account client limited to the hospital realm; the bootstrap administrator and its Secret are deleted |
| Request log | The proxy and application logs record the path but never the query string, so authorization codes and ID tokens are not logged, and carry a request id that follows one request from the proxy to the application; `scripts/check_logs_clean.sh` searches every pod's log for tokens, codes, passwords, cookies and secret values |
| Offline tokens | `offline_access` is removed from the three applications and from the realm's default scopes, so no token outlives the session limits |
| Kubernetes roles | A read-only `iam-viewer` and a `iam-operator` that may also restart workloads and run Jobs, neither able to read Secrets or open a shell in a pod; proven by 49 `kubectl auth can-i` checks (`docs/role-matrix.md`) |
| Image scanning | Trivy 0.69.3 (pinned by digest) scans all five images; fixable findings in what the repository controls were fixed and the rest are recorded with reasons (`docs/image-security.md`) |
| Operations | Six runbooks for onboarding, offboarding and role change, authenticator reset, the break-glass account, the quarterly access review and daily and weekly checks, each performed on the cluster and timed (`docs/runbooks/`); `scripts/user_status.py`, `access_review.py` and `routine_checks.py` read the state and report what needs a decision |
| Start order | The Keycloak pod has an init container that waits until PostgreSQL accepts connections, so a first start of the whole system does not begin with a crash and a restart; proven by stopping PostgreSQL, restarting Keycloak and bringing the database back (`docs/build-process.md`, Part 2, Phase 8) |
| Revocation | Disabling an account stops new sign-ins at once; an application session already open lasts up to the 5-minute token lifespan (measured at 302 seconds, and at 301 on the cluster rebuilt in Phase 8) unless the application is restarted (measured at 4 seconds) |

Details and reasoning are in `docs/build-process.md`.

## Secrets

Real credentials live only in a local `.env` file, which is git-ignored.

Keep every password in `.env` to letters and digits, and make it long (20
characters or more). The shell command `. ./.env` and `docker --env-file` read
special characters differently, so a password containing `$`, `!`, `#`, `&`,
quotes, or similar can work in one place and be rejected in the other.
`.env.example` also lists four Part 2 variables: `DEMO_USER_PASSWORD` (the temporary
password the loader gives every demo user, at least 14 characters), `KEYCLOAK_DB_PASSWORD`
(the database password used by PostgreSQL and Keycloak), `POSTGRES_PASSWORD`
(the PostgreSQL superuser password), and `KC_AUTOMATION_CLIENT_SECRET` (the secret of the
`iam-automation` client that the scripts sign in with, at least 32 characters; it stays in `.env`
and is not copied into the cluster). The two `KC_BOOTSTRAP_ADMIN_` variables are needed only for the
first start of a new installation and for `scripts/admin_setup.py create` and `retire-bootstrap`;
they can be removed from `.env` once the bootstrap administrator is retired.

In the cluster, `scripts/create_secrets.sh` turns the `.env` variables into Secrets in the
`hospital-iam` namespace, one per consumer: `keycloak-db`, `postgres-superuser`, `client-secrets`,
`app-session` and `demo-users`, and `keycloak-admin` only while the two bootstrap variables are in
`.env` (Phase 6 deletes it).
It refuses to create anything if a value is empty or contains a character other than
letters, digits, `.`, `_` or `-`, and it never prints a value. Kubernetes Secrets are
base64-encoded, not encrypted; see the limitations in `docs/build-process.md`.

The database backups are encrypted to a key pair made by `scripts/backup_keygen.sh`. The private
key stays in `~/.hospital-iam-backup/` (override with `BACKUP_KEY_DIR`), outside the repository
and outside the cluster; only the public key is in the cluster, as the Secret
`backup-gpg-public`. The backup copies in `backups/` are encrypted and git-ignored.

The administrators' temporary passwords and the break-glass credentials written by
`scripts/admin_setup.py` are in `~/.hospital-iam-admin/` (`ADMIN_SECRETS_DIR` overrides it), outside
the repository, in a directory of mode 700 with files of mode 600.
