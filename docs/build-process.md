# Build Process

How the Hospital IAM image and environment were built. This document is
extended as each part of the project is completed, and each phase section records
the state of the project at the end of that phase.

> **Data policy:** everything in this project is fictional. No real person or
> patient data is used anywhere.

> **Structure:** Phases 0 to 5 describe Part 1, a single Keycloak container (Git
> tag `part1-complete`). Part 2, the Kubernetes deployment, starts at the heading
> "Part 2: Kubernetes deployment" near the end of this file, and its phases are
> labelled "Part 2, Phase N".
>
> Part 1 text describes the files as they were at that tag. In particular,
> `seed_users.py` was replaced in Part 2, Phase 1 by `seed_group_roles.py` and the
> demo-user loader.

---

## Phase 0: Workspace and guardrails

### Goal

Establish a clean, reproducible working area and a pinned Keycloak version
before writing any configuration.

### Environment

| Item | Value |
|---|---|
| Date | 2026-10-01 |
| Host OS | macOS 26.5.2 |
| Docker | 29.7.2 |
| Keycloak (pinned) | 26.7.4 |

### Decisions

**1. Base image: official Keycloak image, pinned to an exact tag.**
The image is `quay.io/keycloak/keycloak:26.7.4`. Keycloak publishes its
official container image on Quay.io. The older `jboss/keycloak` image on Docker
Hub is legacy and is not used.

- *Why pinned:* an exact tag makes builds reproducible, and it turns a future
  upgrade into a deliberate, reviewable change to a single line rather than a
  surprise from `latest`.
- *Why 26.7.4:* it was the latest stable release as of 2026-10-01. The tag was
  verified by pulling the image and confirming the version it reports.
- *Admin bootstrap:* Keycloak 26 and later use `KC_BOOTSTRAP_ADMIN_USERNAME`
  and `KC_BOOTSTRAP_ADMIN_PASSWORD` for the initial admin account.

**2. Secrets stay out of Git and out of image layers.**
Real values live in a local `.env` file that is git-ignored. The repository
holds only `.env.example`, which lists the variable names without values, and admin credentials are supplied
at container run time rather than baked into an image.

**3. Fictional data only.**
Names are obviously fake, email addresses use `example.org`, and no real person
or patient data is used anywhere. The rule is stated in the README.

**4. Sample applications are proof-of-concept stand-ins.**
The EHR, wiki, and dashboard are deliberately thin applications with hard-coded
fictional records and no database of their own. They exist to demonstrate OpenID
Connect login, role enforcement, and single sign-on, not to be real clinical
software.

**5. Repository layout.**
Chosen to keep the image definition, the sample applications, and the
documentation in separate, clearly named places.

```
hospital-iam/
  keycloak/        Dockerfile, realm/hospital-realm.json, scripts/seed_users.py
  app/             proof-of-concept sample application(s)
  docs/            build-process.md, role-matrix.md, testing-guide.md
  .env.example     variable names only, no values; real .env is git-ignored
  README.md
```

---

## Phase 1: Custom Keycloak image

### Goal

Build a custom image on top of the pinned official Keycloak base, run it, and
confirm it is healthy. This version runs in development mode, which allows plain
HTTP and an embedded database, and is intended for local development only.

### Dockerfile (`keycloak/Dockerfile`)

```dockerfile
FROM quay.io/keycloak/keycloak:26.7.4

ENV KC_HEALTH_ENABLED=true

CMD ["start-dev"]
```

| Instruction | Purpose |
|---|---|
| `FROM quay.io/keycloak/keycloak:26.7.4` | Starts from the official image at the exact pinned version. |
| `ENV KC_HEALTH_ENABLED=true` | Enables Keycloak's health endpoints. In current releases these are served on the management port (9000), separate from the application port (8080). |
| `CMD ["start-dev"]` | Default argument passed to the base image's Keycloak launcher. Dev mode allows plain HTTP and uses an embedded throwaway database, which suits local development only. |

The base image already defines the entrypoint (Keycloak's launcher script), so
the Dockerfile supplies only the command argument.

### Build and run

Admin credentials are not stored in the image. They are supplied at run time
from a local, git-ignored `.env` file (created from `.env.example`):

```bash
cp .env.example .env        # then give every variable in .env a value

docker build -t hospital-iam-keycloak:0.1.0 ./keycloak

docker run --rm --name iam -p 8080:8080 -p 9000:9000 \
  --env-file .env hospital-iam-keycloak:0.1.0
```

- Port 8080 serves the admin console and realm endpoints.
- Port 9000 serves the management interface (health endpoints).
- `--rm` removes the container on exit. In dev mode all data is discarded with
  it, which is intentional at this stage: configuration is meant to be
  recreated from files in the repository, not from container state.
- Passing credentials with `--env-file` at run time keeps secrets out of the
  image layers.

### Verification

| Check | Command or action | Observed result |
|---|---|---|
| Admin console reachable | Open `http://localhost:8080` | Redirects to the Keycloak admin login page |
| Admin login works | Sign in with the credentials from `.env` | Redirects to `http://localhost:8080/admin/master/console/` |
| Management interface | Open `http://localhost:9000/` | Shows the Keycloak Management Interface listing the `/health` endpoint |
| Readiness | `curl -s http://localhost:9000/health/ready` | `status: UP`, with `Graceful Shutdown` and `Keycloak Initialized` checks both UP |
| OIDC discovery | `curl -s http://localhost:8080/realms/master/.well-known/openid-configuration` | JSON document with issuer `http://localhost:8080/realms/master` and the authorization, token, and introspection endpoints |

The discovery document is the same mechanism the sample applications use later
to learn Keycloak's endpoints, so a valid response here confirms the OpenID
Connect layer is working.

### Limitations of this build

- Dev mode only: plain HTTP, embedded database, not suitable for production.
- No realm configuration is included. The image starts with Keycloak's default
  `master` realm only.

---

## Phase 2: Hospital realm

### Goal

Model the hospital's access structure in a dedicated realm and capture it in
files, so the same realm is recreated identically every time the image starts.

### Design

**Realm.** A realm named `hospital` (display name "Hospital IAM (Fictional)")
holds all staff identities. The built-in `master` realm is used only to
administer Keycloak.

**Roles are granted through groups only.** No role is assigned directly to a
user. Each department group carries one realm role, so a single group change
grants or removes a person's access, and access can be reviewed by reading group
membership.

| Group | Realm role | Description |
|---|---|---|
| Nursing | `nurse` | Clinical nursing staff |
| Medicine | `physician` | Physicians |
| Front Desk | `scheduler` | Scheduling and front-desk staff |
| Analytics | `report-analyst` | Reporting and analytics staff |
| Compliance | `compliance-auditor` | Compliance and audit staff |
| IT | `it-admin` | IT administrators |

All roles are realm roles. No client roles are defined at this stage. The
intended access for each role is recorded in `role-matrix.md`.

**Fictional seed users.** Nine users, all with `example.org` addresses:

| Username | Group | Purpose |
|---|---|---|
| `nina.nurse` | Nursing | Nurse role |
| `paul.physician` | Medicine | Physician role |
| `sam.scheduler` | Front Desk | Scheduler role |
| `rita.reports` | Analytics | Report analyst role |
| `carl.compliance` | Compliance | Compliance auditor role |
| `ivy.it` | IT | IT administrator role |
| `new.hire` | Nursing | Temporary password; exercises the forced password change at first login |
| `no.group` | none | Can authenticate but holds no job role; applications should deny this user |
| `former.employee` | Nursing | Disabled account; models an offboarded user who still has a group |

All seeded users share a demo password defined in the seed script. It is
fictional and for local development only.

### Process

**1. Build the structure in the admin console.** Create the `hospital` realm,
then the six realm roles, then the six groups, mapping one role to each group on
the group's Role mapping tab.

**2. Export the realm.** Realm settings > Action > Partial export, with
"Include groups and roles" and "Include clients" enabled. The download is saved
as `keycloak/realm/hospital-realm.json`.

**3. Add the users.** Keycloak's partial export does not include users, so
`keycloak/scripts/seed_users.py` writes them into the exported file:

```bash
python3 keycloak/scripts/seed_users.py keycloak/realm/hospital-realm.json
```

The script replaces the realm's `users` list each run (so it is safe to repeat),
stops with an error if an expected group is missing from the export, and assigns
every user the realm's default role (see "Issue encountered" below). The script
was later extended to write the group role mappings as well (see Phase 4).

**4. Import the realm on startup.** The Dockerfile copies the realm file into
Keycloak's import directory and starts the server with `--import-realm`:

```dockerfile
FROM quay.io/keycloak/keycloak:26.7.4

ENV KC_HEALTH_ENABLED=true

# Realm definition (roles, groups, seeded users), placed where Keycloak looks for imports
COPY realm/hospital-realm.json /opt/keycloak/data/import/hospital-realm.json

# --import-realm imports it on first start (skipped if the realm already exists)
CMD ["start-dev", "--import-realm"]
```

Keycloak imports the file only when the realm does not already exist. Because
the container runs with `--rm` and a throwaway database, every new container
starts from the file.

**5. Build and run.**

```bash
docker build -t hospital-iam-keycloak:0.2.0 ./keycloak

docker run --rm --name iam -p 8080:8080 -p 9000:9000 \
  --env-file .env hospital-iam-keycloak:0.2.0
```

### Issue encountered

The first version of the seed script did not give users the realm's default
role (`default-roles-hospital`). Signing in to the hospital realm's account
console then failed: the token request succeeded, but the account API calls
returned HTTP 401 and the page showed "Something went wrong".

- **Cause:** users created through a realm import do not receive the default
  role automatically. That role carries the `view-profile` and `manage-account`
  permissions the account API requires.
- **Fix:** the seed script now sets `realmRoles` to the realm's default role for
  every user.
- **Note:** administrator sign-in uses the `master` realm, so hospital users
  cannot sign in to the admin console. Hospital users sign in at
  `http://localhost:8080/realms/hospital/account`.

### Verification

| Check | Result |
|---|---|
| A brand-new container starts with the realm, six roles, six groups, and nine users already present | Confirmed |
| Group membership grants the matching role (for example `nina.nurse` inherits `nurse` from Nursing) | Confirmed |
| `no.group` holds no job role | Confirmed |
| `former.employee` (disabled) cannot sign in | Confirmed |
| Enabled users can sign in at the hospital realm's account page | Confirmed |
| `new.hire` is required to change the password at first login | Confirmed |

---

## Phase 3: Password policy and multi-factor authentication

### Goal

Enforce one password policy and mandatory TOTP multi-factor authentication for
every hospital user from a single place, and capture the configuration in the
realm file so it is reproduced on every start.

### Configuration

All settings are in the `hospital` realm.

**Password policy** (Authentication > Policies > Password policy)

| Policy | Value |
|---|---|
| Minimum length | 14 |
| Not username | On |
| Not email | On |
| Password history | 5 |

Length is the strongest lever, so it is set high. Forced periodic expiry and
character-composition rules are deliberately omitted, following NIST SP 800-63B,
which favors length and breached-password screening over composition rules and
scheduled rotation. A breached-password blocklist was not configured because it
requires a file supplied to the container. The seed password (24 characters)
satisfies this policy.

**Brute-force protection** (Realm settings > Security defenses)

| Setting | Value |
|---|---|
| Mode | Lockout temporarily |
| Maximum login failures | 5 |
| Wait increment | 1 minute |
| Maximum wait | 15 minutes |

Temporary lockout was chosen over permanent lockout because permanent lockout
would let anyone who knows a username lock that staff member out of the system.

**OTP policy** (Authentication > Policies > OTP Policy)

| Setting | Value | Reason |
|---|---|---|
| Type | Time-based (TOTP) | Standard authenticator-app mechanism |
| Algorithm | SHA-1 | Supported by the widest range of authenticator apps |
| Digits | 6 | Standard |
| Period | 30 seconds | Standard |
| Look-around window | 1 | Tolerates small clock drift |
| Reusable code | Off | A code is accepted once only |

**Sessions and tokens** (Realm settings > Sessions, Tokens)

| Setting | Value | Reason |
|---|---|---|
| SSO session idle | 15 minutes | Clinical workstations are shared |
| SSO session max | 12 hours | Covers a long shift |
| Access token lifespan | 5 minutes | Shorter lifetime means a revocation takes effect sooner |

### Mandatory OTP authentication flow

Keycloak's built-in browser flow only asks for a one-time code from users who
have already enrolled one, so a user without a device can sign in with a
password alone. To close that gap the built-in flow was duplicated as
`browser-mandatory-otp` and bound as the realm's browser flow. The built-in flow
is left untouched.

In the copy, the **Browser - Conditional 2FA** subflow (inside the `forms`
subflow, after `Username Password Form`) is changed from Conditional to
**Required**, and its `OTP Form` step is **Required**. Result:

- A user who has not enrolled a device is sent to the TOTP setup screen at
  login rather than being let through.
- A user who has enrolled is asked for a code at every login.
- If an administrator deletes a user's OTP credential, that user is sent to
  enroll again at the next login. This is also the recovery path for a lost or
  replaced phone.

The `forms` subflow itself must remain **Alternative**, not Required, or the
`Cookie` step above it is skipped and single sign-on stops working (see
Phase 4, "Issues encountered").

The WebAuthn step in the subflow remains Disabled. Admin-console labels for
flows differ slightly between Keycloak releases, so the structure above is the
reliable description.

An initial attempt used a different structure: disabling the conditional subflow
and adding a separate required `OTP Form` step under the `forms` subflow. In
testing it did not present the OTP prompt, and the cause was not investigated.
The structure above was adopted because it enforced OTP as intended in every
test.

### Process

1. Start the Phase 2 image (`0.2.0`), sign in to the admin console, and
   configure the password policy, brute-force protection, OTP policy, flow, and
   session limits in the `hospital` realm.
2. Test each behavior before exporting (see Verification).
3. Export the realm (Realm settings > Action > Partial export, with groups and
   roles and clients included) over `keycloak/realm/hospital-realm.json`.
4. Re-run the seed script, because the export omits users:

   ```bash
   python3 keycloak/scripts/seed_users.py keycloak/realm/hospital-realm.json
   ```

5. Rebuild and run a fresh container:

   ```bash
   docker build -t hospital-iam-keycloak:0.3.0 ./keycloak

   docker run --rm --name iam -p 8080:8080 -p 9000:9000 \
     --env-file .env hospital-iam-keycloak:0.3.0
   ```

### Verification

Performed first in the running container, then repeated on a fresh container
built from the committed realm file.

| Check | Result |
|---|---|
| First login of a user with no enrolled device (`nina.nurse`) is sent to TOTP setup after the password | Confirmed |
| After enrollment, every login asks for a code | Confirmed |
| A wrong code is rejected | Confirmed |
| A different never-enrolled user (`paul.physician`) is also forced to enroll | Confirmed |
| After an administrator deletes a user's OTP credential, that user is forced to enroll again rather than signing in with a password alone | Confirmed |
| A password that violates the policy is rejected when `new.hire` changes the temporary password | Confirmed |
| Repeated failed logins trigger a temporary lockout | Confirmed |
| Flow binding, policy values, and session settings survive the export and rebuild | Confirmed |

### Notes

- Dev mode discards data when the container stops, including TOTP enrollments.
  Each fresh container requires users to enroll again.
- Enrollment testing used a personal authenticator app with fictional users.

---

## Phase 4: Sample applications with OpenID Connect single sign-on

### Goal

Connect proof-of-concept applications to Keycloak through OpenID Connect, enforce
the role matrix inside them, and show that one sign-in reaches every application.

### Design

**One program, three clients.** A single small Flask program (`app/app.py`) plays
the three hospital systems under separate path prefixes. Each is registered in
Keycloak as its own OpenID Connect client, so signing in to one and opening
another exercises single sign-on exactly as three separate systems would.

| System | Client ID | Path | Redirect URI |
|---|---|---|---|
| EHR (demo) | `ehr-demo` | `/ehr/` | `http://localhost:5050/ehr/callback` |
| Internal wiki (demo) | `wiki-demo` | `/wiki/` | `http://localhost:5050/wiki/callback` |
| Scheduling and reporting dashboard (demo) | `dashboard-demo` | `/dashboard/` | `http://localhost:5050/dashboard/callback` |

The program listens on port 5050 because macOS uses port 5000 for AirPlay
Receiver. It runs directly on the host, not in a container: inside a container
`localhost` refers to the container itself, so the browser-facing and
server-facing Keycloak addresses would not match.

**Client configuration.** `keycloak/scripts/seed_clients.py` writes the clients
into the realm file. Every client is configured identically:

| Setting | Value | Reason |
|---|---|---|
| Client authentication | On (confidential) | The program is a server-side application that can keep a secret |
| Standard flow (authorization code) | On | The login flow in use |
| Proof Key for Code Exchange | Required, S256 | Binds the authorization code to the request that asked for it |
| Direct access grants | Off | Applications must never handle user passwords |
| Implicit flow | Off | Superseded by the code flow |
| Redirect URIs | Exact match, one per client | Prevents redirection to other addresses |
| Post-logout redirect URI | The application's base URL | Allows the end-session redirect |
| Role mapper `hospital-roles` | Realm roles into a flat `roles` claim | Lets the application read roles from the ID token |

**Secrets are not stored in the repository.** The realm file contains
placeholders such as `${EHR_CLIENT_SECRET}`. Keycloak resolves each placeholder
from an environment variable when it imports the realm at startup. The values
live in the local, git-ignored `.env` file, which supplies Keycloak (through
`docker run --env-file`) and the application. `.env.example` lists the variable
names without values: `EHR_CLIENT_SECRET`, `WIKI_CLIENT_SECRET`,
`DASHBOARD_CLIENT_SECRET`, and `APP_SECRET_KEY`.

**Application behavior.**

- *Authorization is enforced on the server*, from the `roles` claim of the
  validated ID token, never from anything the browser sends. Each page lists the
  roles allowed to open it; others receive HTTP 403. The pages and their roles
  are listed in `role-matrix.md`.
- *Each application keeps its own login session.* Signing in at one application
  does not sign the browser in at another locally. Single sign-on happens at
  Keycloak, which recognizes its own session and returns the browser to the
  second application without asking for credentials.
- *Sessions are held server-side.* The browser cookie holds only a session
  identifier, because three ID tokens would exceed the 4 KB cookie limit. The
  store is in memory, so restarting the program signs everyone out.
- *An application session ends when the ID token expires* (five minutes, the
  realm's token lifespan). Re-authentication is then silent while the Keycloak
  session is valid and refused once it is not. A disabled user or ended Keycloak
  session therefore stops working in each application within about five minutes,
  without any back-channel notification.
- *Sign-out uses OpenID Connect RP-initiated logout.* It ends the Keycloak
  session, so other applications ask for a sign-in once their own sessions
  expire.

All page content is hard-coded and fictional.

### Process

1. **Create the secrets.** Set the four variables listed above in `.env`, each
   generated with `openssl rand -hex 24`. No quotation marks around the values.
2. **Write the clients into the realm file:**

   ```bash
   python3 keycloak/scripts/seed_clients.py keycloak/realm/hospital-realm.json
   ```

   The script replaces any existing copies of the three clients, so it is safe to
   repeat.
3. **Rebuild and run Keycloak:**

   ```bash
   docker build -t hospital-iam-keycloak:0.4.1 ./keycloak

   docker run --rm --name iam -p 8080:8080 -p 9000:9000 \
     --env-file .env hospital-iam-keycloak:0.4.1
   ```

4. **Run the applications** in a second terminal, from the repository root:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r app/requirements.txt
   python app/app.py
   ```

   The dependencies are pinned in `app/requirements.txt` to versions that install
   on Python 3.9 and later (Flask 3.1.3, Authlib 1.6.12).

5. Browse to `http://localhost:5050`. Use `localhost`, not `127.0.0.1`, because
   the application's session cookie is bound to the host name used to start the
   sign-in.

**After any re-export of the realm**, run both seed scripts, in this order,
before rebuilding, because the export omits users and the client definitions are
generated:

```bash
python3 keycloak/scripts/seed_users.py keycloak/realm/hospital-realm.json
python3 keycloak/scripts/seed_clients.py keycloak/realm/hospital-realm.json
```

### Issues encountered

**Dependency versions and Python 3.9.** The first set of pinned versions
included Authlib 1.8.0, which does not install on Python 3.9, the interpreter
on the development machine. The pins were changed to the newest versions that
resolve on Python 3.9 and the application was re-tested against them.

**Every application asked for a sign-in; no single sign-on.** Keycloak held a
valid session (the identity cookies existed and the account console listed the
EHR as in use), but the wiki, the dashboard, the account console, and the EHR's
own renewal all showed the login form.

- *Cause:* in the `browser-mandatory-otp` flow, the top-level `forms` subflow had
  been set to Required. A Required step at that level causes the Alternative
  steps beside it, including `Cookie`, to be skipped, so existing sessions were
  never honored.
- *Fix:* `forms` set to **Alternative**, with its contents unchanged
  (`Username Password Form` Required, `Conditional 2FA` Required, `OTP Form`
  Required). The change is persisted in the realm file.
- *Check:* mandatory TOTP was re-tested afterwards. A user who has never
  enrolled is still forced to enroll, because the OTP step still runs whenever a
  password sign-in actually takes place; the `Cookie` step only lets an existing
  session skip it.

**Roles missing from tokens.** After signing in, the applications showed no job
role. Inspection of `hospital-realm.json` showed every group with an empty role
list, although users and their group memberships were intact, so no role was
inherited from any group.

- *Cause:* the group-to-role mappings were absent from the realm file. Why they
  were lost between the earlier verification and this point was not determined.
- *Fix:* the group-to-role mapping is now defined in `seed_users.py`, which
  writes it into the realm file on every run and stops with an error if a
  required group or role is missing from the export. Access control no longer
  depends on what a console export happens to contain.

### Verification

| Check | Result |
|---|---|
| The three clients are created from the realm file, with secrets supplied from the environment | Confirmed |
| One sign-in (password and authenticator code) reaches all three applications without a further prompt | Confirmed |
| Mandatory TOTP still enforced after the flow correction | Confirmed |
| Roles arrive in the token through group membership alone, with no role assigned directly to a user, on a fresh container | Confirmed |
| For each hospital role, the pages shown as allowed or denied match `role-matrix.md` | Confirmed |
| `no.group` is denied every page | Confirmed |
| `former.employee` (disabled) cannot sign in | Confirmed |

### Limitations

- Keycloak runs in development mode over plain HTTP, and the applications run
  on the host rather than in containers.
- Application sessions are in memory and are lost when the program restarts.
- Authorization is page-level. Row-level limits named in the matrix, such as
  "own unit" or "own patients", are not modeled.

---

## Phase 5: Audit logging

### Goal

Record who did what and when, for both ordinary users and administrators, in a
form that can be read in the server log and stored by Keycloak.

### Configuration

| Setting | Value | Reason |
|---|---|---|
| Event listener | `jboss-logging` (enabled by default for the realm) | Writes every event to the server log under the `org.keycloak.events` category, which is what log collection would read |
| Success-event log level | `info` | The listener logs successful events at `debug` by default, which the server's default level hides, so successful sign-ins would be missing from the log |
| User events | Saved, with a short development retention | Keeps sign-ins, failures, and credential changes where an administrator can search them |
| Admin events | Saved, with representation included | Records administrator actions together with the changed object |

Including the representation stores the content of changed objects, which can be
sensitive. That is acceptable here because every record is fictional, and it
would be weighed again for real data.

The log level is set in the Dockerfile. This is the final version:

```dockerfile
FROM quay.io/keycloak/keycloak:26.7.4

ENV KC_HEALTH_ENABLED=true

# Realm definition (roles, groups, seeded users, clients), placed where Keycloak looks for imports
COPY realm/hospital-realm.json /opt/keycloak/data/import/hospital-realm.json

# Dev mode with two additions:
#   --import-realm: import the realm on first start (skipped if it already exists)
#   --spi-events-listener--jboss-logging--success-level=info: also log successful
#     events (logins, logouts), which are hidden at the default debug level
CMD ["start-dev", "--import-realm", "--spi-events-listener--jboss-logging--success-level=info"]
```

### Process

1. In the `hospital` realm, under Realm settings > Events, confirm the
   `jboss-logging` listener, then turn on saving for user events and for admin
   events (with representation).
2. Export the realm over `keycloak/realm/hospital-realm.json` and re-run both seed
   scripts, because the export omits users and the client definitions are
   generated:

   ```bash
   python3 keycloak/scripts/seed_users.py keycloak/realm/hospital-realm.json
   python3 keycloak/scripts/seed_clients.py keycloak/realm/hospital-realm.json
   ```

3. Rebuild and run:

   ```bash
   docker build -t hospital-iam-keycloak:0.5.0 ./keycloak

   docker run --rm --name iam -p 8080:8080 -p 9000:9000 \
     --env-file .env hospital-iam-keycloak:0.5.0
   ```

4. Read the events from the container log:

   ```bash
   docker logs iam 2>&1 | grep "org.keycloak.events"
   ```

### What is recorded

Each action below was performed and found in the log.

| Action | Log entry | Fields that identify it |
|---|---|---|
| Successful sign-in | `LOGIN`, followed by `CODE_TO_TOKEN` | `username`, `clientId`, `sessionId`, `ipAddress`, `redirect_uri` |
| First authenticator enrollment | `UPDATE_TOTP` and `UPDATE_CREDENTIAL`, then `LOGIN` | `credential_type="otp"`, `custom_required_action="CONFIGURE_TOTP"` |
| Wrong password | `LOGIN_ERROR` | `error="invalid_user_credentials"`, `username` |
| Wrong authenticator code | `LOGIN_ERROR` | `error="invalid_user_credentials"` plus `selected_credential_id` |
| Sign-in to a disabled account | `LOGIN_ERROR` | `error="user_disabled"`, `username` |
| Sign-out | `LOGOUT` | `clientId`, `sessionId` |
| Administrator changes a user's group membership | Admin event, `operationType` `CREATE` or `DELETE` | `resourceType="GROUP_MEMBERSHIP"`, `resourcePath`, `username` |
| Administrator disables or enables a user | Admin event, `operationType="UPDATE"` | `resourceType="USER"`, `resourcePath` |
| Session expiry | `USER_SESSION_DELETED` | `reason="user_session_expired"` |

Two entries, trimmed to the fields discussed (identifiers shown as placeholders):

```
WARN  [org.keycloak.events] type="LOGIN_ERROR", realmName="hospital", clientId="wiki-demo", ipAddress="192.168.65.1", error="user_disabled", username="former.employee"

INFO  [org.keycloak.events] operationType="DELETE", realmName="master", resourceType="GROUP_MEMBERSHIP", resourcePath="users/<user-id>/groups/<group-id>", username="nina.nurse"
```

### Observations

- **Password and code failures share an error name.** Both are logged as
  `invalid_user_credentials`. A wrong authenticator code additionally carries a
  `selected_credential_id`, which distinguishes it from a wrong password.
- **Administrator actions show the administrator's realm.** Admin entries report
  `realmName="master"`, because administrators sign in there, and identify the
  affected hospital object by `resourcePath`.
- **The log records that something changed, not what.** The disable and enable
  entries show an `UPDATE` on a user without naming the attribute. The detail is
  held in the stored admin event, which includes the representation.
- **Signing out of one application ends the Keycloak session.** A later sign-out
  from another application in the same browser session was logged as
  `LOGOUT_ERROR` with `error="session_expired"`, consistent with the sign-out
  behavior described in Phase 4.
- **The log covers every realm.** Sign-ins to the admin console (`master`),
  token refreshes, and token exchanges appear alongside hospital events.
- **Source addresses are the Docker network gateway** (`192.168.65.1`), not the
  address of an individual client. Recording real client addresses behind a
  reverse proxy depends on forwarded headers.

### Verification

| Check | Result |
|---|---|
| A successful sign-in is logged at `info` level | Confirmed |
| A wrong password is logged as `LOGIN_ERROR` | Confirmed |
| A wrong authenticator code is logged as `LOGIN_ERROR` | Confirmed |
| An administrator's group-membership changes (add and remove) are logged as admin events | Confirmed |
| An administrator disabling and re-enabling a user is logged, and a sign-in to the disabled account is logged as `user_disabled` | Confirmed |

### Limitations

- In development mode, saved events are discarded when the container stops, and
  the log lasts only as long as the container.
- The log is verbose: token exchanges and token refreshes are recorded for every
  application and for the admin console.
- Admin entries in the log do not carry the detail of what was changed.

---

# Part 2: Kubernetes deployment

Part 1 (Phases 0 to 5 above) is a single Keycloak container in development
mode, tagged `part1-complete` in Git. Part 2 moves the system onto a local
Kubernetes cluster as separate workloads: Keycloak, PostgreSQL, the sample
applications, and an nginx reverse proxy that terminates TLS. Part 2 phases are
numbered from 0 again and are written "Part 2, Phase N" to keep them apart from
the Part 1 phases above.

---

## Part 2, Phase 0: Preparation and guardrails

### Goal

Freeze Part 1, pin every version Part 2 depends on, remove a known mismatch
between the realm file and these documents, and check the workstation, all
before any Kubernetes manifest is written. No cluster is created in this phase.

### Environment

| Item | Value |
|---|---|
| Date | 2026-11-25 |
| Host | macOS on Apple silicon (arm64) |
| Docker | 29.7.2, with 7.7 GB RAM and 11 CPUs available to it |
| kubectl (client) | 1.36 |
| kind | v0.33.0 |
| Python (system) | 3.9.6 |
| Git branch | `part2` |

### Decisions

**1. Freeze Part 1, then work on a branch.**
The last Part 1 commit carries the annotated tag `part1-complete`, and all
Part 2 work happens on the branch `part2`.

- *Why:* Part 1 stays a working, complete single-container system that can be
  checked out at any time, and any Part 2 change can be compared against it.

**2. Every version is pinned in one file, `versions.env`.**
The file is plain `KEY=VALUE`, one setting per line, with comments on their own
lines. Scripts read it, and a script (`scripts/preflight.sh`) compares it with
what is installed.

| Component | Pin | Reason |
|---|---|---|
| Keycloak | 26.7.4 | Unchanged from Part 1, so that differences in Part 2 come from moving to Kubernetes and not from a Keycloak upgrade. The upgrade is exercised on purpose in a later phase. |
| kind | v0.33.0 | Runs the local cluster inside Docker. |
| Kubernetes node image | `kindest/node` v1.36.4 | Kubernetes 1.36, not the newest 1.37, because cert-manager 1.21 documents support for Kubernetes 1.33 to 1.36. |
| Calico (network plugin) | v3.33.0 | Part 2 relies on default-deny NetworkPolicies, so enforcement has to be certain. Calico is installed explicitly in place of kind's built-in plugin, so enforcement does not depend on which version of the built-in plugin ships, and Calico's policy behavior is widely documented. |
| cert-manager | v1.21.3 | Issues TLS certificates from a local certificate authority, so certificate handling matches a real deployment. |
| PostgreSQL | 17.12 | Keycloak 26.7 supports PostgreSQL 14 to 18; 17 is a mature choice inside that range. |
| nginx | 1.30.6 (`nginx-unprivileged`, Alpine) | Runs as a non-root user, which the Kubernetes "restricted" Pod Security Standard requires. The ingress-nginx project was retired in March 2026, so nginx is deployed as an ordinary Deployment with its own configuration and not as an ingress controller. |
| Python (application image) | 3.13.18 (slim) | Base for the sample application container. |

**3. Container images are pinned by digest, not only by tag.**
Each image is written `name:tag@sha256:...`.

- *Why:* a tag can be re-pushed to point at different contents, while a digest
  identifies exactly one image. With both present, Docker resolves by digest and
  the tag is there for the human reader.
- *How recorded:* each image was pulled on 2026-11-25 and its digest read back
  with `docker inspect` (the `RepoDigests` field). The versions inside the
  images were confirmed by running them: PostgreSQL 17.12, nginx 1.30.6,
  Python 3.13.18. The Keycloak digest is the one for the 26.7.4 tag.
- *Consequence:* updating an image is now a deliberate edit to `versions.env`,
  never something that happens because an upstream tag moved.

**4. The realm file is aligned with the documented values.**
The README, Part 1 Phase 3, and the testing guide state an SSO session idle
timeout of 15 minutes, a maximum session of 12 hours, and a password history of
5. The realm file actually held 30 minutes, 10 hours, and a history of 3.

- *Decision:* change the realm file, not the documents. The documented values
  are the stated policy, and a 15-minute idle timeout suits the shared clinical
  workstations the policy is written for.
- *How:* `scripts/reconcile_realm.py` makes exactly three edits
  (`ssoSessionIdleTimeout` 1800 to 900, `ssoSessionMaxLifespan` 36000 to 43200,
  `passwordHistory(3)` to `passwordHistory(5)`). It refuses to run if it does
  not find the exact old values, so it cannot overwrite a value that was
  changed on purpose, and running it again changes nothing. The rest of the file
  is byte for byte unchanged.
- *Guard:* `versions.env` records the three target values and `preflight.sh`
  fails if the realm file disagrees.
- *Note on Part 1:* the `part1-complete` tag still holds the old values, so Part
  1 as tagged did not fully match its own documents. Part 2 corrects this.

**5. Hostnames and ports.**
Three names are mapped to `127.0.0.1` in `/etc/hosts`: `iam.hospital.test`
(Keycloak, user-facing), `apps.hospital.test` (sample applications), and
`iam-admin.hospital.test` (Keycloak admin console).

- *Why `.test`:* the name is reserved for testing (RFC 6761) and never resolves
  on the internet, so it cannot collide with a real domain.
- *Why a separate admin hostname:* the admin console can later be given stricter
  rules at the proxy than the hostname ordinary users reach.
- *Ports:* the cluster is meant to publish HTTPS on host port 443 and HTTP on
  80, so URLs need no port number. Preflight confirms nothing else is listening
  on them. If 443 or 80 cannot be bound, the fallback is to set 8443 and 8080 in
  `versions.env`.

**6. Secrets: generated from a git-ignored `.env`, one Secret per consumer.**
Kubernetes Secrets will be created from the local `.env` file, which is never
committed. Each workload gets its own Secret, holding only what it needs.

- Three variable names were added to `.env.example`: `DEMO_USER_PASSWORD`,
  `POSTGRES_PASSWORD`, and `KEYCLOAK_DB_PASSWORD`. The Keycloak database
  password is deliberately not called `KC_DB_PASSWORD`, so that Keycloak cannot
  pick it up automatically as one of its own settings.
- Passwords are limited to letters and digits and made long (see the second
  issue below).
- `.gitignore` gained `.DS_Store`, `.env.*` (with `.env.example` kept),
  `*.dump`, `backups/`, `kubeconfig`, and `*.kubeconfig`, because database dumps
  and cluster credentials files contain secrets and are easy to commit by
  accident.

**7. Two scripts check the work.**

- `scripts/preflight.sh` is read-only and changes nothing. It checks the branch
  and tag, a clean working tree, that `.env` is ignored, the realm values against
  `versions.env`, the tool versions (Python, OpenSSL, Docker, kubectl, kind),
  Docker's memory, that the three hostnames resolve to `127.0.0.1`, and that
  ports 443 and 80 are free. It exits with an error if any check fails.
- `scripts/verify_realm.sh` signs in as the admin of a running Keycloak and reads
  the realm settings back from the server, so the claim about session and
  password values is checked against the running system and not only the file.

**8. Directory scaffold.**
Empty folders for later phases were created with a `.gitkeep` file in each,
because Git does not track empty folders.

```
hospital-iam/
  versions.env     every pinned version and local setting
  keycloak/        Dockerfile, realm/hospital-realm.json, scripts/, demo/ (later)
  app/             proof-of-concept sample applications
  k8s/             cluster/, base/, overlays/local/ (manifests, later phases)
  nginx/           reverse proxy configuration (later)
  scripts/         preflight.sh, verify_realm.sh, reconcile_realm.py
  docs/            build-process.md, role-matrix.md, testing-guide.md, runbooks/
  .env.example     variable names only, no values; real .env is git-ignored
  README.md
```

### Issues encountered

**Admin sign-in check failed with HTTP 400 and no readable error.** The first
version of `verify_realm.sh` printed `curl: (22) ... 400` followed by a Python
JSON error.

- *Cause:* Keycloak's token endpoint answers HTTP 400, not 401, when the
  username or password is wrong, when the account has an unfinished required
  action, and when the account is disabled. The script used `curl -f`, which
  discards the response body, so Keycloak's explanation never appeared and the
  JSON parser received nothing.
- *Fix:* the script now prints the HTTP status and Keycloak's own
  `error_description`, with a hint for each of the three cases. It was tested
  against a live Keycloak 26.7.4 with correct and wrong credentials.

**Correct-looking admin password rejected.** The server log showed
`LOGIN_ERROR ... error="invalid_user_credentials"` and included a `userId`, which
meant the account was found and the password was wrong.

- *Cause:* the password contained characters that bash treats as syntax (such as
  `$`, `!`, `#`, `&`, `;`, quotes, or a backslash). The shell command
  `. ./.env` interprets them, while `docker --env-file` reads the file literally,
  so the container and the script were using two different strings.
- *Fix:* the password was changed to letters and digits only. The same
  difference applies to `kubectl create secret --from-env-file`, which is also
  literal, so the rule is part of the Secrets decision above. Strength comes from
  length, not symbols.

**Trailing comments became part of the values.** In one copy of `versions.env`,
comments written after a value on the same line ended up inside quotes
(`KIND_VERSION="v0.33.0   # check ..."`), so the value was the whole string.
That would have broken the kind version comparison, the realm arithmetic, and
the port checks.

- *Fix:* every comment now sits on its own line above the setting, and the file
  header states that no setting may have a trailing comment.

### Verification

| Check | Result |
|---|---|
| `scripts/preflight.sh` | 0 failures. The only warning was uncommitted changes, reported before the Phase 0 work was committed |
| Realm file values | Idle 15 minutes, maximum 12 hours, history 5, matching `versions.env` |
| Realm values on a running Keycloak 26.7.4 (`verify_realm.sh`) | `ssoSessionIdleTimeout` 900, `ssoSessionMaxLifespan` 43200, password policy includes `passwordHistory(5)`, browser flow `browser-mandatory-otp` |
| Image versions inside the pinned images | PostgreSQL 17.12, nginx 1.30.6, Python 3.13.18 |
| `versions.env` | No placeholders left; every image has a digest |
| Hostnames | All three resolve to `127.0.0.1` |
| Ports 443 and 80 | Nothing listening on either |
| Docker resources | 7.7 GB RAM against a 6 GB minimum |
| kubectl and kind | kubectl 1.36 against node image 1.36; kind v0.33.0 as pinned |

### State at the end of Part 2, Phase 0

- Commits on `part2`: the realm alignment, then the pins, scripts, scaffold, and
  ignore rules. This documentation update follows as its own commit.
- No cluster exists, no manifest is written, and no application behavior has
  changed. The only functional change is the three realm values above.
- `docs/role-matrix.md` and `docs/testing-guide.md` needed no change: they
  already described the corrected values.

### Limitations

- Whether Docker can bind host ports 443 and 80 is proven only when the cluster
  is created. Preflight shows that nothing is using them, not that binding will
  succeed. The 8443 and 8080 fallback is in place.
- The nginx digest was recorded from the `stable-alpine` tag, and the
  `1.30.6-alpine` label in `versions.env` is the version that image reports. The
  digest is what is enforced.
- Digests freeze what was tested on 2026-11-25. They are not updated
  automatically, which is intended, but they also mean security patches to the
  base images arrive only when someone updates them.
- Kubernetes Secrets are base64-encoded, not encrypted. That is acceptable for a
  local lab with fictional data. A real deployment would encrypt Secrets at rest
  or use an external secrets manager.

---

## Part 2, Phase 1: Production-shaped images

### Goal

Replace the development-mode Keycloak image with an optimized one that starts
against PostgreSQL, put the sample applications in a container, and separate what
an IT department defines once (the realm's structure) from the fictional demo
users.

### Environment

| Item | Value |
|---|---|
| Date | 2026-11-25 |
| Docker | 29.7.2 |
| Keycloak image | `hospital-iam-keycloak:0.6.0` (built on Keycloak 26.7.4) |
| Sample application image | `hospital-iam-app:0.6.0` (Python 3.13.18, gunicorn 27.0.1) |
| Database for testing | PostgreSQL 17.12 in a container |

Both image tags are local only. They are not pushed to a registry; Phase 2 loads
them into the cluster.

### Decisions

**1. The Keycloak image separates build-time options from runtime options.**
Keycloak fixes some settings when `kc.sh build` runs and bakes them into the
server. Everything else is supplied when the container starts.

| Setting | Where it is set | Reason |
|---|---|---|
| `KC_DB=postgres` | Build (Dockerfile) | The database vendor is fixed by the build step |
| `KC_HEALTH_ENABLED`, `KC_METRICS_ENABLED` | Build (Dockerfile) | The health and metrics endpoints are build-time features |
| Database URL, user, password | Runtime (environment) | They differ per environment, and the password is a secret |
| `KC_HOSTNAME`, `KC_HTTP_ENABLED`, `KC_HOSTNAME_BACKCHANNEL_DYNAMIC` | Runtime (environment) | The public address and where TLS ends are facts about a deployment, not about the image |
| Admin bootstrap credentials, client secrets | Runtime (environment) | Secrets |
| `--import-realm`, the success-event option | Start arguments in `CMD` | Runtime options |

The container starts with `start --optimized`, which skips the build at boot, so
every start behaves the same way and the server starts faster. The startup log
does not contain Keycloak's "Updating the configuration" message, which is how an
implicit rebuild would show itself.

- *Two stages:* the image follows Keycloak's documented pattern, a builder stage
  that runs `kc.sh build` and a final stage that copies the result. With nothing
  to discard yet, the benefit is small today; it matters once providers or themes
  are added.
- *Pinned by digest:* both `FROM` lines carry the same digest as `KEYCLOAK_IMAGE`
  in `versions.env`.
- *Ownership:* files are copied with `--chown=1000:0`. User 1000 is Keycloak's own
  non-root user, and group 0 keeps the files usable if a platform assigns a
  different user ID.
- *Build context:* `keycloak/.dockerignore` excludes `scripts/` and `demo/`, so
  the demo users cannot enter an image even by accident.

**2. The success-event option stays a runtime argument.**
Part 1 turned on logging of successful sign-ins with
`--spi-events-listener--jboss-logging--success-level=info`. It was tested whether
`--optimized` accepts that option at start or whether it has to move into the
build stage. It is accepted at start: with it in `CMD`, an administrator sign-in
is logged as a `LOGIN` event at INFO level. It therefore stays in `CMD`, next to
`--import-realm`.

**3. Realm structure and demo users are separate.**
`hospital-realm.json` now holds what an IT department defines once: roles,
groups and their role mappings, clients, the mandatory-OTP flow, policies, and
event settings. The nine fictional users, and the shared demo password that was
stored with them, are no longer in the realm file or in any image.

- `keycloak/demo/demo_users.json` lists the nine users with no passwords.
- `keycloak/scripts/split_demo_users.py` did the one-time move. It refuses to run
  unless the realm file holds exactly the nine expected users, and it changes
  nothing on a second run. Apart from the removed `users` list, the realm file is
  unchanged.
- `keycloak/scripts/seed_group_roles.py` replaces `seed_users.py`. It keeps the
  group-to-role mapping, which is the structural part, and removes any `users`
  list from the realm file. The group-to-role mapping is still written into the
  realm file, for the reason given under Part 1, Phase 4.

**4. A loader creates the demo users in a running Keycloak.**
`keycloak/demo/load_demo_users.py` uses only the Python standard library, so it
runs on a workstation, in a plain Python container, or later in a Kubernetes Job
without installing anything.

- Every user receives the password in `DEMO_USER_PASSWORD`, read from the
  environment, never printed, and never stored. It is marked temporary, so each
  first sign-in forces enrollment of an authenticator and a new password. That is
  the real onboarding path, and no shared password ships anywhere.
- It creates users through the admin REST API. Unlike a realm import, this gives
  each user the realm's default role automatically, and groups are assigned by
  path.
- It is safe to repeat: a user that already exists is skipped and never modified.
  `--remove` deletes exactly the users in `demo_users.json` and nobody else.
- The password is checked against the realm's 14-character minimum before any
  request is made, so a short value fails with a clear message.

**5. The sample application runs under gunicorn, as a non-root user.**
`app/Dockerfile` creates a fixed numeric user (10001) and runs
`gunicorn --workers 1 --threads 4`.

- *One worker:* login sessions are kept in a dictionary in the memory of the
  process. Two worker processes would each hold different sessions and sign people
  out at random, so concurrency comes from threads, and the deployment will run a
  single replica.
- *Numeric user:* Kubernetes can verify `runAsNonRoot` only for a numeric ID.
- *`--worker-tmp-dir /dev/shm`:* gunicorn's heartbeat files go to memory, so the
  container's filesystem can later be made read-only.
- *`--no-control-socket`:* gunicorn 27 opens a management socket under the user's
  home directory by default. This user has no home directory, and an admin socket
  is not needed.
- *`--access-logfile -`:* requests are logged to standard output, where
  `docker logs` and `kubectl logs` read them.
- The base image is pinned by digest, as `PYTHON_IMAGE` in `versions.env`, and
  `app/.dockerignore` keeps `.env`, `.venv` and `.git` out of the image.

**6. Two optional settings were added to the application.**
`app/app.py` gained two environment variables, and both have defaults that keep
the previous behavior.

- `KEYCLOAK_DISCOVERY_URL`: the address from which the application fetches
  Keycloak's discovery document. It defaults to the public issuer address. In a
  cluster it can point to Keycloak's internal address while `KEYCLOAK_ISSUER`
  stays public. With `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true`, a discovery document
  fetched through the internal name reported the issuer, the authorization
  endpoint and the end-session endpoint on the public address (for the browser),
  and the token and key endpoints on the internal address (for the application).
  The ID token's issuer therefore matches the issuer the application expects, and
  the application never needs to reach the public address from inside the
  network.
- `PROXY_HOPS` (default 0): how many reverse proxies stand in front of the
  application. Only when it is above zero is Werkzeug's `ProxyFix` applied, so the
  forwarded scheme and host are trusted. Trusting `X-Forwarded-*` headers
  unconditionally would let anyone who can reach the application directly forge
  them. The application builds its URLs from `APP_BASE_URL` and not from the
  request, so this setting is a safeguard.

**7. gunicorn is pinned per Python version.**
`app/requirements.txt` pins gunicorn 23.0.0 for Python below 3.10 and 27.0.1 for
3.10 and above. The development machine runs Python 3.9, on which gunicorn 24 and
later cannot be installed, while the container uses Python 3.13 and should not be
held back by that. The other pins are unchanged.

**8. Secrets stay out of the images.**
Neither image contains a credential, a client secret, an `.env` file, or the demo
password. The Keycloak realm file carries the three client secrets as
`${EHR_CLIENT_SECRET}`-style placeholders that Keycloak fills from its
environment when it imports the realm. Three variables were added to `.env` in
Part 2, Phase 0 and are used from this phase: `KEYCLOAK_DB_PASSWORD` for the
database, `DEMO_USER_PASSWORD` for the loader, and `POSTGRES_PASSWORD` (not
needed until the cluster phase).

### Process

Both `versions.env` and `.env` must be loaded in every new terminal, because the
commands use the pinned image references and the secrets:

```bash
set -a; . ./versions.env; . ./.env; set +a
```

1. Split the demo users out of the realm file (one time):

   ```bash
   python3 keycloak/scripts/split_demo_users.py keycloak/realm/hospital-realm.json keycloak/demo/demo_users.json
   ```

2. Build both images:

   ```bash
   docker build -t hospital-iam-keycloak:0.6.0 ./keycloak
   docker build -t hospital-iam-app:0.6.0 ./app
   ```

3. Start PostgreSQL and Keycloak on a shared network. Keycloak receives the
   database password and the other runtime settings from the environment:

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

4. Load the demo users, then start the sample applications:

   ```bash
   python3 keycloak/demo/load_demo_users.py
   docker run -d --name app --network iam-net -p 5050:5050 \
     -e KEYCLOAK_ISSUER=http://localhost:8080/realms/hospital \
     -e KEYCLOAK_DISCOVERY_URL=http://keycloak:8080/realms/hospital/.well-known/openid-configuration \
     -e APP_BASE_URL=http://localhost:5050 \
     -e APP_SECRET_KEY -e EHR_CLIENT_SECRET -e WIKI_CLIENT_SECRET -e DASHBOARD_CLIENT_SECRET \
     hospital-iam-app:0.6.0
   ```

The `-e NAME` form without a value passes the exported variable, so no secret
appears on a command line. The Postgres wait loop looks for the "ready" message
twice because the official image starts a temporary server during initialization
and then restarts.

### Issues encountered

**gunicorn 24 and later cannot be installed on Python 3.9.** The first choice,
the newest gunicorn, failed to resolve on the development machine's interpreter.
The pin was split by Python version (decision 7), and both lines were checked.

**gunicorn's default control socket needs a home directory.** gunicorn 27 tries to
create a socket under the running user's home directory. The application's user
has none, and a read-only filesystem would not allow it either. The socket is
disabled with `--no-control-socket`.

**PostgreSQL reports ready before it is.** The official image starts a temporary
server to initialize the database and then restarts. Checking readiness once can
succeed during the first start, and Keycloak would then fail to connect. The start
script waits for the ready message to appear twice.

**An empty image reference.** In a terminal where `versions.env` had not been
loaded, `docker run ... "$POSTGRES_IMAGE"` received an empty value and failed with
"invalid reference format". Every command sequence in this project therefore
begins by loading `versions.env` and `.env`.

### Observations

- A new user's required actions run in a fixed order: authenticator enrollment
  first, then the password change.
- The demo users all carry a temporary password, so the first sign-in of every
  user exercises the onboarding path. The testing guide has a section for this.
- Removing the `pg` container discards the identity data, including every
  authenticator enrollment, and the next start imports the realm again into an
  empty database. While the container exists, restarting Keycloak does not
  re-import the realm: import runs only when the realm does not exist.

### Verification

| Check | Result |
|---|---|
| Keycloak starts with `start --optimized` against PostgreSQL | Confirmed: the log shows `Profile prod activated` and `Realm 'hospital' imported`, and no "Updating the configuration" message |
| Realm values on the running server (`scripts/verify_realm.sh`) | `ssoSessionIdleTimeout` 900, `ssoSessionMaxLifespan` 43200, password policy `length(14)`, not username, not email, `passwordHistory(5)`, browser flow `browser-mandatory-otp` |
| The password policy is enforced | A password equal to the username and a password equal to the email were each rejected; a different strong password was accepted |
| Successful sign-ins are logged with the option as a start argument | Confirmed: an administrator sign-in appears as `type="LOGIN"` |
| Realm file and demo file | The realm file has no `users` list. `demo_users.json` has nine users and no credentials. The old demo password appears in neither |
| `load_demo_users.py` | Creates nine users; a second run leaves all nine unchanged; a short `DEMO_USER_PASSWORD` and a wrong admin password each fail with a clear message |
| Demo users after loading | Group membership, the group's role, and the default role are present; every user has a temporary password; `former.employee` is disabled |
| First sign-in through a browser | Forced authenticator enrollment and password change, then arrival at the EHR page with the role `nurse` |
| Application discovery through the internal address | Issuer and browser endpoints on the public address; token and key endpoints on the internal address |
| Application container | Runs as `10001:10001`, with exactly one gunicorn worker; `/srv` holds only `app.py` and `requirements.txt` |
| Keycloak container | Runs as user 1000 |
| No secrets in the images | None of the eight secret values appears in either image's build history or environment; the image's realm file holds only `${...}` placeholders |

### State at the end of Part 2, Phase 1

```
hospital-iam/
  versions.env
  keycloak/
    Dockerfile           optimized, two-stage, pinned by digest
    .dockerignore
    realm/hospital-realm.json    structure only, no users
    demo/demo_users.json         nine fictional users, no passwords
    demo/load_demo_users.py      creates or removes them in a running Keycloak
    scripts/seed_group_roles.py  group-to-role mappings
    scripts/seed_clients.py
    scripts/split_demo_users.py  one-time split (kept for the record)
  app/
    Dockerfile  .dockerignore  app.py  requirements.txt
```

### Limitations

- Keycloak and the application are reached over plain HTTP on `localhost`. TLS,
  the public hostnames, and the proxy arrive in later phases, and the client
  redirect addresses in the realm still point to `http://localhost:5050`.
- The images exist only on the local Docker daemon. Loading them into the cluster
  is done when the cluster exists.
- The PostgreSQL container used here is a test database with a throwaway
  credential. It is not the cluster's database, which has persistent storage and
  its own configuration.
- The sample application keeps login sessions in memory, so it must stay at one
  replica and a restart signs everyone out.
- The Part 1 quick start no longer works on this branch, because the Keycloak
  image is no longer in development mode and the realm has no users. Part 1 can
  still be built from the `part1-complete` tag.

---

## Part 2, Phase 2: Cluster foundation

### Goal

Stand up an empty but correctly configured Kubernetes cluster: a network plugin
that really enforces NetworkPolicy, a namespace with Pod Security labels, a local
certificate authority that issues the TLS certificate, and the Secrets the later
workloads will use. No application workload runs in this phase.

### Environment

| Item | Value |
|---|---|
| Date | 2026-12-07 to 2026-12-08 |
| Host | macOS on Apple silicon (arm64) |
| Docker | 29.7.2 |
| kind | v0.33.0 |
| kubectl (client) | v1.36.1 |
| Kubernetes | v1.36.4 (`kindest/node`, pinned by digest) |
| Calico | v3.33.0, installed through the Tigera operator (operator image v1.44.0) |
| cert-manager | v1.21.3 |
| Cluster and namespace | both named `hospital-iam` |

### Decisions

**1. One node, and no built-in network plugin.**
`k8s/cluster/kind-config.yaml` creates a single control-plane node and sets
`disableDefaultCNI: true`, so the cluster has no pod network until Calico is
installed. The pod range is `192.168.0.0/16`, the range Calico's kind
instructions use, and it is the range of Calico's default IP pool, so nothing
needs editing in Calico's manifests. A single node is enough because every
workload in this project runs as one replica, and it keeps the cluster within the
7.7 GB that Docker has. The node image is pinned by digest and is the same value
as `K8S_NODE_IMAGE` in `versions.env`.

**2. Calico enforces NetworkPolicy, and enforcement is tested.**
A NetworkPolicy that the network plugin does not enforce is accepted and then
ignored, which fails silently. For that reason the cluster is not trusted to
enforce policy because a plugin is installed; `scripts/test_netpol.sh` checks it
by behavior. It creates a throwaway namespace with two pods (`server` and
`client`, both from the pinned nginx image) and checks three things in order:

1. With no policy, the client reaches the server.
2. After a `deny-all-ingress` policy is applied to the server, the client no
   longer reaches it.
3. After an `allow-client` rule is added, the client reaches the server again.

The third check separates a policy that selects traffic from a network that is
simply broken. A cluster that accepts policies without enforcing them fails at
check 2. The namespace is deleted when the script ends, and the exit status is
non-zero if any check fails.

Calico is installed from three manifests at the version in `versions.env`: the
custom resource definitions for Kubernetes 1.36 (`v3_projectcalico_org.yaml`),
the Tigera operator, and the default `custom-resources.yaml`. They are created
with `kubectl create`, which Calico's documentation uses because the definitions
are too large for `kubectl apply`'s annotation. The pin is deliberate: Calico's
documentation showed a newer patch release (3.33.1) when this was built, and the
version only changes when `versions.env` does.

**3. Host ports 443 and 80 are mapped to NodePorts, on this machine only.**
The node container publishes `127.0.0.1:443` to container port 30443 and
`127.0.0.1:80` to container port 30080. The nginx proxy will be exposed on those
two NodePorts in a later phase, so the public URLs need no port number.
`listenAddress` is `127.0.0.1`, so the ports are not reachable from the local
network. The three public hostnames (`iam.hospital.test`, `apps.hospital.test`
and `iam-admin.hospital.test`) resolve to `127.0.0.1` through `/etc/hosts`.

**4. The namespace applies Pod Security Standards through labels.**
`k8s/base/namespace.yaml` creates `hospital-iam` with:

| Label | Value | Effect |
|---|---|---|
| `pod-security.kubernetes.io/enforce` | `baseline` | Pods that break the baseline (privileged containers, host namespaces, host paths and similar) are rejected |
| `pod-security.kubernetes.io/warn` | `restricted` | A pod that falls short of `restricted` is admitted, and the API server returns a warning |
| `pod-security.kubernetes.io/audit` | `restricted` | The same gap is recorded as an audit annotation |

Each level also carries a `-version` label set to `v1.36`, so a later cluster
upgrade cannot change what a level means. Enforcing `baseline` and only warning on
`restricted` means every workload is written to meet `restricted` (non-root, no
privilege escalation, all capabilities dropped, the runtime's default seccomp
profile) and any gap is visible when the manifest is applied, without loosening the
namespace for a workload that needs a documented exception.

**5. A local certificate authority issues the TLS certificate.**
`k8s/base/pki.yaml` builds a chain with cert-manager. The names and domains are
fictional, and `.test` never resolves on the internet.

| Object | Kind | Role |
|---|---|---|
| `selfsigned-bootstrap` | Issuer | Signs only the CA certificate below |
| `hospital-ca` | Certificate | The root of trust: a self-signed CA, "Hospital IAM Local CA (fictional)", valid 8760 hours (one year), kept in Secret `hospital-ca` |
| `hospital-ca` | Issuer | Signs leaf certificates with that CA |
| `hospital-tls` | Certificate | The server certificate for the three public hostnames, kept in Secret `hospital-tls` |

- *Lifetime and renewal:* the server certificate lasts 2160 hours (90 days) and is
  renewed automatically 720 hours (30 days) before it expires. A short lifetime
  with automatic renewal is the renewal story that a certificate created once by
  hand does not have.
- *Keys:* both certificates use ECDSA P-256. The server certificate's
  `rotationPolicy` is `Always`, so every renewal generates a new private key.
- *Usages:* the server certificate is limited to digital signature and server
  authentication.
- *Subject Alternative Names only:* the server certificate has no Common Name. Its
  subject is empty, and the three hostnames are in the Subject Alternative Name
  extension, which the standard requires to be marked critical when the subject is
  empty. Current browsers and TLS libraries match hostnames against that extension,
  not the Common Name.

**6. The workstation trusts the CA, and only for TLS.**
The CA certificate (public part only) is exported from Secret `hospital-ca` to
`cluster-ca.pem` in the repository root, and added to the login keychain with
`security add-trusted-cert -p ssl -r trustRoot`. The `-p ssl` option limits the
trust to TLS server authentication, and the login keychain affects only this user
account. `*.pem` is in `.gitignore`, so the file is never committed, and the CA's
private key stays in the cluster Secret and is never exported.

**7. One Secret per consumer, created from `.env`.**
`scripts/create_secrets.sh` creates six Secrets, so a pod can mount only what it
needs. Keycloak never sees the PostgreSQL superuser password, and the application
never sees the administrator password.

| Secret | Keys | Used by |
|---|---|---|
| `keycloak-admin` | `KC_BOOTSTRAP_ADMIN_USERNAME`, `KC_BOOTSTRAP_ADMIN_PASSWORD` | Keycloak |
| `keycloak-db` | `KC_DB_USERNAME`, `KC_DB_PASSWORD` | Keycloak and the database initialization |
| `postgres-superuser` | `POSTGRES_PASSWORD` | PostgreSQL |
| `client-secrets` | `EHR_CLIENT_SECRET`, `WIKI_CLIENT_SECRET`, `DASHBOARD_CLIENT_SECRET` | Keycloak realm import and the sample applications |
| `app-session` | `APP_SECRET_KEY` | Sample application |
| `demo-users` | `DEMO_USER_PASSWORD` | Demo user loader |

- *Validated before anything is created:* every variable must be present and
  contain only letters, digits, `.`, `_` and `-`. If any value fails, the script
  prints which one and creates nothing. This is the same rule that Part 2, Phase 0
  adopted, because the shell and `kubectl` read other characters differently.
- *Safe to repeat:* each Secret is rendered with `--dry-run=client` and applied, so
  a second run updates the Secrets in place.
- *Values are not printed.* The script reports each Secret's name and key count.
- The database user name is fixed in the script (`keycloak`) and is not a secret.

**8. Every cluster command names its cluster.**
`scripts/k8s_env.sh`, sourced in each terminal, loads `versions.env` and `.env` and
defines `k`, a function for `kubectl --context kind-hospital-iam`. The scripts use
the same explicit context. A command therefore cannot be applied to a different
cluster that happens to be kubectl's current context.

**9. One script checks the whole phase.**
`scripts/verify_phase2.sh` is read-only apart from the throwaway namespace used by
the network test, and it uses server-side dry runs for the Pod Security checks, so
no pod is created. It reports `OK`, `WARN` or `FAIL` for each of these:

| Section | Checks |
|---|---|
| Cluster | Every node is Ready and runs the pinned Kubernetes version; host ports 443 and 80 are published by the node container |
| Network plugin | Calico reports Available; `calico-node` is ready on every node; the IP pool is `192.168.0.0/16`; `scripts/test_netpol.sh` passes |
| Namespace and Pod Security | The three labels hold the expected levels; a privileged pod is rejected; a plain pod is admitted with a `restricted` warning (a missing warning is reported as `WARN`) |
| Certificates | The three cert-manager deployments are available; both certificates are Ready; the server certificate covers every name in `PUBLIC_HOSTS`; macOS trusts it (`WARN` if not, because the trust step is a workstation action) |
| Secrets | Each of the six Secrets has exactly the expected keys, none empty |
| Nothing leaked into Git | No `.env` value of eight or more characters appears in any file Git tracks or would commit; `.env`, `cluster-ca.pem` and `kubeconfig` are ignored |
| Versions | kind, kubectl, Kubernetes, Calico and cert-manager, for the build log |

The exit status is 1 if any check fails; warnings do not fail it.

### Process

All commands run from the repository root. `scripts/k8s_env.sh` is sourced in every
new terminal, because `k` is a shell function and does not survive a restart:

```bash
. scripts/k8s_env.sh
```

1. Create the cluster. The node reports `NotReady` until a network plugin exists:

   ```bash
   kind create cluster --config k8s/cluster/kind-config.yaml
   k get nodes
   docker ps --filter name=hospital-iam-control-plane --format '{{.Ports}}'
   ```

2. Install Calico and wait until every `tigerastatus` row is Available:

   ```bash
   BASE="https://raw.githubusercontent.com/projectcalico/calico/${CALICO_VERSION}/manifests"
   k create -f "$BASE/v3_projectcalico_org.yaml"
   k create -f "$BASE/tigera-operator.yaml"
   k create -f "$BASE/custom-resources.yaml"
   k get tigerastatus
   k get nodes
   k get ippools
   ```

3. Prove that policy is enforced:

   ```bash
   bash scripts/test_netpol.sh
   ```

4. Create the namespace and probe Pod Security with server-side dry runs:

   ```bash
   k apply -f k8s/base/namespace.yaml
   k -n hospital-iam run pss-privileged --image="$NGINX_IMAGE" --dry-run=server \
     --overrides='{"spec":{"containers":[{"name":"pss-privileged","image":"'"$NGINX_IMAGE"'","securityContext":{"privileged":true}}]}}'
   k -n hospital-iam run pss-plain --image="$NGINX_IMAGE" --dry-run=server
   ```

5. Install cert-manager, then create the CA and the server certificate. The
   certificates need cert-manager's definitions, so they come second:

   ```bash
   k apply -f "https://github.com/cert-manager/cert-manager/releases/download/${CERT_MANAGER_VERSION}/cert-manager.yaml"
   k -n cert-manager wait --for=condition=Available deployment --all --timeout=240s
   k apply -k k8s/base
   k -n hospital-iam wait --for=condition=Ready certificate/hospital-ca certificate/hospital-tls --timeout=120s
   ```

6. Export the CA certificate and trust it on the workstation:

   ```bash
   k -n hospital-iam get secret hospital-ca -o jsonpath='{.data.tls\.crt}' | base64 -d > cluster-ca.pem
   security add-trusted-cert -p ssl -r trustRoot -k ~/Library/Keychains/login.keychain-db cluster-ca.pem
   ```

7. Create the Secrets, then run the full check:

   ```bash
   bash scripts/create_secrets.sh
   bash scripts/verify_phase2.sh
   ```

### Issues encountered

**Docker was not running.** `kind create cluster` stopped with "failed to get docker
info", and `kubectl` reported "connection refused" on the API server's published
port. A kind node is a Docker container, so every cluster command depends on the
Docker daemon. Once Docker Desktop was running, the existing node came back with
its configuration intact, still `NotReady` because no network plugin was installed
yet.

**Calico showed `Degraded` during its first minute.** The `apiserver` and `calico`
rows of `tigerastatus` briefly reported "failed calling webhook ... connection
refused" for the `calico-webhooks` service. The operator had created the resources
before the webhook pods were listening. The messages cleared without any action, and
all rows were Available within about three minutes. A status read in the first
seconds is therefore not a verdict; the rows need to settle.

**The password check stopped the secrets script.** `scripts/create_secrets.sh`
refused to run because `DEMO_USER_PASSWORD` contained a character outside the
allowed set, and it printed "Nothing was created." The value in `.env` was replaced
with a 16-character value of letters and digits, and the script then created all six
Secrets. This is the check working as designed: a value that the shell and `kubectl`
would read differently is caught before it reaches the cluster.

**macOS's OpenSSL does not support `-ext`.** `openssl x509 -ext subjectAltName`
failed with "unknown option -ext" because macOS ships LibreSSL. The names are read
with `openssl x509 -noout -text` and `grep -A1 'Subject Alternative Name'`, which is
what `scripts/verify_phase2.sh` uses.

### Observations

- `security verify-cert` also prints "No extended validation result found" and
  "Certificate Transparency (CT) status: not verified" for the server certificate.
  Both apply to certificates from public authorities, and neither affects trust of a
  private CA.
- Calico's operator creates its own namespaces (`tigera-operator`, `calico-system`),
  and cert-manager creates `cert-manager`. All three are outside `hospital-iam`, so
  the Pod Security labels described above do not apply to them.
- The Phase 0 limitation that binding host ports 443 and 80 could not be proven in
  advance is resolved: the cluster was created with both ports published, so the
  8443 and 8080 fallback in `versions.env` was not needed.

### Verification

| Check | Result |
|---|---|
| Node | One node, `hospital-iam-control-plane`, `Ready`, Kubernetes v1.36.4 |
| Published ports | `127.0.0.1:443->30443/tcp` and `127.0.0.1:80->30080/tcp` |
| Calico | `tigerastatus` rows `apiserver`, `calico`, `goldmane`, `ippools`, `tiers` and `whisker` all Available, none Progressing or Degraded |
| Calico pods | All Running in `calico-system`: `calico-node`, `calico-typha`, `calico-kube-controllers`, two `calico-webhooks`, `csi-node-driver`, `goldmane`, `whisker` |
| IP pool | `default-ipv4-ippool`, `192.168.0.0/16`, VXLAN `CrossSubnet`, IPIP `Never` |
| Network policy test (`scripts/test_netpol.sh`) | Passed all three checks: the client reaches the server before any policy, a `deny-all-ingress` policy blocks it, and an `allow-client` rule restores access |
| Namespace labels | `enforce=baseline`, `warn=restricted`, `audit=restricted`, each with `-version=v1.36` |
| Privileged pod | Rejected: `violates PodSecurity "baseline:v1.36": privileged (container "pss-privileged" must not set securityContext.privileged=true)` |
| Plain pod | Admitted (dry run) with a `restricted:v1.36` warning naming four gaps: `allowPrivilegeEscalation`, `capabilities.drop`, `runAsNonRoot` and `seccompProfile` |
| cert-manager | Controller, webhook and cainjector deployments available; `certificates.cert-manager.io` and `issuers.cert-manager.io` definitions present |
| Issuers and certificates | Both issuers and both certificates `Ready`; Secrets `hospital-ca` and `hospital-tls` exist |
| Server certificate | Issuer `Hospital IAM Local CA (fictional)`; Subject Alternative Names `iam.hospital.test`, `apps.hospital.test`, `iam-admin.hospital.test`; valid 2026-12-08 to 2027-03-08 (90 days); empty subject, critical SAN extension |
| CA certificate | Subject `Hospital IAM Local CA (fictional)`; valid 2026-12-08 to 2027-12-08 (one year) |
| Workstation trust | `security verify-cert` for `iam.hospital.test` ends with "certificate verification successful" |
| Secrets | `keycloak-admin`, `keycloak-db`, `postgres-superuser`, `client-secrets`, `app-session` and `demo-users` exist, each with the keys in the table above and no empty value |
| Files kept out of Git | `cluster-ca.pem` is ignored (`*.pem`), `.env` is ignored, and neither appears in `git status` |
| Whole-phase check (`scripts/verify_phase2.sh`) | Every check `OK` in all six sections (Cluster, Network plugin, Namespace and Pod Security, Certificates, Secrets, Nothing leaked into Git): `0 failure(s), 0 warning(s)`. The same run confirmed that no `.env` value appears in a file Git would commit and that this Mac trusts the certificate |
| Versions reported by the check | kind v0.33.0, kubectl v1.36.1, Kubernetes v1.36.4, Tigera operator v1.44.0 (installing Calico v3.33.0), cert-manager v1.21.3 |

### State at the end of Part 2, Phase 2

```
hospital-iam/
  versions.env              adds KIND_CLUSTER_NAME and NAMESPACE
  k8s/
    cluster/kind-config.yaml    one node, no default CNI, host ports 443 and 80
    base/namespace.yaml         Pod Security labels
    base/pki.yaml               local CA and server certificate
    base/kustomization.yaml     applies the two files above
    overlays/local/             empty until later phases
  scripts/
    k8s_env.sh              loads versions and secrets, defines k
    test_netpol.sh          proves NetworkPolicy enforcement
    create_secrets.sh       creates the six Secrets from .env
    verify_phase2.sh        checks everything above
```

In the cluster: the `kube-system`, `tigera-operator`, `calico-system` and
`cert-manager` namespaces with their components, and the `hospital-iam` namespace,
which holds two issuers, two certificates and eight Secrets (the six above plus
`hospital-ca` and `hospital-tls`) and no running workload. The Phase 1 images are
still only in the local Docker daemon.

### Limitations

- The server certificate is not yet served by anything, so the browser's lock has
  not been observed. Trust is verified with macOS's `security verify-cert`; the
  browser check belongs to the phase that adds the nginx proxy.
- The CA lasts one year, and its private key exists only in the cluster Secret
  `hospital-ca`. Deleting and recreating the cluster creates a new CA, which must
  be exported and trusted again; the previous entry is removed with
  `security remove-trusted-cert cluster-ca.pem`. Trust is granted on one
  workstation only, and the certificates are for `.test` names.
- Kubernetes Secrets are base64-encoded, not encrypted, and this cluster is not
  configured to encrypt them at rest. That is acceptable for a local lab with fictional data; a
  real deployment would encrypt Secrets at rest or use an external secrets manager.
- `scripts/create_secrets.sh` passes each value to `kubectl` as an argument, so the
  value is visible in the process list of the workstation while the command runs.
  That is acceptable on a single-user machine and would not be on a shared one.
- The cluster has one node and no persistent storage configured by this project. It
  lives inside a Docker container, so it stops when Docker stops and is lost if the
  node container is deleted.
- Calico is pinned at v3.33.0 and does not update by itself. Security patches
  arrive when `versions.env` is changed.
- Whether the official PostgreSQL image can run under the `restricted` level, or
  needs a documented exception, is decided when the database is deployed.

---

## Part 2, Phase 3: PostgreSQL and Keycloak on Kubernetes

### Goal

Run the identity database and Keycloak as two separate workloads in the cluster, with
data that survives pod restarts and the hospital realm imported on first start. The
sample applications, the nginx proxy and the network policies come in the next phase.

### Environment

| Item | Value |
|---|---|
| Date | 2026-12-08 |
| Cluster | As built in Part 2, Phase 2 (Kubernetes v1.36.4, Calico v3.33.0) |
| Keycloak | 26.7.4, image `hospital-iam-keycloak:0.7.0` (built locally, loaded into the node) |
| PostgreSQL | 17.12, pinned by digest (`POSTGRES_IMAGE` in `versions.env`) |
| Workloads | StatefulSet `postgres`, Deployment `keycloak`, both in namespace `hospital-iam` |

### Decisions

**1. PostgreSQL is a StatefulSet with its own volume.**
`k8s/base/postgres.yaml` defines a ConfigMap, a Service and a StatefulSet.

- *One replica, one 5 Gi claim.* `volumeClaimTemplates` creates `data-postgres-0`
  from the cluster's default StorageClass. The claim outlives the pod, so a deleted
  pod comes back to the same data.
- *`PGDATA` is a subdirectory of the volume* (`/var/lib/postgresql/data/pgdata`). The
  root of a volume can contain a `lost+found` directory, which makes initialization
  fail.
- *A ClusterIP Service named `postgres`* gives Keycloak a stable name and port 5432.
- *Resources:* requests of 100m CPU and 256 Mi, limits of 500m CPU and 512 Mi.
- *Probes:* `pg_isready` against `127.0.0.1` over TCP, for startup, readiness and
  liveness. During first-time initialization the image runs a temporary server that
  listens on a socket only, so a TCP check passes only when the real server is up,
  after the init script has finished.

**2. Keycloak gets its own database role, not the superuser.**
The server's superuser is `postgres`, with its password from Secret
`postgres-superuser`. Keycloak never uses it. A script in ConfigMap `postgres-init`
(`10-keycloak-role.sh`) runs once, when the data directory is first initialized, and
creates:

- a login role named by `KC_DB_USERNAME` with the password from `KC_DB_PASSWORD`
  (both from Secret `keycloak-db`), with `NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION`, and
- the database `keycloak`, owned by that role.

The role name and password are passed to `psql` as variables and quoted by `psql`,
so they are handled correctly whatever they contain. Because the script runs only
when the data directory is new, changing `KEYCLOAK_DB_PASSWORD` later does not change
the role's password; that is listed under limitations.

**3. Both workloads meet the `restricted` Pod Security level without an exception.**
An exception for the official PostgreSQL image would have had to name the exact setting
and the reason, and none was needed.

- PostgreSQL runs as user 999, the `postgres` user inside the image, from the start.
  The image's entrypoint therefore never needs root. `fsGroup: 999` makes the volume
  writable for that user.
- Keycloak runs as user 1000, the image's own user.
- Both pods set `runAsNonRoot`, the runtime's default seccomp profile,
  `allowPrivilegeEscalation: false` and all capabilities dropped, and neither mounts a
  Kubernetes API token (`automountServiceAccountToken: false`), because neither calls
  the API.
- Root filesystems are not read-only. That is listed under limitations.

**4. Keycloak is one replica, and a new version never overlaps an old one.**
`k8s/base/keycloak.yaml` defines a Deployment and a Service.

- *Strategy `Recreate`.* A new Keycloak version migrates the database schema on its
  first start, so two versions must never run against the database at once. The
  old pod is removed before the new one starts.
- *The image's own start command is used* (`start --optimized --import-realm` and the
  success-event option). The manifest sets no command or arguments, so the image
  stays generic and all configuration is supplied at runtime.
- *The image is local.* `hospital-iam-keycloak:0.7.0` is built on the workstation and
  loaded into the node with `kind load docker-image`. Its pull policy is
  `IfNotPresent`, so the node never tries to pull it from a registry.
- *Resources:* requests of 500m CPU and 1 Gi, limits of 2 CPU and 1536 Mi. Keycloak
  sizes its Java heap from the memory limit, so a container killed with the reason
  `OOMKilled` needs a higher limit; `scripts/verify_phase3.sh` reports it.

**5. Keycloak is configured entirely through its environment.**

| Setting | Source | Purpose |
|---|---|---|
| `KC_DB_URL` | Manifest | `jdbc:postgresql://postgres:5432/keycloak`, the Service name |
| `KC_DB_USERNAME`, `KC_DB_PASSWORD` | Secret `keycloak-db` | The non-superuser role |
| `KC_HOSTNAME` | Manifest | `https://iam.hospital.test`, the public address that browsers see |
| `KC_HOSTNAME_ADMIN` | Manifest | `https://iam-admin.hospital.test`, the admin console's own hostname |
| `KC_HOSTNAME_BACKCHANNEL_DYNAMIC` | Manifest | A request made through an internal name gets token and key endpoints on that name, while the issuer and browser endpoints stay public |
| `KC_HTTP_ENABLED` | Manifest | `true`: TLS ends at the nginx proxy, so Keycloak serves plain HTTP inside the cluster |
| `KC_PROXY_HEADERS` | Manifest | `xforwarded`: Keycloak trusts the proxy's `X-Forwarded-*` headers |
| `EHR_CLIENT_SECRET`, `WIKI_CLIENT_SECRET`, `DASHBOARD_CLIENT_SECRET` | Secret `client-secrets` | Fill the `${...}` placeholders in the realm file at import |
| `KC_BOOTSTRAP_ADMIN_USERNAME`, `KC_BOOTSTRAP_ADMIN_PASSWORD` | Secret `keycloak-admin` | The bootstrap administrator, created on the first start |

The Secrets are mounted with `envFrom`; each Secret's keys are already named as the
environment variables. Trusting `X-Forwarded-*` headers is safe only if nothing but
the proxy can reach Keycloak, which is what the network policies of the next phase
enforce. Until then, any pod in the cluster can reach it.

**6. Probes use the management port, and the Service does not expose it.**
Keycloak serves `/health/started`, `/health/ready` and `/health/live` on port 9000.

- The startup probe allows five minutes (60 checks, 5 seconds apart), because the
  first start creates the schema and imports the realm. Liveness and readiness begin
  only after it succeeds, so Kubernetes does not restart the pod mid-import.
- Service `keycloak` exposes port 8080 only. Port 9000 is reachable by the kubelet's
  probes and by an explicit `kubectl port-forward`, and is never to be exposed
  through the proxy.

**7. The realm's clients are registered for HTTPS.**
`seed_clients.py --base-url https://apps.hospital.test` rewrote the three clients, so
the redirect address of each is exactly `https://apps.hospital.test/<app>/callback`,
and the root and post-logout addresses are on the same host. Nothing else in the
realm file changed: nine lines were replaced, three per client. The realm file is
baked into the image, so the change produced a new tag, `0.7.0`.

**8. The realm import is a bootstrap step, and later changes are made another way.**
Keycloak imports the realm file only when the realm does not exist. On any later
start it logs that the realm already exists and skips the import. Rebuilding the
image with an edited realm file therefore changes nothing in a running system. Changes
to a live realm follow this policy:

- *Day-to-day changes* (a role mapping, a policy value, a client setting) are made in
  the Keycloak admin console by an authorized administrator. Each change is recorded
  in the admin events.
- *The file in Git is kept in step* by exporting the live realm on a schedule and
  reviewing the difference. The file describes what a new environment starts with; the
  running realm is the authority for an existing one.
- *Deleting the realm and importing it again* is reserved for non-production
  environments, because it destroys the users, group memberships and authenticator
  enrollments.

**9. Demo users are loaded after Keycloak is ready, as in Part 2, Phase 1.**
`keycloak/demo/load_demo_users.py` runs on the workstation against a port-forward
(`KEYCLOAK_URL=http://localhost:18080`). The admin REST API works through `localhost`
even though the public hostname is fixed, because the issuer is the configured
public address whatever address the request used. The admin console does not: with an
admin hostname set, it redirects to `iam-admin.hospital.test`, which the proxy serves
in the next phase.

**10. Two scripts check the phase.**

- `scripts/test_restart_persistence.sh [postgres|keycloak|all]` deletes a pod and
  checks that data written beforehand is still there when the replacement is Ready.
  For PostgreSQL it writes a row to a scratch database; for Keycloak it creates a
  scratch user through the admin API. Scratch objects are removed at the end.
- `scripts/verify_phase3.sh` is read-only and runs these checks:

| Section | Checks |
|---|---|
| Manifests and pinned images | Both images match `versions.env`; a server-side dry run of both manifests produces no `restricted` Pod Security warning |
| PostgreSQL | StatefulSet ready; claim `Bound` at 5Gi; ClusterIP Service on 5432; role `keycloak` has no superuser, create-database, create-role or replication right; the database is owned by that role; resource limits set |
| Keycloak workload | Strategy `Recreate`, 1/1 ready; Service exposes only 8080; no restart and no `OOMKilled`; the node holds the image; no "Updating the configuration" message in the log; the realm import message |
| Through a temporary port-forward | The three health endpoints report UP; the discovery document's issuer is `https://iam.hospital.test/realms/hospital`; the administrator signs in; the six roles, six groups and three clients exist; each client's redirect address is the HTTPS one; each group carries exactly one hospital role; every loaded demo user's effective roles and enabled state match their group; the only role connected to the `keycloak` database is `keycloak` |

### Process

All commands run from the repository root, with `. scripts/k8s_env.sh` sourced in each
terminal (Part 2, Phase 2).

1. Register the clients for HTTPS and build and load the image:

   ```bash
   python3 keycloak/scripts/seed_clients.py keycloak/realm/hospital-realm.json --base-url https://apps.hospital.test
   docker build -t "$KEYCLOAK_LOCAL_IMAGE" ./keycloak
   kind load docker-image "$KEYCLOAK_LOCAL_IMAGE" --name "$KIND_CLUSTER_NAME"
   ```

   If Docker's image store prevents `kind load docker-image` from working, the image is
   saved with `docker save --platform linux/arm64 -o /tmp/kc.tar "$KEYCLOAK_LOCAL_IMAGE"`
   and loaded with `kind load image-archive /tmp/kc.tar --name "$KIND_CLUSTER_NAME"`.

2. Deploy PostgreSQL and check its restart behavior before Keycloak exists:

   ```bash
   k apply -f k8s/base/postgres.yaml
   k -n hospital-iam rollout status statefulset/postgres --timeout=240s
   bash scripts/test_restart_persistence.sh postgres
   ```

3. Deploy Keycloak and watch the first start:

   ```bash
   k apply -f k8s/base/keycloak.yaml
   k -n hospital-iam rollout status deployment/keycloak --timeout=420s
   k -n hospital-iam logs deploy/keycloak --tail=-1 | grep -E "Updating the configuration|Initializing database schema|Realm 'hospital' imported"
   ```

4. Reach Keycloak without the proxy through a port-forward, which stays open in a
   second terminal and has to be started again whenever the pod is replaced:

   ```bash
   k -n hospital-iam port-forward deploy/keycloak 18080:8080 19000:9000
   ```

5. Load the demo users, then run the restart test and the check:

   ```bash
   set -a; . ./.env; set +a
   KEYCLOAK_URL=http://localhost:18080 python3 keycloak/demo/load_demo_users.py
   bash scripts/test_restart_persistence.sh keycloak
   bash scripts/verify_phase3.sh
   ```

The realm-import behavior (decision 8) was checked with a throwaway copy of the
`keycloak/` directory whose realm file had a changed `displayName`. It was built as a
separate tag, set on the Deployment, observed, and then replaced by the real image and
removed. The repository was not touched.

### Issues encountered

**A port-forward does not follow a replaced pod.** `kubectl port-forward deploy/keycloak`
attaches to the one pod that exists when it starts. After the Deployment replaced that
pod, the forward was left pointing at a pod that no longer existed, and requests to its
local ports returned no response at all (HTTP status 000). The forward has to be stopped
and started again after every pod replacement. `scripts/test_restart_persistence.sh` and
`scripts/verify_phase3.sh` start their own forwards, on different local ports from the
interactive one, for that reason.

### Observations

- The realm file in the image changed and the realm did not. After the Deployment ran an
  image whose realm file carried a different display name, the live realm still reported
  `Hospital IAM (Fictional)`, and the log read `Realm 'hospital' already exists. Import
  skipped`.
- Keycloak's first start performs the schema creation and the import; the log shows
  `Initializing database schema` and `Realm 'hospital' imported`, and does not show
  "Updating the configuration", which is how an implicit rebuild would appear.

### Verification

| Check | Result |
|---|---|
| Manifests and `versions.env` | Both workload images match the pinned values; a server-side dry run of both manifests produced no Pod Security warning |
| PostgreSQL workload | StatefulSet ready (1/1); claim `data-postgres-0` `Bound`, 5Gi; Service is a ClusterIP on 5432; memory limit 512 Mi |
| Database role | `keycloak` is not a superuser and cannot create databases or roles or replicate; database `keycloak` is owned by it; it is the only role connected to that database |
| PostgreSQL pod deleted | A replacement pod became Ready on its own, and a row written to a scratch database beforehand was present afterward |
| Keycloak workload | Strategy `Recreate`, 1/1 ready; Service exposes port 8080 only; no container restart; the node holds `hospital-iam-keycloak:0.7.0`; no rebuild at start |
| Health endpoints (management port 9000) | `/health/started`, `/health/ready` and `/health/live` all report UP |
| Discovery document | Issuer `https://iam.hospital.test/realms/hospital` |
| Realm contents | Six roles (`nurse`, `physician`, `scheduler`, `report-analyst`, `compliance-auditor`, `it-admin`), six groups and three clients; every client's redirect address is `https://apps.hospital.test/<app>/callback`; each group carries exactly one hospital role |
| Administrator | Signs in through the port-forward with the values from `.env` |
| Realm import after day one | An image with a changed realm file did not change the live realm; the log reports the import as skipped |
| Demo users | Nine created; effective roles and enabled state of all nine match their groups (`former.employee` is disabled) |
| Keycloak pod deleted | `scripts/test_restart_persistence.sh keycloak`: five checks passed. A replacement pod became Ready on its own and a scratch user created beforehand was still there |
| Whole-phase check (`scripts/verify_phase3.sh`) | Every check `OK`: `0 failure(s), 0 warning(s)` |

### State at the end of Part 2, Phase 3

```
hospital-iam/
  versions.env              adds KEYCLOAK_LOCAL_IMAGE
  keycloak/realm/hospital-realm.json   clients registered for https://apps.hospital.test
  k8s/base/
    postgres.yaml           ConfigMap postgres-init, Service and StatefulSet postgres
    keycloak.yaml           Deployment and Service keycloak
    kustomization.yaml      now lists all four manifests
  scripts/
    test_restart_persistence.sh
    verify_phase3.sh
```

In the cluster, the `hospital-iam` namespace now also holds the StatefulSet `postgres`
with its volume claim `data-postgres-0`, the Deployment `keycloak`, their Services, the
ConfigMap `postgres-init`, and the `hospital` realm with its nine fictional users. The
sample application and the nginx proxy are not deployed.

### Limitations

- Nothing restricts which pods can reach PostgreSQL or Keycloak. Keycloak trusts
  `X-Forwarded-*` headers, which is safe only when the proxy is the sole way in. Network
  policies, and tests that prove them, come in the next phase.
- Traffic inside the cluster is plain HTTP and plain PostgreSQL protocol. TLS ends at the
  proxy, and the gap for pod-to-pod traffic belongs in the requirements mapping.
- The admin console is not reachable until the proxy serves `iam-admin.hospital.test`.
  Until then the admin REST API through a port-forward is the only administrative path.
- The database role's password is set once, when the volume is first initialized.
  Changing `KEYCLOAK_DB_PASSWORD` afterward requires changing the role's password inside
  the database or recreating the volume, which destroys the data.
- Inside the PostgreSQL pod, local connections are trusted without a password, so anyone
  who can run `kubectl exec` into `postgres-0` has full database access. Who may exec is
  decided by the cluster roles of the hardening phase.
- Neither workload has a read-only root filesystem. Both pods drop all capabilities and
  run as non-root, and tightening the filesystems is left to the hardening phase.
- The identity data lives on a volume on the node's disk, in the same failure domain as
  the node, and nothing backs it up yet. Backup and restore come in Phase 5.
- Both workloads run one replica, so a pod restart is a brief outage of sign-in or of the
  database.
- Keycloak creates the bootstrap administrator only when no administrator exists, that
  is, on the first start. A later change to `KC_BOOTSTRAP_ADMIN_PASSWORD` in the Secret
  does not change the existing account.
- The realm file now registers HTTPS addresses for the sample applications, so the
  container flow of Part 2, Phase 1, which serves them at `http://localhost:5050`, no
  longer matches it (see the README).

---

## Part 2, Phase 4: Sample application, TLS proxy and network isolation

### Goal

Put the sample applications and the nginx reverse proxy in the cluster, so that the whole
system is reached over HTTPS under three hostnames, and restrict the network so that nginx
is the only way in. Then prove it: single sign-on with multi-factor authentication through
the proxy, the role matrix enforced over HTTPS, the isolation of each workload, and the
time it takes for a revoked account to lose access.

### Environment

| Item | Value |
|---|---|
| Date | 2026-12-11 |
| Cluster | As built in Part 2, Phases 2 and 3 (Kubernetes v1.36.4, Calico v3.33.0) |
| Sample application | Image `hospital-iam-app:0.6.0`, the image built in Part 2, Phase 1, unchanged (Python 3.13.18, gunicorn 27.0.1) |
| nginx | `nginxinc/nginx-unprivileged:1.30.6-alpine`, pinned by digest (`NGINX_IMAGE` in `versions.env`); the server reports nginx 1.30.6 |
| New workloads | Deployments `sample-app` and `nginx` in namespace `hospital-iam` |
| Public hostnames | `iam.hospital.test`, `apps.hospital.test`, `iam-admin.hospital.test`, resolved to `127.0.0.1` through `/etc/hosts` |

### Decisions

**1. The sample application is one Deployment, running the Phase 1 image.**
`k8s/base/app.yaml` defines a Deployment and a ClusterIP Service named `sample-app` on
port 5050. The application code was not changed: the image already took its addresses
from the environment (Part 2, Phase 1), so the tag `hospital-iam-app:0.6.0` is recorded
as `APP_LOCAL_IMAGE` in `versions.env` and loaded into the node.

| Setting | Source | Purpose |
|---|---|---|
| `APP_BASE_URL` | Manifest | `https://apps.hospital.test`: the address browsers use; it is the redirect address sent to Keycloak and makes the session cookie `Secure` |
| `KEYCLOAK_ISSUER` | Manifest | `https://iam.hospital.test/realms/hospital`: the issuer that tokens carry |
| `KEYCLOAK_DISCOVERY_URL` | Manifest | `http://keycloak:8080/realms/hospital/.well-known/openid-configuration`: where the application itself fetches the discovery document |
| `PROXY_HOPS` | Manifest | `1`: trust exactly one proxy's `X-Forwarded-*` headers |
| `EHR_CLIENT_SECRET`, `WIKI_CLIENT_SECRET`, `DASHBOARD_CLIENT_SECRET` | Secret `client-secrets` | The three clients' secrets |
| `APP_SECRET_KEY` | Secret `app-session` | Signs the session cookie |

- *The application talks to Keycloak over the cluster's own address.* It fetches the
  discovery document, and later exchanges codes and reads keys, at
  `http://keycloak:8080`. Because Keycloak runs with `KC_HOSTNAME_BACKCHANNEL_DYNAMIC`
  (Part 2, Phase 3), a request made that way gets token and key endpoints on that address
  while the issuer stays public, so the ID token's issuer still matches `KEYCLOAK_ISSUER`.
  The application therefore needs neither the public name nor the local CA.
- *One replica, strategy `Recreate`.* Login sessions are held in the process's memory, so
  a second pod would sign users out at random, and a surge pod would briefly run beside
  the old one.
- *Meets `restricted` and has a read-only root filesystem.* It runs as the image's
  numeric user 10001, with `runAsNonRoot`, the runtime's default seccomp profile,
  `allowPrivilegeEscalation: false`, all capabilities dropped and no Kubernetes API token.
  The only writable places are `/tmp`, an `emptyDir` limited to 64 Mi, and `/dev/shm`,
  where gunicorn keeps its worker heartbeat files (the image's start command); the image
  writes no bytecode.
- *Probes* request `/healthz` for readiness and liveness. Resources: requests of 50m CPU
  and 128 Mi, limits of 500m CPU and 256 Mi.

**2. nginx is an unprivileged, read-only Deployment configured from ConfigMaps.**
`k8s/base/nginx.yaml` defines two ConfigMaps, a Deployment and a Service.

- *The image is `nginx-unprivileged`,* which runs as user 101 and listens on the
  unprivileged ports 8443 (HTTPS) and 8080 (HTTP). The Deployment sets `runAsNonRoot`,
  seccomp, `allowPrivilegeEscalation: false`, all capabilities dropped,
  `readOnlyRootFilesystem: true` and no API token. The writable places are `/tmp`
  (`emptyDir`, 64 Mi), which holds the pid file and nginx's temporary files, and the log
  paths, which the image links to standard output and standard error.
- *The configuration replaces the image's `nginx.conf` and its `conf.d` directory.* The
  ConfigMap `nginx-conf` holds `nginx.conf`, the site file `hospital.conf` and a shared
  `proxy-params.conf`. The same ConfigMap is mounted twice, because nginx includes every
  `*.conf` file in `conf.d` and that directory must hold only the site file. Replacing
  `nginx.conf` makes the logging entirely this project's (decision 4); the image's
  default configuration logs the full request line.
- *Resources:* requests of 50m CPU and 64 Mi, limits of 500m CPU and 256 Mi. Probes
  request `/healthz` on port 8080.
- *Plain HTTP, port 8080.* A request for an unknown host name gets no answer (the
  connection is closed). The three public names are redirected to the same address over
  HTTPS with status 301. `/healthz` answers the kubelet's probes, which arrive with the
  pod's address as the host name and so reach the default server.
- *Forwarding.* Every proxied request carries `Host`, `X-Forwarded-Proto: https`,
  `X-Forwarded-Host`, `X-Forwarded-Port: 443` and `X-Forwarded-For`. The last is set to
  the address nginx saw, not appended to whatever the client sent, so a client cannot
  choose the address that Keycloak records. Connections to the two upstreams (`keycloak:8080`
  and `sample-app:5050`) are kept alive.
- *Buffers.* `proxy_buffer_size 128k`, `proxy_buffers 4 256k` and
  `proxy_busy_buffers_size 256k`: Keycloak's responses carry large cookies and long
  redirect addresses, and the default buffers produce `502 Bad Gateway` during sign-in.
- *`server_tokens off`,* so the `Server` header reads `nginx` with no version.

**3. TLS ends at nginx, with the certificate cert-manager issues.**
The Secret `hospital-tls` (Part 2, Phase 2) is mounted at `/etc/nginx/tls`, read-only,
with file mode 0440 and `fsGroup: 101` so that the unprivileged user can read the key.

- Protocols are TLS 1.2 and 1.3. The cipher list for TLS 1.2 is ECDHE with AES-GCM or
  ChaCha20-Poly1305 only; server cipher preference is off; session tickets are off.
- A request whose TLS server name is not one of the three is refused during the
  handshake (`ssl_reject_handshake`), so the proxy never presents a certificate for an
  unexpected name.
- *Strict-Transport-Security* `max-age=31536000` is sent on all three names, without
  `includeSubDomains`. Keycloak sends its own copy of the header, so `proxy_hide_header`
  removes it and nginx adds the single header the browser sees.
- The applications' name also sends `Content-Security-Policy` (`default-src 'none';
  style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'`, which fits pages
  that have inline styles and no scripts, images or forms), `X-Content-Type-Options:
  nosniff` and `Referrer-Policy: no-referrer`. Keycloak's own security headers
  (`X-Frame-Options`, its content security policy) pass through unchanged.

**4. The request log leaves out query strings.**
The log format is `time, client address, host, method and path, status, bytes, duration,
user agent`. It records the path (`$uri`) and never the query string, because the query
string of `/<app>/callback` carries a one-time authorization code and the query string of
a sign-out request carries the user's ID token (`id_token_hint`). The log goes to standard
output, where `kubectl logs` reads it. The client address in each line is the address
that nginx saw, which is also the one passed to Keycloak (decision 2).

**5. Keycloak is served under two names, and only the admin name reaches the administration side.**

- *`iam.hospital.test`* proxies to Keycloak for the sign-in pages and the OpenID Connect
  endpoints. `/admin/` (the administration console and the admin REST API) and the
  master realm (`/realms/master`) answer 404 on this name.
- *`iam-admin.hospital.test`* proxies everything to Keycloak but only for the addresses
  listed in the ConfigMap `nginx-admin-allow`; any other address gets 403. The list is
  `127.0.0.1` and `172.16.0.0/12`, the range Docker assigns to its networks, where a
  connection from the workstation appears to come from (the observed address is in the
  observations). Pods are in `192.168.0.0/16` and are outside it. In a real deployment the
  list holds the hospital's administrative network. It is a separate ConfigMap so that it
  can change without touching the rest of the configuration.
- *The applications* are served on `apps.hospital.test` and proxied to `sample-app`.

**6. The master realm's Frontend URL is set to the admin name.**
Keycloak creates the master realm itself, so the realm file imported at start does not
cover it. By default the master realm's sign-in pages post their forms to the public name
(`KC_HOSTNAME`). With `/realms/master` refused on that name (decision 5), an administrator
signing in at `iam-admin.hospital.test` would be sent to a page that does not exist.
Setting the master realm's Frontend URL to `https://iam-admin.hospital.test` makes every
master-realm page and token use the admin name, and the hospital realm is unaffected.
`scripts/set_admin_frontend_url.py` sets it through the admin API, changes nothing if the
value is already correct, and has a `--check` mode. The value is stored in the database,
so it is part of a database backup. Admin tokens obtained through the port-forward keep
working: the scripts of the earlier phases sign in the same way.

**7. Only nginx is exposed, and only on the workstation's loopback address.**
Service `nginx` is a `NodePort` on 30443 (HTTPS) and 30080 (HTTP). The kind
configuration of Part 2, Phase 2 publishes them on `127.0.0.1:443` and `127.0.0.1:80`.
`externalTrafficPolicy: Local` keeps the address of the connecting client instead of
replacing it with the node's, so the proxy and, through it, Keycloak's audit log see where
a connection came from. Every other Service is a ClusterIP.

**8. Network policies deny all ingress and open each path by label and port.**
`k8s/base/networkpolicies.yaml` defines five policies in `hospital-iam`.

| Policy | Pods it protects | Allowed in |
|---|---|---|
| `default-deny-ingress` | every pod | nothing |
| `allow-nginx-from-anywhere` | nginx | TCP 8443 and 8080 from any source (connections arrive through the node port from outside the cluster) |
| `allow-app-from-nginx` | sample-app | TCP 5050 from nginx |
| `allow-keycloak-from-nginx-and-app` | keycloak | TCP 8080 from nginx and from sample-app |
| `allow-postgres-from-keycloak` | postgres | TCP 5432 from keycloak |

- Policies are additive: a connection is allowed if any policy that selects the
  destination allows it. Selection is by the label `app.kubernetes.io/name`.
- *No rule is needed for the kubelet's probes.* Probes come from the node itself, and
  Calico always lets a node reach the pods that run on it. After the policies were applied,
  both new pods and the two older ones stayed Ready with no restart. Keycloak's management
  port 9000 has no rule, so only the kubelet reaches it.
- *`kubectl port-forward` and `kubectl exec` are not affected,* because they do not
  create connections between pods. The scripts of the earlier phases, and the admin
  access of the tests below, work through a port-forward after the policies are applied.
  Who may use them is a matter of Kubernetes roles (limitations).
- *Only ingress is restricted.* Egress stays open (limitations).
- The comments in `networkpolicies.yaml` state the allowed paths, so that a later change
  starts from the intended picture.

**9. `scripts/test_isolation.sh` proves the policies by trying to break them.**
It opens connections from the real nginx and sample-app pods (through `kubectl exec`) and
from a throwaway pod that no rule favours, and compares each result with the table above.
Every "blocked" result is a timeout of a few seconds. The throwaway pod meets `restricted`,
uses the pinned nginx image and is deleted when the script ends. The script ends with a
few requests from that pod to nginx.

| Source | Destination | Expected |
|---|---|---|
| nginx | keycloak:8080 | open |
| nginx | sample-app:5050 | open |
| nginx | postgres:5432 | blocked |
| nginx | keycloak:9000 | blocked |
| sample-app | keycloak:8080 | open |
| sample-app | postgres:5432 | blocked |
| sample-app | keycloak:9000 | blocked |
| outsider | keycloak:8080, sample-app:5050, postgres:5432, keycloak:9000 | blocked |
| outsider | nginx:8443 | open |
| outsider | admin name through nginx | HTTP 403 (address outside the allow-list) |
| outsider | public name, `/realms/hospital/.well-known/openid-configuration` | HTTP 200 |
| outsider | public name, `/admin/` | HTTP 404 |
| outsider | unknown host name on port 8080 | no answer |

Each kind of source has an "open" result alongside its "blocked" ones, so a probe method
that cannot connect at all would fail the test instead of passing it.

**10. `scripts/test_sso.py` signs in the way a browser does.**
It uses only the Python standard library and has three subcommands. HTTPS is verified
against the local CA (`cluster-ca.pem`). Test users are named `zz.<purpose>.<role>`, are
created through the Keycloak admin API (over the script's own port-forward, so the tests
do not depend on the proxy they exercise) and are removed when the script ends, including
after a failure; leftovers from an earlier run are removed first. Their creation and
deletion appear in the realm's admin events like any other administration.

- *`grid`.* One test user per role signs in through `https://apps.hospital.test/ehr/` and
  completes what Keycloak asks: the password, enrollment of an authenticator (the script
  reads the secret from the enrollment page and computes the six-digit code, RFC 6238
  with SHA-1 and a 30-second step, and never reuses a code within a step) and the forced
  change of the temporary password (to a new random one, because the password history
  rejects reuse). It then checks, for each role:
  1. the sign-in steps were exactly password, enrollment, password change;
  2. the wiki and the dashboard open with no further sign-in (single sign-on);
  3. each of the 13 pages of the three applications opens with HTTP 200 where
     `docs/role-matrix.md` allows the role and returns 403 where it does not, and the
     application's home page lists the same pages as allowed.

  For `nurse` it also signs out of the EHR and checks that Keycloak's session ended. At
  the end it compares the client address in Keycloak's `LOGIN` events with the address
  nginx logged. The expected matrix is written out in the script, independently of the
  application's code, so the test is a second opinion; it was also run against a
  deliberately wrong matrix and fails on it.
- *`admin`.* The bootstrap administrator signs in at the admin name with the same
  authorization-code request the administration console makes (with PKCE), checks that
  the master realm's form posts to the admin name, obtains a token through the admin name,
  calls the admin REST API through the proxy, and checks that the public name answers 404
  for the console, the API and the master realm's sign-in endpoint.
- *`revocation`.* See decision 11.

**11. A revoked account keeps access for up to one token lifespan; restarting the application ends it at once.**
Each application keeps its own login session and ends it when the ID token expires, which
is the realm's access token lifespan (300 seconds). It does not ask Keycloak in between,
and the sample applications do not implement back-channel logout. Disabling an account and
ending its Keycloak sessions stops every new sign-in immediately, but a session an
application already holds lasts until its token expires. Three levers shorten that:

- *Restarting the application* discards its in-memory sessions, so the next request of
  every user goes to Keycloak. Other users sign in again silently through their Keycloak
  session; the revoked user cannot. It is immediate and signs everyone out of the three
  applications for a moment.
- *A shorter token lifespan* narrows the window for everyone at the cost of more frequent
  silent redirects to Keycloak. It is a realm setting and was not changed.
- *Back-channel logout* would make Keycloak tell each application to end the session; it
  is not implemented in the proof-of-concept applications.

`test_sso.py revocation` measures the first two. Case A signs a test user in to the three
applications, disables the account, ends its Keycloak sessions, and requests the EHR every
5 seconds until Keycloak's sign-in form appears. Case B does the same for a second user and
then restarts the Deployment `sample-app`. The results are in the verification table. The
offboarding runbook uses the application restart for a removal that must take effect at
once, and states the window for one that does not.

**12. `scripts/verify_phase4.sh` checks the phase.**
It is read-only apart from the throwaway pod that `test_isolation.sh` creates and removes.
It sends HTTPS requests from the workstation to the three names, so `/etc/hosts` and
`cluster-ca.pem` must be in place.

| Section | Checks |
|---|---|
| Manifests and pinned images | Both images match `versions.env`; a server-side dry run of the three manifests produces no `restricted` Pod Security warning; the node holds the application image |
| Workloads | Both Deployments ready (1/1) with no restart; read-only root filesystem; non-root |
| Services and exposure | `nginx` is a NodePort on 30443 and 30080 with `externalTrafficPolicy: Local`; every other Service is a ClusterIP; `sample-app` exposes only 5050; the node publishes 30443 on `127.0.0.1:443` |
| Network policies | The five policies exist |
| TLS and proxy behaviour | The discovery document is served with the public issuer and the certificate verifies against the local CA; the served certificate is the one in Secret `hospital-tls`; TLS 1.2 or 1.3 is negotiated; plain HTTP redirects with 301; `/admin/`, `/admin/master/console/`, `/realms/master` and the master realm's discovery document answer 404 on the public name; the admin name answers the workstation; the master realm's issuer is the admin name; exactly one `Strict-Transport-Security` header; the `Server` header has no version; the applications' name sends the content security policy and `nosniff`; `/healthz` answers through the proxy; an unknown TLS name is refused at the handshake; port 9000 is not reachable from the workstation |
| Proxy log | No query string, authorization code, `session_code`, `state` or `id_token_hint` in the log; no errors other than refusals by the admin allow-list |
| Network isolation | Runs `scripts/test_isolation.sh` |

### Process

All commands run from the repository root, with `. scripts/k8s_env.sh` sourced in each
terminal (Part 2, Phase 2).

1. Load the application image into the node (the image exists from Part 2, Phase 1) and
   confirm it is there:

   ```bash
   kind load docker-image hospital-iam-app:0.6.0 --name "$KIND_CLUSTER_NAME"
   docker exec "${KIND_CLUSTER_NAME}-control-plane" crictl images | grep hospital-iam-app
   ```

2. Deploy the application and the proxy, before any policy, so that a failure has one
   possible cause:

   ```bash
   k apply -f k8s/base/app.yaml -f k8s/base/nginx.yaml
   k -n hospital-iam rollout status deploy/sample-app deploy/nginx --timeout=180s
   k -n hospital-iam logs deploy/nginx
   ```

3. Point the master realm at the admin name, through a port-forward kept open in a second
   terminal (`k -n hospital-iam port-forward deploy/keycloak 18080:8080`); the second run
   shows that the script is idempotent:

   ```bash
   KEYCLOAK_URL=http://localhost:18080 python3 scripts/set_admin_frontend_url.py
   KEYCLOAK_URL=http://localhost:18080 python3 scripts/set_admin_frontend_url.py
   ```

4. Check the proxy by hand, then sign in with a browser as `nina.nurse` (password,
   authenticator enrollment, new password), open the wiki and the dashboard, and open
   the admin console at `https://iam-admin.hospital.test/`:

   ```bash
   curl -sI http://iam.hospital.test/realms/hospital | head -3
   curl -s --cacert cluster-ca.pem https://iam.hospital.test/realms/hospital/.well-known/openid-configuration | python3 -m json.tool | head -4
   curl -s -o /dev/null -w '%{http_code}\n' --cacert cluster-ca.pem https://iam.hospital.test/admin/
   ```

5. Apply the network policies and test the isolation:

   ```bash
   k apply -f k8s/base/networkpolicies.yaml
   k -n hospital-iam get networkpolicy,pods
   bash scripts/test_isolation.sh
   ```

6. Run the sign-in tests, the revocation measurement and the whole-phase check:

   ```bash
   python3 scripts/test_sso.py grid
   python3 scripts/test_sso.py admin
   python3 scripts/test_sso.py revocation
   bash scripts/verify_phase4.sh
   ```

### Issues encountered

**The master realm's sign-in form posted to the public name.** The first test of the admin
sign-in, run against a local Keycloak with the same hostname settings before the cluster
deployment, showed that the form on the master realm's sign-in page had its action on
`iam.hospital.test`. With `/realms/master` refused on that name, the administrator's
sign-in ended at a 404 page. Keycloak builds the master realm's pages from `KC_HOSTNAME`
even when the request arrived on the admin name. Setting the master realm's Frontend URL
fixed it (decision 6); the page then posted to the admin name, the console loaded, and
the public name answered 404 for the same request. `test_sso.py admin` and
`verify_phase4.sh` both check it.

**The first run of the whole-phase check reported a warning for the nginx log.** The log
held two lines of the form `[error] ... access forbidden by rule, client: 192.168.x.x,
server: iam-admin.hospital.test`. They were the refusals that `test_isolation.sh`
provokes from its throwaway pod (the pod's address is in the pod range, outside the
allow-list); nginx logs a refusal by an `allow`/`deny` rule at error level. They show the
allow-list working. The check now excludes that message, so any other error still raises
the warning.

### Observations

- *The client address is the Docker network's gateway.* Keycloak's `LOGIN` events and
  nginx's log both recorded `172.18.0.1` for every sign-in from the workstation's browser
  and scripts. On this workstation, connections reach the node through Docker, so every
  one appears to come from the same address. The audit log therefore cannot tell
  workstations apart here; with a proxy that sees real client addresses it can. The
  address is inside `172.16.0.0/12`, which is why the admin name accepts the workstation.
- *Sign-in order.* For a new user Keycloak asked for the authenticator enrollment first
  and the replacement of the temporary password second.
- *Signing out of one application does not end the others.* Signing out of the EHR ended
  the Keycloak session, and the EHR asked for a sign-in again, but the wiki session stayed
  open until its own token expired (decision 11).
- *Revocation windows.* In case A the EHR was still serving the disabled user 297 seconds
  after the account was disabled and refused at 302 seconds, which is the 300-second token
  lifespan plus up to 5 seconds of polling. The user had signed in moments before, so
  this is the longest window; a user who signed in earlier loses access earlier. In case B
  access ended 4 seconds after the account was disabled, the time of the restart.
- *The image's IPv6 helper finds nothing to change.* At start the image's entrypoint
  reports that `/etc/nginx/conf.d/default.conf` does not exist, because the configuration
  replaces it; nginx then starts normally.
- *Worker processes.* `worker_processes auto` started 11 workers, the number of CPUs
  that the Docker VM has. They are small, and the memory limit is not approached.

### Verification

| Check | Result |
|---|---|
| Manifests and `versions.env` | Both images match the pinned values; a server-side dry run of the three manifests produced no Pod Security warning; the node holds `hospital-iam-app:0.6.0` |
| Workloads | `sample-app` and `nginx` ready (1/1) with no restart after the policies were applied; both with a read-only root filesystem and `runAsNonRoot` |
| Exposure | Service `nginx` is a NodePort on 30443 and 30080 with `externalTrafficPolicy: Local`; every other Service is a ClusterIP; the node publishes 30443 on `127.0.0.1:443` only |
| Network policies | Five policies exist; `scripts/test_isolation.sh`: 16 passed, 0 failed (every "open" and "blocked" result of the table in decision 9) |
| TLS | The certificate verifies against the local CA and is the one stored in `hospital-tls`; TLS 1.3 negotiated from the workstation; one `Strict-Transport-Security` header; `Server: nginx` without a version; an unknown TLS name is refused at the handshake |
| Redirect and hidden paths | Plain HTTP answers 301 to HTTPS; `/admin/`, `/admin/master/console/`, `/realms/master` and the master realm's discovery document answer 404 on the public name |
| Admin name | Answers the workstation (HTTP 302); the master realm's issuer is `https://iam-admin.hospital.test/realms/master`; refuses a pod's address with 403 |
| Management port | Keycloak's port 9000 is not reachable from the workstation or from a pod |
| Proxy log | No authorization code, `session_code`, `state` or `id_token_hint`; the only error-level lines are the two refusals described under issues |
| Browser sign-in | `nina.nurse` signed in over HTTPS without a certificate warning, the wiki and the dashboard opened with no second sign-in, the allowed and denied pages matched the role matrix, the admin console loaded at the admin name, and the public `/admin/` answered 404 |
| `test_sso.py grid` | 20 passed, 0 failed: for each of the six roles, the sign-in steps, single sign-on and all 13 pages against the role matrix; the sign-out check; Keycloak's audit address equal to nginx's (`172.18.0.1`) |
| `test_sso.py admin` | 6 passed, 0 failed |
| `test_sso.py revocation` | 4 passed, 0 failed: case A access ended 302 seconds after the account was disabled (last served at 297 s; token lifespan 300 s); case B access ended 4 seconds after, with the application restart |
| Whole-phase check (`scripts/verify_phase4.sh`) | 0 failures; the one warning of its first run is described under issues |

### State at the end of Part 2, Phase 4

```
hospital-iam/
  versions.env              adds APP_LOCAL_IMAGE
  k8s/base/
    app.yaml                Deployment and Service sample-app
    nginx.yaml              ConfigMaps nginx-conf and nginx-admin-allow, Deployment and NodePort Service nginx
    networkpolicies.yaml    default deny plus four allow policies
    kustomization.yaml      now lists all seven manifests
  scripts/
    set_admin_frontend_url.py
    test_isolation.sh
    test_sso.py
    verify_phase4.sh
```

In the cluster, the `hospital-iam` namespace now also holds the Deployments `sample-app` and
`nginx`, their Services, the ConfigMaps `nginx-conf` and `nginx-admin-allow`, and the five
NetworkPolicies. The three applications and Keycloak are reached over HTTPS through nginx
only, the administration console is reachable at `https://iam-admin.hospital.test` from
allowed addresses only, and the master realm's Frontend URL is the admin name. Backup,
upgrade and the runbooks are not done.

### Limitations

- *nginx reads its certificate only when it starts.* cert-manager renews `hospital-tls`
  30 days before it expires (60 days into its 90-day life) and updates the Secret, but a
  running nginx keeps serving the old certificate until it is reloaded or restarted. The
  renewal procedure has to include `kubectl rollout restart deploy/nginx`, or the proxy
  needs a reload mechanism; this belongs to the hardening phase and to the runbooks.
- *A browser that has seen these names remembers the HSTS header for a year,* and then
  refuses to continue past a certificate warning for them. After the cluster is
  recreated, the new local CA has to be trusted before the names are opened again.
- *Only ingress is restricted.* A compromised pod can still open connections to any
  address, including the internet. Egress policies are left to the hardening phase.
- *Policy selection is by label.* A user who can create pods in the namespace can give a
  pod the `nginx` label and gain nginx's access; and `kubectl exec` and `port-forward`
  bypass the policies altogether. Both are controlled by Kubernetes roles, which the
  hardening phase restricts.
- *Inside the cluster, nginx to the application and to Keycloak, the application to
  Keycloak and Keycloak to PostgreSQL still use unencrypted connections.* The policies
  limit who can connect, not who can read the traffic. The requirements mapping covers
  this.
- *The admin allow-list is a network control, not authentication.* On this workstation
  every connection comes from the Docker gateway, which the list admits, so the list
  distinguishes the workstation from pods and from nothing else. The administrator still
  has to sign in. The Keycloak administrator account is the bootstrap one.
- *The audit log's client address is the Docker gateway here* (observations), so it does
  not identify a workstation.
- *Revocation takes up to 5 minutes to reach an application* unless the application is
  restarted (decision 11), and signing out of one application does not sign out of the
  others.
- *The applications keep their sessions in memory, with one replica.* A restart or a
  crash signs everyone out; running more replicas would need a shared session store.
- *The master realm's Frontend URL is state in the database, not in Git.* A database
  recreated from scratch needs `scripts/set_admin_frontend_url.py` run again; a restored
  backup already carries it.
- *The Keycloak and PostgreSQL containers still have writable root filesystems,* as noted
  after Phase 3. The application and nginx do not.

---

## Part 2, Phase 5: Backup, restore and upgrade

### Goal

Be able to lose the identity database and get it back, and move Keycloak to a newer version
without losing users or authenticator enrollments. The backups are taken by the cluster
itself, nightly and encrypted. The restore is proven by a drill that a user would notice
(an enrolled authenticator still works). Two upgrades and a rollback are performed on the
running system, not only described. The procedures are written in `docs/backup-restore.md`
and `docs/upgrade.md`; this section records how they were arrived at and what the runs showed.

### Environment

| Item | Value |
|---|---|
| Date | 2026-12-12 |
| Cluster | As built in Part 2, Phases 2 to 4 (Kubernetes v1.36.4, Calico v3.33.0) |
| PostgreSQL | 17.12, the image `POSTGRES_IMAGE` in `versions.env`; the backup Job runs the same image |
| Keycloak at the start | 26.7.4, image `hospital-iam-keycloak:0.7.0` |
| Keycloak after the patch upgrade | 26.7.5 (released 2026-09-30), image `hospital-iam-keycloak:0.7.1`, base digest `sha256:37dbaf6f0722...` |
| Keycloak at the end | 26.8.2 (released 2026-11-05), image `hospital-iam-keycloak:0.8.0`, base digest `sha256:b12c63c23040...` |
| Backup encryption | GnuPG, RSA 4096 key pair; public key fingerprint `FD552FC59A7547ECB8FCC752E3A8EE0CC7007FF0` |
| New objects in the cluster | ServiceAccount `postgres-backup`, PVC `backup-data` (2 Gi), ConfigMap `postgres-backup-script`, CronJob `postgres-backup`, Secret `backup-gpg-public`, NetworkPolicy `allow-postgres-from-backup` |

### Decisions

**1. The backup is a CronJob that runs the server's own image.**
`k8s/base/backup.yaml` defines the ServiceAccount, the volume claim, a ConfigMap holding the
backup script and the CronJob. The Job uses `POSTGRES_IMAGE` (the same tag and digest as the
server), so `pg_dump` always has the server's major version; `scripts/verify_phase5.sh` fails
if the two differ. The schedule is `30 2 * * *` in `Etc/UTC`, with `concurrencyPolicy:
Forbid` (two backups never run at once), `startingDeadlineSeconds: 3600` (a run missed
because the cluster was off still happens within the hour; raised to 43200 in Phase 7), `backoffLimit: 1` and
`activeDeadlineSeconds: 900`. The last three successful and the last three failed Jobs are
kept. A manual backup is the same Job created from the CronJob
(`kubectl create job --from=cronjob/postgres-backup`, wrapped by `scripts/backup_now.sh`), so
a manual and a nightly backup cannot differ.

**2. The Job has the permissions of a backup and nothing more.**
It runs as user 999 (`postgres` in the official image) with the settings of the `restricted`
Pod Security level, a read-only root filesystem, all capabilities dropped and no Kubernetes API
token; its ServiceAccount has no permissions and `automountServiceAccountToken: false`. It
connects to PostgreSQL as Keycloak's own database role (Secret `keycloak-db`), which can read
the database it owns; the superuser password is not given to it. Resources: requests of 50m
CPU and 128 Mi, limits of 500m CPU and 512 Mi. The writable places are the backup volume and
`/work`, an `emptyDir` with `medium: Memory` limited to 256 Mi, so the plaintext dump never
reaches the node's disk (it counts against the memory limit, which is why the volume is limited
to half of it).

**3. A dump is checked, then encrypted to a key whose private half is not in the cluster.**
The script (`backup.sh` in the ConfigMap) runs `pg_dump --format=custom --no-owner`, then
reads the archive back with `pg_restore --list` and requires data for `user_entity`,
`credential` and `realm`; an unreadable or empty dump fails the Job and nothing is kept. It
then encrypts the dump with GnuPG to the public key in Secret `backup-gpg-public`, writes the
result as `.partial`, records its SHA-256 in a `.sha256` file and renames both into place, so a
half-written file is never mistaken for a backup. Files are created with `umask 077`.

- *Why a public key.* The Job can encrypt but cannot decrypt, so anyone who controls the
  namespace, the Job included, can make new backups but cannot read any. The private key, `~/.hospital-iam-backup/backup-private.key` (mode 600), is created by
  `scripts/backup_keygen.sh` on the workstation, and only the public half is sent to the
  cluster; the script refuses to send a file that contains private key material.
- *Why GnuPG.* It is already in the PostgreSQL image, so no further image has to be pinned and
  the key pair is generated inside the same image. `backup_keygen.sh` also checks that every
  tool the Job uses exists in the image, so a missing tool shows up when the key is created and
  not at 02:30.
- *No passphrase on the private key,* so that a restore in an incident needs no second secret.
  It is a limitation (below).

**4. The backups live on a volume of their own, and the newest seven are kept.**
`backup-data` is a 2 Gi claim separate from `data-postgres-0`. After a successful backup the
script removes all but the newest seven (`KEEP=7`; names sort by time), so a Job that fails
never reduces the set. A dump is about 0.27 MB, so seven use a fraction of one percent of the
volume. On kind both volumes are directories on the same node, so this is a second volume and
not a second failure domain; the copy that `scripts/backup_fetch.sh` makes on the workstation
is the only one outside the cluster.

**5. One more ingress policy lets the Job reach the database.**
`k8s/base/networkpolicies.yaml` gains `allow-postgres-from-backup`: pods labelled
`app.kubernetes.io/name: postgres-backup` may connect to PostgreSQL on port 5432. Policies are
additive, so it sits beside `allow-postgres-from-keycloak` and does not widen it. There are now
six policies.

**6. Backups are read through a short-lived read-only pod.**
`scripts/backup_fetch.sh` starts a pod named `backup-reader` that mounts `backup-data` read-only
(same security settings as the Job), lists or copies a file out through `kubectl exec`, checks
the copy's SHA-256 against the recorded value and removes the pod when it ends. It never
connects to PostgreSQL, so it needs no network rule; `verify_phase5.sh` uses it too.

**7. A restore goes into an empty database, in one transaction.**
`scripts/restore_db.sh` decrypts on the workstation (through Docker, with the pinned image),
scales Keycloak to zero, empties the database, copies the dump into the PostgreSQL pod, runs
`pg_restore --no-owner --exit-on-error --single-transaction`, applies
`k8s/base/keycloak.yaml` and waits for the rollout. It checks the backup's SHA-256 first,
asks for the word `RESTORE` unless `--yes` is given, and removes every decrypted copy when it
ends. There are two ways to empty the database:

- *Default:* `DROP DATABASE keycloak WITH (FORCE)` and `CREATE DATABASE keycloak OWNER keycloak`.
  This is the mode for damaged data and for a rollback.
- *`--rebuild-volume`:* delete the StatefulSet (with foreground cascade) and the claim
  `data-postgres-0`, then apply `k8s/base/postgres.yaml` again, which starts a new server whose
  init script creates the role and the database. This is the "database server lost" case of the
  roadmap's drill.

The roadmap's command restores with `pg_restore --clean --if-exists` into the existing
database. That was tried first, against a scratch PostgreSQL server: restoring an older dump
over a database that a newer Keycloak had migrated left the newer tables in place, logged 11
ignored errors, and the next start of the newer Keycloak failed with `column ip.organization_id
does not exist`. Restoring into a database created for the purpose is the only way to be sure
nothing of a newer schema survives, which a rollback requires, so neither mode uses `--clean`.
The script starts Keycloak from the manifest and not from the image that was running, so what
runs after a restore is what the repository says; it prints that image before it starts.

**8. The restore drill is checked the way a user would notice.**
`scripts/test_restore.py` has four commands. `prepare` creates the user `zz.drill.nurse`, signs
in over HTTPS through the real flow (password, authenticator enrollment, forced password
change), signs in again with only a password and a code, and records the realm's signing key ids
in `backups/restore-drill-state.json` (mode 600, git-ignored). `after-backup` creates
`zz.drill.postbackup`, the user the restore must remove. `verify` checks five things: the
administrator and the admin API; the existing authenticator (the sequence `login`, `otp`,
application, with no enrollment or password change); the absence of the post-backup user; the
signing key ids; the master realm's Frontend URL. `cleanup` removes the users and the state
file. The same `prepare` and `verify` pair is used around each upgrade, so the enrollment
survives-or-not question is asked at every step.

**9. One file decides the Keycloak version, and a script changes every place that repeats it.**
`versions.env` holds `KEYCLOAK_VERSION`, `KEYCLOAK_IMAGE` (official image, tag and digest) and
`KEYCLOAK_LOCAL_IMAGE` (the locally built tag). `keycloak/Dockerfile` now takes its base from
`ARG KEYCLOAK_IMAGE`, whose default equals the pin, in both `FROM` lines;
`scripts/build_keycloak_image.sh` passes the value from `versions.env` as a build argument,
checks with `kc.sh --version` that the image reports `KEYCLOAK_VERSION`, loads the image into
the node (falling back to a single-platform archive if `kind load docker-image` fails) and
confirms the node has it. `scripts/set_keycloak_version.sh VERSION TAG` pulls the official
image, reads its digest and changes exactly these places: the three keys of `versions.env`, the
Dockerfile's `ARG` default and the `image:` line of `k8s/base/keycloak.yaml`. It checks that all
three files can be written before it changes any. Old images stay in Docker and on the node,
which is what lets a rollback run without a rebuild. `verify_phase5.sh` fails if the pins, the
Dockerfile, the manifest, the running Deployment, the server log and the database schema do not
all name the same version.

**10. An upgrade begins with a backup, and a rollback is a restore.**
Once a newer Keycloak has migrated the database, the older image cannot be assumed to run
against it (Observations). The pre-upgrade backup is therefore the first step of the upgrade
procedure and the means of rollback. The policy, the checklist and the procedure are in
`docs/upgrade.md`.

### Process

All commands run from the repository root, with `. scripts/k8s_env.sh` sourced in each
terminal.

1. Create the key pair, deploy the backup objects and take the first backup:

   ```bash
   bash scripts/backup_keygen.sh
   k apply -k k8s/base
   bash scripts/backup_now.sh
   bash scripts/backup_fetch.sh --list
   bash scripts/verify_phase5.sh
   ```

2. Restore drill: prepare the test user, take and copy a backup, create the post-backup user,
   restore into a new database server, verify:

   ```bash
   python3 scripts/test_restore.py prepare
   bash scripts/backup_now.sh
   bash scripts/backup_fetch.sh
   python3 scripts/test_restore.py after-backup
   bash scripts/restore_db.sh backups/keycloak-20261212T142544Z.dump.gpg --rebuild-volume
   python3 scripts/test_restore.py verify
   ```

3. Patch upgrade, 26.7.4 to 26.7.5, after a backup taken at 26.7.4:

   ```bash
   bash scripts/backup_now.sh
   bash scripts/backup_fetch.sh
   bash scripts/set_keycloak_version.sh 26.7.5 0.7.1
   bash scripts/build_keycloak_image.sh
   k apply -f k8s/base/keycloak.yaml
   k -n hospital-iam rollout status deploy/keycloak --timeout=420s
   k -n hospital-iam logs deploy/keycloak | grep -iE "Keycloak 26|Updating database|Migrat"
   bash scripts/verify_phase5.sh
   python3 scripts/test_restore.py verify
   python3 scripts/test_sso.py grid
   python3 scripts/test_sso.py admin
   ```

4. Minor upgrade, 26.7.5 to 26.8.2, after a backup taken at 26.7.5: the same commands with
   `set_keycloak_version.sh 26.8.2 0.8.0`.

5. Rollback: point the repository at the old image, restore the backup taken at 26.7.5 and run
   the checks of step 3:

   ```bash
   bash scripts/set_keycloak_version.sh 26.7.5 0.7.1
   bash scripts/restore_db.sh backups/keycloak-20261212T161259Z.dump.gpg
   ```

6. Finish on 26.8.2: set the pins again (the image is already on the node, so no build), apply,
   run `verify_phase5.sh`, `verify_phase4.sh` and `test_restore.py verify`, remove the drill
   users with `test_restore.py cleanup` and take a last backup:

   ```bash
   bash scripts/set_keycloak_version.sh 26.8.2 0.8.0
   k apply -f k8s/base/keycloak.yaml
   bash scripts/verify_phase5.sh
   bash scripts/verify_phase4.sh
   python3 scripts/test_restore.py verify
   python3 scripts/test_restore.py cleanup
   bash scripts/backup_now.sh
   ```

### Issues encountered

**The first verification after a restore reported 4 passed and 1 failed.** The restore command
had been given a placeholder in place of the file name, so the shell treated it as a
redirection and the restore never ran. `test_restore.py verify` reported that
`zz.drill.postbackup` still existed, because the database had not been restored, and the other
four checks passed. The check had done its work: a restore that does not happen cannot pass.
The restore was run with the real file name
(`backups/keycloak-20261212T142544Z.dump.gpg`) and `verify` then reported 5 passed.

**`set_keycloak_version.sh` stopped with `PermissionError` on `versions.env`.** `versions.env`
could not be written on the workstation, and nothing had been changed. The script was
extended to test that all three files are writable before it changes any, and to say how to
look at the cause (`ls -lO`, then `chmod u+w` or `chflags nouchg`). After the file was made
writable the script ran and changed all five places. The build and apply that were run
straight after the failed attempt used the unchanged pins, so they rebuilt and re-applied
`0.7.0` with no effect on the running system.

### Observations

- *The patch upgrade changed no model version.* Starting 26.7.5 on the 26.7.4 database printed
  `Updating database. Using changelog META-INF/jpa-changelog-master.xml` and no
  `Migrating older model` line (no realm was migrated); the server reported `Keycloak 26.7.5
  on JVM (powered by Quarkus 3.33.4)`.
- *The minor upgrade migrated both realms, twice over.* Starting 26.8.2 printed
  `Migrating older model to 26.8.0` and `Migrating older model to 26.8.2`, each followed by
  `migrated realm master to <version>` and `migrated realm hospital to <version>`; the
  migration took about 2.6 seconds (16:17:27.165 to 16:17:29.798 UTC), the JVM reported ready
  3.4 seconds after it started (Quarkus 3.40.1.1), and the pod was Ready about 16 seconds
  after its creation in the second run. The dump of the migrated database has 101 tables with
  data; the dump before it had 100.
- *Dump sizes.* A dump of the drill database was 267907 bytes before encryption and 268505
  after (about 600 bytes of overhead); the encrypted backups grew from 266142 to 283430 bytes over
  the day as the test activity added rows.
- *Restore times.* With `--rebuild-volume`, Keycloak was out of service for 21 seconds (14 for
  the database, 7 for Keycloak to become ready); in the default mode, for 10 seconds (4 and 6).
  The drill's backup was 5 minutes old when the restore started, and the rollback's backup
  12 minutes 46 seconds old.
- *The restore keeps the master realm's Frontend URL.* Part 2, Phase 4 noted that a database
  recreated from scratch needs `set_admin_frontend_url.py` run again; after a restore the check
  for it passed with no extra step, because the setting is in the database.
- *Rollback without a restore does not work.* In a test outside the cluster (a scratch
  PostgreSQL server and Keycloak distributions of both versions), 26.7.4 started against a
  database migrated by 26.8.2: the health check stayed up and the admin API answered, but every
  sign-in returned HTTP 500, because the 26.8 migration had removed a column that 26.7 reads.
  Restoring the backup taken before the upgrade and starting the old version, or upgrading again,
  both worked. This was the reason to rehearse the rollback with a restore on the cluster.
- *A health blip with no cause found.* Fifty-five minutes after the 26.7.5 pod started
  (15:52:05 UTC), its log reported `Unable to check the cluster health because no coordinator
  has been found`, and the next health report listed `Keycloak cluster health check` as down.
  Ten minutes later the pod was `1/1 Running` with no restart, the Service had its endpoint, and
  the discovery table `jgroups_ping` held one row: this pod, marked coordinator, last updated in
  the minute of the query. No report followed, and the same search of the log of the first
  26.8.2 pod found nothing. Keycloak's documentation calls a missing coordinator a temporary
  situation. Whether any sign-in failed during the interval was not checked.
- *Release notes.* 26.8.2 was the newest release found on 2026-12-12. 26.8.1 and 26.8.2 carry
  security fixes that no 26.7 release has (no 26.7.6 had been released), which is why the end
  state is 26.8.2. The 26.8 changes that touch this system are reviewed in `docs/upgrade.md`, section 9.

### Verification

| Check | Result |
|---|---|
| Manifests and pins | The backup Job meets the `restricted` level (no admission warning); its image equals `POSTGRES_IMAGE`; `KEYCLOAK_IMAGE` is pinned by digest and matches `KEYCLOAK_VERSION`; the Dockerfile default equals `KEYCLOAK_IMAGE`; the manifest uses `KEYCLOAK_LOCAL_IMAGE` |
| Backup objects | CronJob `postgres-backup` at 02:30 UTC, `Forbid`, not suspended; ServiceAccount mounts no token; claim `backup-data` is Bound (2 Gi); Secret `backup-gpg-public` holds a public key and no private key is in the cluster; the NetworkPolicy exists |
| Backups on the volume | Six files at the end (the newest seven are kept); the newest is encrypted (no `PGDMP` header), its SHA-256 matches, its mode is 600, it decrypts on the workstation with the private key and `pg_restore` reads 101 tables with data |
| Restore drill (`--rebuild-volume`) | `prepare` 3 passed; `verify` 5 passed after the restore: the existing authenticator worked with no new enrollment, the post-backup user was gone, the signing key ids and the master realm's Frontend URL were unchanged. Keycloak out of service 21 s |
| Patch upgrade 26.7.4 to 26.7.5 | The log shows 26.7.5 and no realm migration; `verify_phase5.sh` 0 failures; `test_restore.py verify` 5 passed; `test_sso.py grid` 20 passed; `test_sso.py admin` 6 passed |
| Minor upgrade 26.7.5 to 26.8.2 | Both realms migrated to 26.8.0 and 26.8.2; the same four checks: 0 failures, 5 passed, 20 passed, 6 passed |
| Rollback to 26.7.5 | Restore of the backup taken at 26.7.5 in the default mode: Keycloak out of service 10 s; log shows 26.7.5 and no migration; `test_restore.py verify` 5 passed; `grid` 20 passed; `verify_phase5.sh` 0 failures |
| End state, 26.8.2 | Upgrade repeated on the restored database with the same migration lines; `verify_phase5.sh` 0 failures; `verify_phase4.sh` 0 failures (the earlier phases still hold, including the isolation checks, 16 passed); drill users removed; a last backup taken (101 tables with data) |

### State at the end of Part 2, Phase 5

```
hospital-iam/
  versions.env              Keycloak pins now 26.8.2 and hospital-iam-keycloak:0.8.0
  keycloak/
    Dockerfile              base image through ARG KEYCLOAK_IMAGE (default equals the pin)
  k8s/base/
    backup.yaml             ServiceAccount, PVC backup-data, ConfigMap postgres-backup-script, CronJob postgres-backup
    keycloak.yaml           image hospital-iam-keycloak:0.8.0
    networkpolicies.yaml    now six policies
    kustomization.yaml      now lists eight manifests
  scripts/
    backup_keygen.sh  backup_lib.sh  backup_now.sh  backup_fetch.sh  backup_decrypt.sh
    restore_db.sh  test_restore.py
    set_keycloak_version.sh  build_keycloak_image.sh
    verify_phase5.sh
  docs/
    backup-restore.md
    upgrade.md
  backups/                  git-ignored: copies of encrypted backups and the drill's state file
```

In the cluster, Keycloak runs 26.8.2 (image `hospital-iam-keycloak:0.8.0`; `0.7.0` and `0.7.1`
remain on the node), the CronJob takes an encrypted backup every night, and the volume holds
six. On the workstation, the private key is in `~/.hospital-iam-backup/`. The runbooks, the
hardening and the requirements mapping are not done.

### Limitations

- *The backups share the cluster's failure domain.* The backup volume is on the same node as
  the database, and a deleted cluster takes both. The copies in `backups/` are on the same
  computer. Real deployments copy backups to separate storage.
- *The private key has no passphrase* and is a file on the workstation; anyone who has it can
  read every backup. Its loss makes every backup unreadable.
- *The recovery point is up to a day.* A nightly dump loses everything since the last backup.
  Point-in-time recovery would need continuous archiving, which is not set up.
- *Nothing alerts on a failed or missing backup.* `verify_phase5.sh` reports the newest backup's
  age and a failed Job stays in the history, but only someone who looks sees either.
- *A backup does not record the Keycloak version that wrote it.* The version has to be matched
  from the time in the file name. Restoring a backup under an older Keycloak than the one that
  wrote it must be avoided.
- *The backup runs as Keycloak's database role,* which can also write to the database; a role
  limited to reading was not created.
- *Every upgrade is an outage.* One replica and the `Recreate` strategy; the outage was timed
  once (16 seconds from the pod's creation to Ready) and not for the patch upgrade or the
  first minor upgrade.
- *A rollback loses the changes made after the pre-upgrade backup.*
- *Brute-force lockout was not repeated on 26.8.2.* Keycloak 26.8 stores its counters in the
  database; the realm settings are unchanged and the sign-in and role checks pass.
- *The 26.8 defaults that were not used were not switched off.* The SCIM API and client secret
  rotation are on by default in 26.8; the hospital realm has `scimApiEnabled` false.
- *The whole-cluster restore, a larger database and the upgrades of Kubernetes, Calico,
  cert-manager and PostgreSQL were not rehearsed.*
- *The health blip above has no established cause.* The server runs its clustering layer (JGroups
  discovery through the database) with a single member; whether that is wanted is a question for
  the hardening phase.
- *The upgrade rollback test that showed sign-in failures was run outside the cluster.* The
  cluster rehearsal restored the backup, as the procedure says, and did not first run the old
  image against the migrated database.

## Part 2, Phase 6: Audit logging and hardening

### Goal

Make every sign-in, every failed sign-in and every administrative change on the identity
system recorded in a form that can be searched, kept for a stated period, and read back to
answer a question such as "who disabled this account, and when?". Replace the shared
bootstrap administrator with accounts that belong to a person, restrict who may change the
cluster, and scan the images the cluster runs. The decisions about what to keep and for how
long are written in `docs/audit-logging.md`; the scan results and the reasons for the findings
that were accepted are in `docs/image-security.md`. This section records how each was arrived
at and what the runs on the cluster showed.

### Environment

| Item | Value |
|---|---|
| Date | 2026-12-14 to 2026-12-15 |
| Cluster | As built in Part 2, Phases 2 to 5 (Kubernetes v1.36.4, Calico v3.33.0) |
| Keycloak | 26.8.2, image `hospital-iam-keycloak:0.8.1` (the content of `0.8.0`; the tag was raised so that the running image can be told from the earlier one) |
| PostgreSQL | 17.12 |
| nginx | `nginx/nginx-unprivileged:1.30.7-alpine`, pinned by digest (was 1.30.6) |
| Sample application | `hospital-iam-app:0.6.2` (Authlib 1.9.1, urllib3 2.8.0, gunicorn 27.0.1, no `pip` in the image) |
| Python for the log exporter | `python:3.13.18-slim`, pinned by digest, the same reference as the application image |
| Image scanner | Trivy 0.69.3, pinned by digest in `versions.env` (`TRIVY_IMAGE`) and run in a container |
| Retention chosen | Sign-in events 90 days, administrator events 365 days, exported log archive 2190 days (six years) |
| New objects in the cluster | ServiceAccount, Role and RoleBinding `audit-exporter`; PVC `audit-archive` (2 Gi); ConfigMap `audit-exporter-script`; CronJob `audit-export`; ConfigMap `keycloak-password-blocklist`; Roles `iam-viewer` and `iam-operator` with RoleBindings to the groups `iam-viewers` and `iam-operators` |
| Objects removed | Secret `keycloak-admin` (the bootstrap administrator's credentials) |

### Decisions

**1. Keycloak writes its log as JSON, and the events are in the same log.**
`KC_LOG_CONSOLE_OUTPUT=json` is set on the Keycloak container. It is a runtime option, so the
image was not rebuilt for it (the new tag `0.8.1` was made only to tell the running image from
the earlier one). Sign-in events and administrator events reach the log through the realm's
`jboss-logging` events listener; the image's start command already sets that listener's
success level to `info`, so successful sign-ins are logged as well as failures. Each event is
the `message` of one JSON object and carries `type`, `realmName`, `clientId`, `userId`,
`ipAddress` and `auth_method` for a sign-in, and `operationType`, `resourceType`,
`resourcePath`, `userId` (the administrator who acted) and `ipAddress` for an administrator
event. A change to a user's `enabled` flag also carries `previous_enabled` and
`updated_enabled`. The Keycloak events are also kept in the database (Decision 3), which is
what the console and `scripts/audit_query.py` read.

**2. One request can be followed from the proxy to the application.**
The nginx log format gains a last field, `rid=$request_id`, appended at the end so that the
fields before it keep their positions, and nginx passes the same value to both backends as
`X-Request-Id`. The application's gunicorn log format prints that header as `rid=`. The
gunicorn default format logs the whole request line, query string included, and the sign-in
callback's query string carries the one-time authorization code and the `state` value (the
Flask development server was seen printing `code=` in a test outside the cluster). The format
was set in `app/Dockerfile` to log the method and the path only (`%(U)s`), before the first
check on the cluster, so the cluster never had a log line with the code. The nginx format
already logged the path without the query string (Part 2, Phase 4).

**3. Retention: 90 days of sign-in events, 365 days of administrator events, six years in the
archive.**
Keycloak removes events older than `eventsExpiration` (now 7776000 seconds, 90 days; it was
30) and `adminEventsExpiration` (now 31536000, 365 days). The database copy answers recent
questions in the console; the archive (Decision 4) is the long-term record, so the database
keeps a shorter period than the archive. Administrator events are kept longer because there
are few of them and each is a privileged action. The archive keeps 2190 days. HIPAA does not
set a period for audit logs: 45 CFR 164.316(b)(2) requires six years for the documentation of
policies and procedures and of required actions, and the 2190 days follow that rule by analogy.
The reasoning and the storage arithmetic are in `docs/audit-logging.md`. The administrator
event representation (the changed object, stored by Keycloak with secrets masked) stays on,
because "what did the change do" needs it; `scripts/test_audit.py` checks that no stored
representation holds a password or credential.

**4. The logs are collected by a scheduled export, not by a log stack.**
A pod's log is lost when the pod is deleted, so something has to copy it. Two designs were compared.

- *Loki with Grafana Alloy.* Searchable at once and the usual production answer, but it adds
  two long-running workloads with their own images, storage, network policies and upgrades to
  a cluster whose purpose is the identity system.
- *A CronJob that exports the logs (chosen).* One small pod, run hourly (`7 * * * *`, UTC),
  that reads each pod's log through the Kubernetes API since the previous export and writes it
  to a volume of its own. The cost is that the archive is behind by up to an hour, and a log
  written after the last export is lost if the pod is replaced first; the procedures therefore
  run `scripts/audit_export_now.sh` before anything that replaces a pod.

`k8s/base/audit/export_logs.py` is the exporter (standard library only, 219 lines). For each pod
and container it asks the API for the log since the time recorded in `/archive/state.json`
and writes `/archive/<YYYY-MM-DD>/<pod>.<container>.<YYYYMMDDTHHMMSSZ>.jsonl.gz` with a
`.sha256` file beside it, then removes day folders older than `RETAIN_DAYS` (2190). The Job
meets the `restricted` Pod Security level: it runs as user 10001 with a read-only root
filesystem, all capabilities dropped, and the pinned Python image. It is the only pod in the
namespace that mounts an API token; its ServiceAccount's Role allows `get` and `list` on pods
and `get` on `pods/log`, nothing else, and `verify_phase6.sh` fails if that changes or if any
other pod mounts a token. The archive volume `audit-archive` (2 Gi) is separate from the
database volume and from the backup volume. `scripts/audit_fetch.sh` lists the archive or
copies it to the workstation and checks every file against its recorded SHA-256.

**5. Administrators are people, not one shared credential.**
Keycloak creates one administrator from `KC_BOOTSTRAP_ADMIN_USERNAME` and
`KC_BOOTSTRAP_ADMIN_PASSWORD` the first time it starts. That account is not tied to a person,
has no authenticator, and its password sits in `.env`. `scripts/admin_setup.py` replaces it:

- *Named administrators.* `ivy.it.admin` and `sam.it.admin`, each with a temporary password and
  a required TOTP enrollment at the first sign-in. The temporary passwords are written to
  `~/.hospital-iam-admin/initial-passwords.txt` (directory mode 700, file mode 600) and never
  printed.
- *A break-glass account.* One sealed account whose password and authenticator secret are
  written to `~/.hospital-iam-admin/break-glass.txt` (mode 600), for the day the named accounts
  cannot be used. `drill-break-glass` signs in to the console once with it, so the sealed
  credentials are known to work; the sign-in is recorded in the master realm's events.
- *`iam-automation`.* A service-account client for the repository's scripts. Its roles cover
  the hospital realm and read-only access to the master realm, not the whole server, so a
  leaked automation secret is a smaller loss than a leaked administrator password. Its secret,
  `KC_AUTOMATION_CLIENT_SECRET`, is in `.env` on the workstation and is not in the cluster.
  `scripts/kc_auth.py` is the one place that chooses the credential: the client secret when it
  is set, the bootstrap account otherwise.
- *Master realm audit settings.* Events and administrator events on, `jboss-logging` as the
  listener, expiry 90 and 365 days, the password policy `length(14) and notUsername and
  passwordHistory(5) and passwordBlacklist(hospital-blocklist.txt)`, brute-force protection,
  SSO idle 900 s and maximum 28800 s, and `CONFIGURE_TOTP` as a default required action for
  every new master account. Events and administrator events in the master realm were off by
  default, so before this phase no sign-in to the administration console was recorded at all.
- *`retire-bootstrap`.* It checks that the automation client works, that at least two named
  administrators have enrolled an authenticator and that the break-glass account exists, and
  only then deletes the bootstrap user. Afterwards its credentials are refused (HTTP 400),
  Secret `keycloak-admin` is deleted, and the Keycloak Deployment refers to that Secret as
  optional, so a new installation can still use the bootstrap variables for its first start
  and a retired one starts without the Secret. `scripts/create_secrets.sh` creates
  `keycloak-admin` only when the bootstrap variables are present in `.env`.

Actor ids in administrator events resolve to a username only while the account exists, which
is why a named administrator who leaves is disabled and not deleted.

**6. A setting that is only in the realm file does not reach an existing installation, so a
script applies it.**
The realm file is imported only into an empty database. `scripts/apply_realm_settings.py`
states the Phase 6 values once, applies those that differ on the live realm, and reads
everything back. `--check` changes nothing and exits 1 if anything differs; `--file` checks
that the realm file holds the same values, which `verify_phase6.sh` runs, so a new installation
and an upgraded one end in the same state. The same values were written into
`keycloak/realm/hospital-realm.json`.

**7. A password blocklist, generated rather than downloaded.**
With a 14-character minimum, the common-password lists add almost nothing: one entry of 14 or
more characters in the SecLists 10 000 most common passwords, 497 in the NCSC 100 000 list, and
several of those are vulgar. `scripts/build_blocklist.py` instead generates 2242 lower-case
entries of 14 or more characters (common words with common endings, a word typed twice,
keyboard walks, number runs, and the hospital's and products' names), so every line can be
reviewed and no third-party data enters the repository. The file is a ConfigMap
(`keycloak-password-blocklist`, generated by kustomize, its name carrying a hash of the
content) mounted at `/opt/keycloak/data/password-blacklists`, and the policy is
`passwordBlacklist(hospital-blocklist.txt)`. Changing the file changes the ConfigMap's name and
so restarts Keycloak.

**8. No application can ask for a token that outlives the session limits.**
`offline_access` was removed from the optional scopes of `ehr-demo`, `wiki-demo` and
`dashboard-demo` and from the realm's default optional scopes, and the check requires that no
offline session exists. An offline token survives the 15-minute idle and 12-hour maximum
session limits and would defeat the revocation figures of Phase 4.

**9. Two Kubernetes roles, bound to groups, proven by impersonation.**
`k8s/base/rbac.yaml` defines `iam-viewer` (read pods, their logs, events, services, endpoints,
ConfigMaps, claims, ServiceAccounts, Deployments, StatefulSets, ReplicaSets, Jobs, CronJobs,
NetworkPolicies and cert-manager certificates and issuers) and `iam-operator` (everything the
viewer can, plus `patch` on Deployments and StatefulSets, which is what a restart is, and
`create` and `delete` on Jobs, which is how a CronJob is run on demand). Neither covers Secrets,
`pods/exec` or `pods/portforward`. They are bound to the groups `iam-viewers` and
`iam-operators`; cluster-admin is not granted to anyone by these files and is kept for
break-glass use. `scripts/test_rbac.sh` asks `kubectl auth can-i --as ... --as-group ...` 49
questions, among them that a viewer cannot read Secrets and cannot act in `kube-system`, that
an operator can restart Keycloak but cannot delete a pod, and that the audit exporter's and the
backup Job's ServiceAccounts have no more than they need. The results are tabled in
`docs/role-matrix.md`. This proves the content of the Roles. A kind cluster has no
Keycloak-to-Kubernetes authentication, so who may be in the groups was not tested.

**10. Images are scanned with a pinned scanner, and each finding gets an action or a reason.**
`scripts/scan_images.sh` runs Trivy in a container over the five images the cluster uses
(Keycloak, the application, nginx, PostgreSQL and the Python base) and writes
`reports/trivy/summary.txt`, which splits the HIGH and CRITICAL findings into those with a fixed
version available and those without. The scanner itself is pinned by digest: in March 2026,
Trivy releases 0.69.4 to 0.69.6 were published with malicious code (GitHub security
advisory GHSA-69fq-xp46-6x23), and 0.69.3 is the release before them. The scan reports and does not
fail on findings; what to do about each is decided in `docs/image-security.md`. A fixable
finding in a package the repository controls was fixed (Decision 11); the rest have an
accepted reason or wait for the upstream image.

**11. Image pins are kept in one place and copied by a script.**
`scripts/pin_image.sh VARIABLE repo:tag` pulls an image and writes its digest into
`versions.env`, and `scripts/sync_image_pins.py` copies the nginx, PostgreSQL and Python
references into `k8s/base/*.yaml` and `app/Dockerfile` (`--check` reports a difference without
changing anything). It accepts both repository names for nginx, because the project publishes
its unprivileged images as `nginx/nginx-unprivileged` from 1.30.7 and as
`nginxinc/nginx-unprivileged` before that. `scripts/build_app_image.sh` builds the application
image from the pins and loads it into the node.

**12. The logs are searched for what must never be in them.**
`scripts/check_logs_clean.sh` reads the whole log of every container (and the previous
container's log after a restart) and looks for bearer tokens, authorization codes, passwords,
session cookies and the actual values of the secrets in `.env`. It reports counts and never
prints a match. Keycloak's own event fields that name a token without containing one
(`access_token_expiration_time`, `age_of_refresh_token`, the `refresh_token` grant name, and
the `type` value `REFRESH_TOKEN`) and nginx's paths for static theme files are set aside only
when they have the benign shape; every negative test case still fails.

### Process

All commands run from the repository root, with `. scripts/k8s_env.sh` sourced in each
terminal. The commands are in the order of the phase.

1. Build the Keycloak image `0.8.1` and deploy the new manifests, restart the proxy so that it
   reads its new log format, and export the logs:

   ```bash
   bash scripts/build_keycloak_image.sh
   k apply -k k8s/base
   k -n hospital-iam rollout status deploy/keycloak --timeout=600s
   k -n hospital-iam rollout restart deploy/nginx
   bash scripts/audit_export_now.sh
   ```

2. Replace the bootstrap administrator. `KC_AUTOMATION_CLIENT_SECRET` (`openssl rand -hex 24`,
   at least 32 characters of letters and digits) is added to `.env` first. The four commands each read
   the state back:

   ```bash
   python3 scripts/admin_setup.py create
   python3 scripts/admin_setup.py status
   python3 scripts/admin_setup.py drill-break-glass
   python3 scripts/admin_setup.py retire-bootstrap
   ```

3. Bring the live realm to the Phase 6 values and check the realm file against them:

   ```bash
   python3 scripts/apply_realm_settings.py
   python3 scripts/apply_realm_settings.py --check
   python3 scripts/apply_realm_settings.py --file keycloak/realm/hospital-realm.json
   ```

4. Do the five audited actions of Part 1 and look for each in the logs; search every log for
   what must not be there:

   ```bash
   python3 scripts/test_audit.py
   bash scripts/check_logs_clean.sh
   ```

5. Answer "who disabled this user, and when?" from the database and from the archive: export,
   disable and re-enable a test account in the console, export again, copy the archive and ask:

   ```bash
   bash scripts/audit_export_now.sh
   bash scripts/audit_fetch.sh --list
   bash scripts/audit_fetch.sh
   python3 scripts/audit_query.py who-disabled no.group --archive audit-archive
   ```

6. Prove the Kubernetes roles:

   ```bash
   bash scripts/test_rbac.sh
   ```

7. Pin the scanner, scan the images, read where the findings are, and act on the ones that can be
   fixed:

   ```bash
   bash scripts/pin_image.sh TRIVY_IMAGE aquasec/trivy:0.69.3
   bash scripts/scan_images.sh
   python3 scripts/trivy_where.py app authlib msgpack urllib3 setuptools
   python3 scripts/trivy_where.py postgres stdlib libxml2
   bash scripts/pin_image.sh NGINX_IMAGE nginx/nginx-unprivileged:1.30.7-alpine
   python3 scripts/sync_image_pins.py
   bash scripts/build_app_image.sh
   k apply -k k8s/base
   k -n hospital-iam rollout status deploy/sample-app --timeout=300s
   k -n hospital-iam rollout status deploy/nginx --timeout=300s
   bash scripts/scan_images.sh
   ```

8. Repeat the single-sign-on tests on the new images, search the logs again and run the
   phase's checks:

   ```bash
   python3 scripts/test_sso.py grid
   python3 scripts/test_sso.py admin
   curl --http2 -s -o /dev/null -w '%{http_code} HTTP/%{http_version}\n' --cacert cluster-ca.pem https://iam.hospital.test/realms/hospital/.well-known/openid-configuration
   bash scripts/check_logs_clean.sh
   bash scripts/verify_phase6.sh
   ```

### Issues encountered

**The first export ran before the CronJob existed.** The sequence started the export before
the manifests that define the CronJob had been applied, and `audit_export_now.sh` stopped with
`CronJob audit-export does not exist`. The commands were reordered as in step 1 above. The
first Keycloak pod's log, written before the JSON format took effect, was not exported; it
held no events that the later checks needed. The ordering rule it taught, to export before any
restart, is now in the scripts and in `docs/audit-logging.md`.

**A changed nginx ConfigMap did not restart nginx.** The new log format was applied and the
Deployment reported `unchanged`, so the running pods kept the old format and the check for
`rid=` found nothing. nginx reads its configuration at start, and this ConfigMap's name does
not change with its content. `kubectl rollout restart deployment/nginx` fixed it; step 1 has
the command. (The blocklist and the exporter script are generated ConfigMaps whose names do
change, so they restart their workloads by themselves.)

**The log checker reported false positives, in three rounds.** The first run of
`check_logs_clean.sh` after the nginx restart failed the password search on a request for a
static theme file whose path contained the word `password`. The next run failed on Keycloak's
event labels `type="REFRESH_TOKEN"` and `grant_type="refresh_token"` and on the numeric
`access_token_expiration_time`; the next on `age_of_refresh_token`. Each time the field names and
values were listed from the real log (all values were numbers, UUIDs or `default`, and none began
`eyJ`, the start of every signed token), the checker was changed to set aside only that shape, and
the negative test cases were run again. The last run of the checker found 11 searches and 0
matches. A sed delimiter error in one of the changes (a `/` inside the pattern) was found by the
same test cases.

**Two mistakes in `verify_phase6.sh`.** It matched the text `bootstrap administrator .* is gone`
and the real text is `bootstrap administrator is gone`; and it read the `.env` password from the
shell's environment, which keeps a variable from an earlier load of `.env` after the line is
removed. It now reads the file and warns separately about a stale shell variable. A count that
searched for ` ok)` returned 0 instead of 49 (the text is `(ok)`), and the awk expression that
names images with CRITICAL findings printed package versions until it was limited to the summary
table. Each fix was tested against the real summary file.

**The nginx tag that was expected did not exist.** `nginxinc/nginx-unprivileged:1.30.7-alpine`
is not published; the 1.30.7 images are under `nginx/nginx-unprivileged`. `pin_image.sh` failed at
the pull, and listing the tags of both repositories showed it. `sync_image_pins.py` was changed to
accept both names, and the new repository is in `versions.env`.

**`trivy_where.py` did not show a path for three packages.** It was expected to point at
`pip/_vendor`; for msgpack, urllib3 and setuptools the report names the target `Python` and no
file. The rescan after removing `pip` from the image was the proof (Observations).

### Observations

- *The five actions of Part 1 are all in the log.* `test_audit.py` reported 15 passed, 0
  failed. The Keycloak log had 46 JSON lines, 0 lines that were not JSON (the start-up notices of
  the JVM are filtered). The events found were: a `LOGIN` for client `ehr-demo` with
  `auth_method=openid-connect`; a `LOGIN_ERROR` with `error=invalid_user_credentials` for the wrong
  password; a second `LOGIN_ERROR` for the wrong authenticator code, which carries `userId` and no
  username, so it is matched by id; an administrator `GROUP_MEMBERSHIP` `CREATE`; and an
  administrator `USER` `UPDATE` with `previous_enabled=true` and `updated_enabled=false`. 129 nginx
  lines were checked: every one has `rid=` and none has a query string. A line looks like
  `2026-12-15T02:01:16+00:00 172.18.0.1 "iam.hospital.test" "GET /realms/hospital/.well-known/openid-configuration" 200 6706 0.224 "curl/8.7.1" rid=6daef296b397ee4759ed2d07246d2a4f`.
- *"Who disabled this user, and when?" is answered by two records.* Actor `sam.it.admin` (master
  realm, id `8781d47f-7351-48ad-b2c9-557c415aa343`) disabled `no.group` at 2026-12-15 03:09:53 UTC
  (22:09:53 EST) from 172.18.0.1. A second event three seconds later is the console saving on
  the toggle and again on the Save button. The answer was corroborated by the live pod log and,
  after an export and a fetch, by the archive file
  `2026-12-15/keycloak-74f565f979-xsfpz.keycloak.20261215T031053Z.jsonl.gz` alone. When only one
  of the two records has the change, the script prints `not corroborated`. After the account was
  enabled again the history still listed both events.
- *Exports.* The first successful run reported `{"pods": 5, "files": 7, "lines": 883}`; later runs
  7 pods, 5 files, 118 lines and 7 pods, 3 files, 249 lines. `audit_fetch.sh` copied 21 files and
  every SHA-256 matched.
- *Storage.* In the 21-file copy the archive files measured 3617 bytes for 2026-12-12, 5640 for
  12-13, 5221 for 12-14 and 46076 in 18 files for 12-15 (a partial day with manual exports). The
  2 GiB volume holds 2190 days if the daily compressed log stays under about 0.98 MB. The
  database's event tables were not measured. These are the volumes of a system with a few demo
  users; a hospital's would be orders of magnitude larger and the arithmetic in
  `docs/audit-logging.md` would have to be redone with its own figure.
- *The live realm accepted the settings and read them back.* After `apply_realm_settings.py`,
  every line was `[ OK ]`, `--check` exited 0 and `--file keycloak/realm/hospital-realm.json`
  exited 0.
- *Administrator retirement.* `create` was run twice and the second run changed nothing;
  `status` reported no `FAIL` and 2 named administrators; `drill-break-glass` signed in with
  password and authenticator code; `retire-bootstrap` checked the automation client, the two
  enrolled administrators and the break-glass account and deleted the bootstrap user, whose
  credentials were then refused with HTTP 400; `status` ended `the bootstrap administrator is
  gone: no temporary administrator exists in the master realm`.
- *The roles answered as designed.* `test_rbac.sh` printed 49 cases, all matching. See
  `docs/role-matrix.md` for the table.
- *Scan results.* The scanner is 0.69.3, pinned by digest. The first scan (2026-12-15 03:18 UTC,
  `reports/trivy/summary-initial.txt`) and the rescan after the fixes (05:17 UTC,
  `reports/trivy/summary.txt`) are below. Counts are CRITICAL / HIGH, with the HIGH and CRITICAL
  findings split into those with a fixed version available and those with none.

  | Image | Before | After |
  |---|---|---|
  | Keycloak 0.8.1 | 0 / 5 (4 with a fix, 1 without) | unchanged |
  | Application (0.6.1, then 0.6.2) | 1 / 64 (18 with a fix, 47 without) | 0 / 56 (9 with a fix, 47 without) |
  | nginx (1.30.6, then 1.30.7) | 5 / 28 (33 with a fix, 0 without) | 0 / 14 (14 with a fix, 0 without) |
  | PostgreSQL 17.12 | 2 / 102 (38 with a fix, 66 without) | unchanged |
  | Python base image | 0 / 61 (14 with a fix, 47 without) | unchanged |

- *The application's nine fixable findings were two causes.* `trivy_where.py` placed Authlib at
  `usr/local/lib/python3.13/site-packages/authlib-1.6.12.dist-info/METADATA` (four findings,
  including the CRITICAL one, fixed by Authlib 1.9.1), and placed msgpack, urllib3 and setuptools
  in the `Python` target with no path. Those three are the copies that pip 26.2.2 bundles inside
  itself (`msgpack` 1.1.2, `urllib3` 2.7.0, `setuptools` 70.3.0). The running application never
  calls pip, so `python -m pip uninstall -y pip` was added after the requirements install, and the
  five findings that came from these bundled copies (msgpack twice, setuptools once, urllib3
  twice) were gone in the rescan; they remain in the unmodified Python base image, whose count did
  not change. Authlib 1.9.1 was tested first with the real Keycloak, nginx and gunicorn in a
  test environment outside the cluster (19 passed), and on the cluster `test_sso.py grid` passed 20 of 20.
- *nginx 1.30.7 closed the five CRITICAL findings and fourteen HIGH ones.* It was released on
  2026-11-18 with fixes that 1.30.6 does not have, among them an HTTP/2 flow-control
  memory-corruption flaw (CVE-2026-123007); the proxy serves HTTP/2, and `curl --http2` returned
  `200 HTTP/2` on the new image. The 14 HIGH findings that remain are Alpine packages
  (busybox, busybox-binsh, ssl_client; libcrypto3 and libssl3; libxml2, seven findings), whose
  fixes are not in the 1.30.7 image yet: the image repository updates its Alpine base only with a
  new nginx release. The two OpenSSL findings (CVE-2026-107494 and CVE-2026-124709) concern QUIC,
  and the nginx configuration has no QUIC listener, only `listen 8080` and `listen 8443 ssl`, and
  loads no modules. The reasoning for each accepted finding is in `docs/image-security.md`.
- *Pulling the Python tag again changed the digest and not the packages.* The new digest has the
  same Debian package versions (`libc6` `deb13u5`, `openssl` 3.5.9-1~deb13u1), while fixed
  versions (`deb13u6`, 3.5.10-1~deb13u1) exist, so the Debian fixes are not in the official image yet. A derived image that runs `apt-get upgrade` (or
  `apk upgrade` for nginx) is the way to take a fix sooner, and was not needed for any finding that
  can be reached.
- *The two CRITICAL findings in PostgreSQL have reasons.* `libxml2` has no fixed version in
  Debian; PostgreSQL's XML functions are not used by Keycloak, and only Keycloak and the backup Job
  can reach the database (network policy). The other is the Go standard library v1.24.6 inside
  `usr/local/bin/gosu` (confirmed by `trivy_where.py`); `gosu` does not run here, because the pod
  starts as user 999 and the entrypoint drops privileges only when it starts as root. The five HIGH
  findings in Keycloak (guava, glibc three times, and OpenJDK with no fix) are accepted until the
  next Keycloak patch release.
- *The regression checks on the new images passed.* `test_sso.py grid` 20 passed, 0 failed;
  `test_sso.py admin` 6 passed; `check_logs_clean.sh` 11 passed, 0 failed. The final
  `verify_phase6.sh` printed `0 failure(s), 1 warning(s)`; the warning is `CRITICAL findings remain
  in: postgres (2)`.
- *Master realm events and administrator events were off by default.* Without Phase 6, a sign-in
  to the administration console and every change made through it left no record in Keycloak.

### Verification

| Check | Result |
|---|---|
| Manifests and pinned versions | The Keycloak and application manifests use `KEYCLOAK_LOCAL_IMAGE` and `APP_LOCAL_IMAGE`; the exporter runs `PYTHON_IMAGE`; `sync_image_pins.py --check` finds no difference; the realm file holds the same values as the live realm; the blocklist file is what `build_blocklist.py` writes; no admission warning at the `restricted` level |
| Running workloads | Every pod Running or Completed; no pod except the exporter mounts an API token |
| Logs | The Keycloak log is JSON (every line parsed); every nginx line ends with a 32-character request id; `check_logs_clean.sh` 11 searches, 0 matches |
| Audit events | `test_audit.py` 15 passed, 0 failed: sign-in, wrong password, wrong code, group change and disable are each found with the expected fields; no stored representation holds a password |
| Audit export | CronJob at minute 7 of every hour, `Forbid`, not suspended; claim `audit-archive` Bound; last export within 130 minutes; the exporter's Role allows `get` and `list` on pods and `get` on `pods/log` only; archive copied with every SHA-256 matching |
| Who disabled this user | Actor, time and address found in the database events, the pod log and the archive; `not corroborated` printed when only one source has it |
| Realm and administrators | `apply_realm_settings.py --check` 0 differences; `admin_setup.py status` no `FAIL`, 2 named administrators with TOTP; break-glass sign-in succeeded; bootstrap administrator refused (HTTP 400); Secret `keycloak-admin` absent; blocklist mounted in the Keycloak pod |
| Kubernetes roles | `test_rbac.sh` 49 of 49 as designed |
| Image scan | Scanner pinned by digest; before and after summaries kept in `reports/trivy/`; nginx 0 CRITICAL after the update; application 0 CRITICAL after the update; PostgreSQL's 2 CRITICAL accepted with reasons |
| Earlier phases | `test_sso.py grid` 20 passed, `test_sso.py admin` 6 passed, HTTP/2 200 from the proxy |
| The whole phase | `verify_phase6.sh`: 0 failure(s), 1 warning (the accepted PostgreSQL findings) |

### State at the end of Part 2, Phase 6

```
hospital-iam/
  versions.env              nginx/nginx-unprivileged 1.30.7 and Python base by digest; TRIVY_IMAGE;
                            KEYCLOAK_LOCAL_IMAGE hospital-iam-keycloak:0.8.1; APP_LOCAL_IMAGE hospital-iam-app:0.6.2
  app/
    Dockerfile              gunicorn access-log format without the query string; pip removed after install
    requirements.txt        Authlib 1.9.1, urllib3 2.8.0
  keycloak/realm/
    hospital-realm.json     retention 90 d / 365 d, blocklist in the password policy, no offline_access
  k8s/base/
    audit.yaml              ServiceAccount, Role, RoleBinding, PVC audit-archive, CronJob audit-export
    audit/export_logs.py    the exporter, turned into a ConfigMap by kustomize
    rbac.yaml               Roles iam-viewer and iam-operator, bound to groups
    blocklist/              hospital-blocklist.txt, turned into a ConfigMap by kustomize
    keycloak.yaml           image 0.8.1, JSON log, blocklist volume, keycloak-admin Secret optional
    nginx.yaml              rid= in the log, X-Request-Id to the backends, image 1.30.7
    kustomization.yaml      lists audit.yaml and rbac.yaml and two generated ConfigMaps
  scripts/
    kc_auth.py  admin_setup.py  apply_realm_settings.py  build_blocklist.py
    audit_export_now.sh  audit_fetch.sh  audit_query.py  test_audit.py  check_logs_clean.sh
    test_rbac.sh  pin_image.sh  sync_image_pins.py  scan_images.sh  trivy_where.py
    build_app_image.sh  verify_phase6.sh
  reports/trivy/
    summary-initial.txt     the first scan
    summary.txt             the scan after the fixes (the per-image JSON files are git-ignored)
  docs/
    audit-logging.md        what is logged, kept and how it is searched
    image-security.md       scan findings, actions, accepted reasons, rebuild policy
    role-matrix.md          now also the Kubernetes roles
  audit-archive/            git-ignored: copies of the exported logs
```

In the cluster, Keycloak logs JSON and the hourly export keeps it for six years on its own
volume; two named administrators with an authenticator and one sealed break-glass account replace
the bootstrap administrator, and the automation client carries the scripts. On the workstation,
the administrators' initial passwords and the break-glass credentials are in
`~/.hospital-iam-admin/`. The runbooks and the requirements mapping are not done.

### Limitations

- *The archive can be up to an hour behind.* A log written after the last export is lost if its
  pod is replaced before the next one, which is why every procedure that replaces a pod begins with
  `audit_export_now.sh`. For a container that restarted, the exporter also reads the previous container's log, within what
  the node still holds.
- *The archive is on the same node as the database.* The `audit-archive` volume has the same
  failure domain as the other two. The copy that `audit_fetch.sh` makes on the workstation is the
  only one outside the cluster, and it is made by hand. The archive is not encrypted and not
  signed: the SHA-256 beside each file detects a damaged copy, not a file replaced together with
  its hash.
- *Nothing alerts.* No rule watches for repeated failed sign-ins, a disabled administrator, a
  failed export or an archive nearing full. `verify_phase6.sh` shows the age of the last export
  and a failed Job stays in the history, but only someone who looks sees either.
- *Search is by script.* There is no log database; a question outside what `audit_query.py`
  answers means reading the archived files.
- *The retention periods are a proposal.* HIPAA sets no period for audit logs. 90, 365 and 2190
  days are the values chosen here; a hospital's compliance office would decide its own.
- *Actor names depend on the account.* An administrator's id resolves to a username only while
  the account exists, so named administrators are disabled and not deleted.
- *The roles are narrower than they look.* "No Secrets" means the Kubernetes API will not return a
  Secret to these groups. An operator who may create a Job or patch a Deployment can still make a
  pod that mounts one, so operators have to be trusted with what they run. The roles were proven
  by impersonation; a kind cluster has no Keycloak-to-Kubernetes authentication, so who may be in
  the groups was not tested. Kubernetes API-server audit logging, which would record who changed
  the cluster, is not enabled.
- *`apply_realm_settings.py` states the values twice,* in the script and in the realm file; the
  `--file` check keeps them equal, and a change has to be made in both.
- *Accepted scan findings.* The PostgreSQL image's two CRITICAL findings, Keycloak's five HIGH
  findings, nginx's fourteen HIGH Alpine findings and the Python base image's HIGH findings remain,
  each with the reason in `docs/image-security.md`. A scan is a statement about one moment: new
  findings appear without any change to the images.
- *The sample application's access log was not seen on the cluster before the format was set.*
  The default format's logging of the sign-in code was observed outside the cluster and the fix
  was in place from the first cluster run, so the claim that the cluster never logged a code
  rests on the format and on `check_logs_clean.sh`, not on a before-and-after comparison.
- *Brute-force lockout was not repeated on 26.8.2.* The realm settings are unchanged and the
  sign-in and role checks pass; the lockout itself was last exercised on 26.7.4.
- *The result of Authlib 1.9.1 outside the cluster* (19 passed) was measured in a test environment with
  the real Keycloak, nginx and gunicorn; the cluster's own result is the 20 of 20 above.
- *Two points left open by Phase 5 were not changed.* The server runs its clustering layer (JGroups
  discovery through the database) with a single member, and the SCIM feature is on server-wide in
  26.8, with `scimApiEnabled` false in the hospital realm (checked by `apply_realm_settings.py`).
  Neither was switched off in this phase.

## Part 2, Phase 7: Runbooks and the final role matrix

### Goal

Give the people who run the system day to day written procedures for the six jobs that decide
whether the single identity provider does what the project claims: onboarding a new member of
staff, offboarding one (and changing a role), resetting a lost authenticator, using the sealed
break-glass account, reviewing access every quarter, and checking the system's health every day
and week. Each procedure is performed once, exactly as written, on a fictional user on the
cluster and timed, and every place where the performer had to improvise or the procedure was
wrong is corrected in the text. The same phase completes `docs/role-matrix.md`. The runbooks are
in `docs/runbooks/`; this section records how they were arrived at, the helper scripts that
support them, and what the rehearsals showed.

### Environment

| Item | Value |
|---|---|
| Date | 2026-12-15 |
| Cluster | As at the end of Phase 6; no manifest and no image changed in this phase |
| Keycloak | 26.8.2, image `hospital-iam-keycloak:0.8.1` |
| Workstation | macOS, Python 3.9.6 (standard library only), kubectl with the context `kind-hospital-iam` |
| Administrator used for every rehearsal | `ivy.it.admin`, a named administrator with TOTP |
| Subjects of the rehearsals | `taylor.quinn` (Nursing) and `casey.morgan` (Nursing, then Medicine); both fictional, both left disabled with no group |
| New scripts | `scripts/user_status.py`, `scripts/access_review.py`, `scripts/routine_checks.py`, `scripts/verify_phase7.sh` |
| Changed scripts | `scripts/audit_query.py` (subcommands `breakglass` and `admin-actions`, option `--realm`), `scripts/admin_setup.py` (subcommands `rotate-break-glass` and `break-glass-code`; master-realm role `view-events` for the automation client) |
| New documents | `docs/runbooks/onboarding.md`, `offboarding.md`, `mfa-reset.md`, `break-glass.md`, `access-review.md`, `routine-checks.md` |
| Completed | `docs/role-matrix.md` |
| New ignored path | `access-review/` (the quarterly export, which lists names and group membership) |

The helper scripts and the console click paths were first tried against a Keycloak 26.8.2 outside
the cluster, driven in a real browser, so that the runbooks describe the screens that exist. The
measured results below are from the cluster.

### Decisions

**1. The console makes the changes; scripts only check them.** Creating, disabling, moving and
resetting a user are done in the administration console by a named administrator. The administrator
event then carries that person's name, which is the record an auditor needs ("who disabled
this account"). The scripts that support the runbooks (`user_status.py`, `access_review.py`,
`routine_checks.py`, `audit_query.py`) only read. The one exception is `admin_setup.py
rotate-break-glass`, which changes a credential and is run by a named administrator who types their
own password and authenticator code at a prompt (never from the environment). `user_status.py`
takes the expected state as arguments (`--expect enabled,one-group,group=Nursing,role=nurse,...`)
and exits non-zero on the first mismatch, so each runbook ends its change with a check that says
what the system actually holds and not what the administrator meant.

**2. Onboarding: one group, never a role, approved by the group's owner.** Access is by group
membership only (as in `docs/role-matrix.md`), so a new account joins exactly one department group,
chosen by the ticket and approved by the person who owns that group (Director of Nursing for
Nursing, and so on, listed in the runbook). A role assigned directly to a user is reported by the
quarterly review as a finding. The username is `firstname.lastname` with the email
`username@example.org`; the temporary password comes from a generator in the runbook and is handed
over by telephone to the number on the roster or in person, never in writing and never with the
username. The realm already forces the authenticator enrolment and a password change at the first
sign-in, so the runbook leaves **Required user actions** empty.

**3. Disabling is not enough: four actions end access.** Disabling an account refuses every new
sign-in at once but leaves the sessions that are already open. The offboarding runbook therefore
disables the account, ends all of its Keycloak sessions, removes the group (so no role remains),
and replaces the password with a random value nobody holds (so an account enabled by mistake does
not accept the old password), in that order. The check is `user_status.py` with `disabled,no-groups,
no-role,no-direct-roles,no-sessions,no-offline-sessions`, and the proof is a sign-in that Keycloak
refuses with `user_disabled`. The password is replaced for a second reason: a refused sign-in with a
wrong password is reported as `invalid_user_credentials`, not `user_disabled`, so the refusal can
only be shown with a password the account still holds.

**4. The window after an account is disabled is stated, with a lever for the urgent case.** The
Phase 4 measurement is used as it stands: an application keeps its own session until the access
token expires (5 minutes), so an application served the disabled user at 297 seconds and refused
at 302; restarting the application removed access in 4 seconds. A scheduled departure accepts the
window. An urgent one (dismissal for cause, a compromised account) adds
`kubectl rollout restart deploy/sample-app`, which signs everyone out of the applications; other
staff sign in again without typing anything because their Keycloak session is still open. Members
of the Kubernetes group `iam-operators` may run it.

**5. The retention of a disabled account is 365 days.** An administrator's or user's identifier in
an audit record resolves to a name only while the account exists, and administrator events are
kept for 365 days, so a disabled account is kept for the same period and deleted at the next
quarterly review. Named administrators and the break-glass account are never deleted. A person who
returns is given a new account. The number is a proposal, as the periods in `docs/audit-logging.md`
are.

**6. A role change is a group change in one sitting.** The old group is left and the new one
joined together, the person's sessions are ended so that the next sign-in carries the new role, and
the check is the same `user_status.py` call with the new group. An application keeps the roles it
was given at sign-in until the token expires, so a move to a role with less access can still use the
old access for up to 5 minutes; the runbook says so and points to the lever for the case where that
matters.

**7. The authenticator reset begins with a written identity check.** The reset is the one step
that lets someone sign in without the second factor. The runbook therefore requires, before the
account is touched, either an in-person check of the badge and a second photo identification, or a
call-back to the telephone number on the human resources roster (never the number the request came
from) with the manager's confirmation from their own account, written in the ticket. The reset
itself deletes the user's `Otp` credential and ends their sessions (an open session survives the
removal of the authenticator). If the phone was lost or stolen, the password is also replaced, so
that whoever holds the phone cannot use a saved password. The user enrols a new authenticator at
the next sign-in while the administrator is still on the line, because until then anyone who knows
the password could enrol their own device.

**8. The break-glass account is sealed, witnessed and rotated after every use.** It signs in to
the master realm and has the administrator role; its password and authenticator secret are in one
file on the IT Director's designated workstation (mode 600) with a sealed printed copy, and nowhere
else. It may be used only when neither named administrator can sign in and a change cannot wait,
with a ticket opened first, authorisation by the IT Director or the Compliance Officer, and a
second person present. There is no alert. Use is found by the daily check, which counts the
account's sign-ins in the last 24 hours and fails until a reason is recorded, and by `audit_query.py
breakglass`, which lists every sign-in, failure and sign-out and every administrator action taken
under the account from the live pod log, the archive and Keycloak's stored master-realm events.
After a use, the credentials are rotated with `admin_setup.py rotate-break-glass`: it signs in as
a named administrator, sets a new password, deletes the old authenticator, enrols a new one
through the sign-in page (the same screens the account's own first sign-in shows), writes the new
sealed file, ends the account's sessions and proves the new credentials with one console sign-in.
`break-glass-code` prints the current six-digit code from the sealed file without printing the
secret. Keeping password and secret in one file is a trade-off: the account is for the case where
the usual phones are unavailable, and the cost is that whoever holds the file holds both factors.

**9. When the identity system is down, there is no local login.** The three applications ask
Keycloak for every sign-in and live on the token for 5 minutes, so an outage ends all access within 5
minutes. A local password in each application would be three more passwords to manage and the
single place to revoke access would be lost, so the runbook gives instead the order of recovery
(look, restart or restore from `docs/backup-restore.md`), who decides to declare downtime (the IT
Director and the clinical operations lead together, who move the wards to paper procedures), and
what to check afterwards (a restored database can bring back an account disabled after the backup,
so every offboarding since the backup is checked again).

**10. The quarterly review is produced by a script and decided by people.** `access_review.py`
reads every user, group, role, authenticator and last sign-in seen (within the 90 days of stored
events) and, when given the human resources roster, compares names. It reports a disabled account
still in a group, an enabled account in no group or in several, a role assigned directly, an
account without an authenticator, an account with no sign-in in the stored events, an enabled
account that is not on the roster and a roster name with no account; and, for the master realm,
temporary administrators and administrators without an authenticator. Each department's owner then
confirms the member list of their own group. The export (names and group membership) is written to a
folder of mode 700 per run, git-ignored, kept six years in the ticket system as with other security
records, and deleted from the workstation after the hand-over.

**11. The routine checks are a script and a rota.** `routine_checks.py daily` reads the pods and workloads, the age of the last backup and of the last audit export, the failed sign-ins of the last 24 hours, use of the break-glass account and the administrator events by actor;
`weekly` adds certificate expiry, volume use, the audit archive's projected size and the age of the
last image scan. The thresholds are in the script's header and in `routine-checks.md`: a backup
older than 36 hours fails (the nightly schedule plus a night's tolerance), an export older than 130 minutes fails (hourly plus a margin), certificates warn at 30 days and fail at 7, volumes warn at 70% and fail at 90%, and an image scan older than 7 days warns. The administrator on duty skims the administrator events daily; a
second person who is not named in them reads a week of them; the access review reads a quarter.

**12. The role matrix is completed from the test, not from memory.** The 78 cells (six roles by
thirteen pages) are generated from the same table the sample applications enforce and
`test_sso.py grid` tests, each with a one-line reason, and `verify_phase7.sh` compares every cell
with that table. The matrix also lists who may do what in Keycloak and in Kubernetes, with the
bootstrap administrator retired.

### Process

All commands run from the repository root with `. scripts/k8s_env.sh` sourced in each terminal.

1. The automation client reads the master realm's events. `admin_setup.py create` grants the role
   `view-events` on `master-realm` to a new installation. The installation of Phase 6 had been
   created without it, and the bootstrap administrator that `create` needs was already deleted, so
   the role was granted in the console (realm master, Clients, `iam-automation`, Service account
   roles, Assign role, Client roles, `view-events`). `audit_query.py breakglass` then printed
   `Stored master realm events for the account: N.`
2. `bash scripts/verify_phase7.sh` checked the files and the scripts.
3. Each runbook was performed on the cluster, with a ticket invented for it, in this order and
   with a clock: onboarding (`taylor.quinn`, Nursing), scheduled offboarding (the same user),
   role change (`casey.morgan`, Nursing to Medicine), authenticator reset (`casey.morgan`), urgent offboarding (`casey.morgan`, with an application session open, then the lever), break-glass (a sign-in, the daily check and `audit_query.py breakglass`, rotation, and an outage drill that scales Keycloak to zero and back), the access review (a roster of nine names, one finding resolved, further runs) and the daily and weekly checks.
4. After each rehearsal the places that were improvised were corrected in the runbook, and the
   record table at the foot of each runbook was filled in.

### Issues encountered

**The runbook did not say how to be in the right realm.** The first account was created in the
master realm, where the **Join Groups** dialog is empty because that realm has no department groups.
The console's realm name for the hospital is the display name `Hospital IAM (Fictional)`, not
`hospital`. Every console procedure now begins with a check of that name and of `#/hospital/` in the
address.

**A naming example was read as the rule.** The naming table listed `taylor.quinn2` as the form for
a duplicate, and the account was created with the numeral although `taylor.quinn` was free. The
account was deleted and created again, and the table now says the numeral is used only when
`user_status.py` finds the plain name taken.

**The break-glass code had expired before it was used.** The runbook printed the code and then
described the sign-in, so the 30-second code was stale by the time the password was typed. It is now
printed last. The second sign-in also has to be in a browser session where no administrator is
signed in: two private windows of one browser share a session.

**The daily check failed during the outage it exists to report.** With Keycloak scaled to zero,
`routine_checks.py daily` ended in a traceback (`RemoteDisconnected`) and, before that, reported
`all pod(s) are Running and Ready`, because a Deployment with no replicas has no pod to be unready.
The script now reports a dropped or refused connection as `the Keycloak checks stopped: Keycloak did
not answer`, counts a pod that is shutting down as not ready (`terminating`), and checks that
Keycloak, PostgreSQL, nginx and the sample application each have all their replicas ready. The drill
was repeated: the check printed the terminating pod, `keycloak is scaled to zero` and the stopped
Keycloak checks, and the system was ready again after 9 seconds.

**The access review misread its input and could overwrite its own record.** A roster with a
one-column header was read as if the header were an employee (`username on the roster, no
account`); disabled accounts of people who had left were reported as not on the roster, which would
teach reviewers to ignore the finding; and two runs on one day wrote to the same folder, although
the runbook keeps the findings of both runs. The roster reader accepts a header with one or more
columns, a plain list, a byte-order mark and Windows line endings; only enabled accounts are
compared with the roster; each run writes a folder named by date and time.

**The first backup check failed on the cluster.** `verify_phase7.sh` reported the newest backup as 3.0 days old. The `postgres-backup` CronJob showed `LAST SCHEDULE <none>` and no events, although the node container reported `Up 7 days` and the audit export CronJob had run. The schedule is 02:30 UTC (21:30 in New York) with a one-hour start window (`startingDeadlineSeconds: 3600`), and a run that is missed is not made up. The cause was not proved by a log; it is consistent with the workstation sleeping at 21:30 each night, since the cluster runs on it. `bash scripts/backup_now.sh` took a backup and the check passed, and the audit export, which the daily check also reported as late, was run by hand with `bash scripts/audit_export_now.sh`. The checks found it, which is what they are for.

**The rotation's proof sign-in was refused when it followed the enrolment.** In testing outside the
cluster, the sign-in that proves the new credentials used the same 30-second code step as the
enrolment, and Keycloak refuses a code it has already seen. `rotate-break-glass` waits for the next
step before it signs in.

### Observations

- *Time taken, as recorded in the runbooks.*

  | Runbook | Subject | Elapsed |
  |---|---|---|
  | Onboarding | `taylor.quinn`, Nursing | 40 min 12 s overall, including two corrected mistakes; about 9 min from the account's creation to the final check |
  | Offboarding, scheduled | `taylor.quinn` | 8 min 11 s from the first action: console steps 1 min 38 s, refused sign-in 3 min 29 s after disabling |
  | Offboarding, role change | `casey.morgan` | 1 min 28 s |
  | Offboarding, urgent | `casey.morgan` | 6 min 13 s; the application restart took 2 s and the open EHR page then asked for a sign-in |
  | Authenticator reset | `casey.morgan` | 11 min 57 s, of which about 4 min was the identity check |
  | Break-glass | account `break-glass` | 15 min 26 s from the first step to the end of the rotation; the console session lasted 28 s; the outage drill, repeated after the fix, took 9 s |
  | Access review | nine roster names | 28 min from the first run to the console change (17:09 to 17:37), most of it reading and re-running after the script fixes |
  | Routine checks | daily, weekly | 2 s and 4 s (the script's run time, not the reading of its output) |

- *Onboarding left the records the runbook predicts.* `audit_query.py admin-actions 1` listed the creation of the user and the setting of the temporary password under `ivy.it.admin`, and, once the realm and the username were corrected, the `user_status.py` check of the runbook confirmed the account's group and role. A group chosen on the Add user form is part of the creation record on a Keycloak 26.8.2 outside the cluster and has no separate group-membership event; leaving and joining a group later are recorded as separate events.
- *Offboarding ended in the state the runbook names.* `user_status.py` reported the account
  disabled, in no group, with no hospital role, no direct role, 0 sessions and 0 offline sessions,
  and the refused sign-in was recorded as `LOGIN_ERROR` with `error=user_disabled`. That a disabled
  account keeps its open sessions until they are ended was observed on a Keycloak 26.8.2 outside the
  cluster; on the cluster the sessions had been ended by the runbook before they were counted.
- *The authenticator reset behaved as written.* After the credential was deleted and the sessions
  ended, `user_status.py` showed `Authenticator NOT ENROLLED` and 0 sessions, the next sign-in asked
  for a new authenticator (`UPDATE_TOTP`), and the password was unchanged.
- *The break-glass record is complete.* The deliberate sign-in (16:43:59 local) and the sign-out
  (16:44:27) were in Keycloak's stored master-realm events and in the live pod log, and
  `audit_query.py breakglass` listed them. The daily check failed on the account's use, as designed: it counted 4 sign-ins in 24 hours (the drill of Phase 6, the deliberate use, the rotation's enrolment and the rotation's proof).
  The rotation kept the account's id, wrote a new sealed file (mode 600), and `admin_setup.py status`
  afterwards reported the two named administrators and the break-glass account each with a password
  and an authenticator and no temporary administrator.
- *The access review of the cluster.* The first run had 21 findings; after the reader and roster fixes 17; after `former.employee` (disabled) left Nursing, 16. Fifteen of those are demo accounts that were loaded by script and never signed in; the sixteenth is the roster name `ghost.person`, which has no account. The output files are written with mode 600 in a folder of mode 700.
- *The weekly check on the cluster.* `hospital-ca` expires in 357 days and `hospital-tls` in 82
  (renewal scheduled for 2027-02-06); PostgreSQL's data directory held 68.8 MiB of 5 GiB, the backup
  volume 1.8 MiB (seven backups) of 2 GiB and the audit archive 309.2 KiB (four days) of 2 GiB; at
  77.3 KiB a day the archive needs 165.3 MiB for 2190 days; the last image scan was 0.7 days old.
- *The final role matrix agrees with the test.* Every one of its 78 cells is the same as the page
  table in `scripts/test_sso.py`, which `test_sso.py grid` passed 20 of 20 against on the cluster
  (Phase 6).

### Verification

| Check | Result |
|---|---|
| Runbooks | Six files, each with a summary table and a rehearsal record; the offboarding runbook states the measured window (297 s served, 302 s refused) and the emergency lever; the break-glass runbook has use, detection, afterwards and the identity-system-down procedure; the authenticator reset puts the identity check first; every script the runbooks name exists |
| Role matrix | All 78 cells present with a reason, each equal to the page table of the applications and the test; the operator matrix present with the bootstrap administrator retired |
| Scripts | The five changed or new Python scripts compile; `.gitignore` lists `access-review/` |
| Against the cluster | `user_status.py` reads a user and its expectations hold; `access_review.py` writes its four files with mode 600; `audit_query.py breakglass` reads the master realm's events; `routine_checks.py daily` runs and nothing but a break-glass sign-in fails |
| The whole phase | `verify_phase7.sh` ended `0 failure(s), 7 warning(s)` before the rehearsal records were written, six of the warnings being the empty records |
| Earlier phases | The Phase 6 results stand; no manifest or image changed |

### State at the end of Part 2, Phase 7

```
hospital-iam/
  scripts/
    user_status.py          read-only state of one user, with --expect conditions
    access_review.py        quarterly export and findings, read-only
    routine_checks.py       daily and weekly checks, read-only
    audit_query.py          also: breakglass, admin-actions, signins --realm
    admin_setup.py          also: rotate-break-glass, break-glass-code
    verify_phase7.sh        checks the runbooks, the role matrix and the scripts
  docs/
    role-matrix.md          final: 78-cell grid with reasons, operator matrix
    runbooks/
      onboarding.md  offboarding.md  mfa-reset.md
      break-glass.md  access-review.md  routine-checks.md
  access-review/            git-ignored: the quarterly exports
```

The runbooks, the checks and the role matrix are complete. The mapping of the design decisions to
the access-control and audit requirements of a hospital is not done.

### Limitations

- *Nothing runs the checks and nothing alerts.* `routine_checks.py` is run by a person; a missed
  day is a missed check. Break-glass use, a failed backup and a full volume are found only when the
  check is run.
- *A cluster that runs on a workstation skips what is scheduled while the workstation is off or
  asleep, beyond the start window.* After the first backup check failed, the start windows were
  widened from one hour to 12 hours for `postgres-backup` and to 3 hours for `audit-export`
  (`startingDeadlineSeconds` 43200 and 10800), so a workstation that wakes within the window runs
  the missed Job on waking, and several missed hourly exports become one. Beyond the window the run
  is still skipped, and the daily check finds it and `backup_now.sh` or `audit_export_now.sh` takes
  it by hand. The wider windows were applied and read back from the cluster, but not tested by
  putting the workstation to sleep. A production node is always on.
- *The rehearsals were performed by one person.* Every row of the record tables is `ivy.it.admin`.
  The second person of the break-glass procedure, the manager's confirmation in the authenticator
  reset and the department owners' confirmations in the access review were played on paper. The
  identity check was written in the ticket and not performed on a real person.
- *Three branches were not exercised.* The lost-or-stolen-phone variant of the authenticator reset
  (which also replaces the password), the deletion of an account disabled for more than 365 days
  (no account is that old), and a break-glass use for a real change. The sealed printed copy of the
  break-glass credentials is a statement in the runbook that nothing verifies.
- *Console wording belongs to Keycloak 26.8.* The click paths use the console's current labels
  (`Logout all sessions`, `Set password`, `Leave`, and the dialog texts). A major console change
  would make them stale, and the runbooks should be walked again after every Keycloak minor
  upgrade (`docs/upgrade.md`).
- *Some facts were observed outside the cluster.* That a disable leaves sessions open, and that
  six wrong passwords lock an account on 26.8.2 (the sixth attempt is refused),
  were measured on a Keycloak 26.8.2 outside the cluster. The lockout was not repeated on the
  cluster.
- *The roster comparison is by username.* A roster that lists people by another identifier needs
  a column named `username`. The last sign-in is known only within the 90 days of stored events.
- *`rotate-break-glass` reads Keycloak's sign-in page.* It enrols the new authenticator by posting
  the page's own forms, so a changed theme or a new required step would stop it with a message that
  says the password has already changed and the command can be run again. The new file is written
  only after the enrolment succeeds.
- *The thresholds, retention periods, approvers' titles and the procedure for declaring downtime
  are choices for a fictional hospital,* not requirements; a hospital's own policy replaces them.
- *The export of the access review holds names and group membership.* It is protected by file
  modes and by being ignored by Git; encrypting it for the ticket and deleting the folder are steps
  of the runbook that a person performs.

---

## Part 2, Phase 8: HIPAA mapping, final documentation and a rebuild from scratch

### Goal

Connect each design decision to the access-control and audit provisions of the HIPAA Security Rule that a
hospital's IT department would have to satisfy, finish the documentation set, write a five-minute
demonstration, and prove that the repository can rebuild the whole system: delete the cluster, build it
again from a clean checkout, run every test, and fix every gap the rebuild exposes. The mapping is in
`docs/hipaa-mapping.md`, the demonstration in `docs/demo-script.md`, and the rebuild commands in the
README section "Rebuilding the whole system from a clean checkout". This section records how they were
arrived at, the time the rebuild took and the four defects it found.

### Environment

| Item | Value |
|---|---|
| Dates | 2026-12-15 and 2026-12-16 (regulatory sources); the rebuild ran on 2026-12-16 from 07:33:07 to 10:04:01 local time (UTC-05:00) |
| Workstation | macOS on Apple silicon; Docker 29.7.2 with 7.7 GB of memory and 11 CPUs; kubectl client v1.36.1; kind v0.33.0; Python 3.9.6 |
| Cluster built | One kind node, `kindest/node` v1.36.4; Calico v3.33.0 (operator v1.44.0); cert-manager v1.21.3 |
| Software | Keycloak 26.8.2 (image `hospital-iam-keycloak:0.8.1`), PostgreSQL 17.12, nginx 1.30.7, application image `hospital-iam-app:0.6.2`; all as pinned in `versions.env` |
| Repository | Branch `part2`, cloned at commit `843f9af` and brought forward during the rebuild by the four commits listed under "Issues encountered" |
| New documents | `docs/hipaa-mapping.md`, `docs/demo-script.md` |
| Changed documents | `README.md` (status, layout, pinned versions, the rebuild section), `docs/testing-guide.md`, `docs/upgrade.md`, `docs/backup-restore.md`, `docs/audit-logging.md` |
| Changed code | `k8s/base/keycloak.yaml`, `k8s/base/audit.yaml`, `scripts/restore_db.sh`, `scripts/test_audit.py`, `scripts/verify_phase3.sh`, `scripts/verify_phase5.sh`, `scripts/verify_phase6.sh` |

### Decisions

**1. The mapping says "supports", dates its sources and separates what is required from what is proposed.**
Every row of `docs/hipaa-mapping.md` names the provision of 45 CFR Part 164, whether it is required or
addressable, the evidence in this repository (a configuration value, a test, a runbook or a measurement),
and the gap or limit that the evidence leaves. The document states what it does not cover (risk analysis,
training, business associate agreements, physical safeguards, incident response, encryption of the
database volume at rest) and has a separate section for the January 2025 proposal, which is a proposal and
not a requirement. The regulatory status was checked on 15 and 16 December 2026 against the eCFR, the Federal
Register and HHS, and the date is written in the document. Between the two checks one item changed that
matters for the sources: a final Privacy Rule of 16 November 2026 (published 19 November) was found, and the
mapping states that summaries report the minimum necessary standard unchanged and that the rule's text of
164.514(d) was not read.

**2. What "from scratch" means here, and what it does not.** The old cluster was deleted (`kind delete
cluster`), the folders that hold the previous backup key and administrator files were moved aside, and the
system was built in a new directory from a new clone with a new `.env` of generated values, so nothing from
the old installation could be reused: not a Secret, a certificate, an administrator or a backup key. The
previous `.env`, administrator folder and backup folder were kept outside the repository under a
`.pre-cleanroom` name. Two things were not cold: Docker's image cache survived, so the Docker builds could
start from cached layers, and the rebuild was made from branch `part2` and not from a tag (see
"Limitations").

**3. A gap is fixed in the repository, not worked around in the instructions.** Each time a step failed,
the cause was found, the repository was changed and committed, the clean checkout pulled the commit, and the
step was run again, so that the final README sequence needs no knowledge that is not in the files.

**4. Keycloak waits for PostgreSQL in an init container.** On the first start of the whole system every pod
is created at once, and Keycloak exits when its first database connection is refused, so it crashed once and
was restarted by Kubernetes. A restart worked, but a clean installation that begins with `RESTARTS 1` and an
`ERROR: Failed to start server` in its log is not a clean start. A readiness check on Keycloak cannot help,
because the process is not running when it fails. The init container `wait-for-postgres` runs `pg_isready`
against the `postgres` Service, with the PostgreSQL image that is already on the node (so there is no new
image to pin), the same restricted security settings as the other containers and a small resource request
and limit.

**5. nginx's error log has no request id and is not required to.** The request id is part of the access log
format, which the manifest defines. nginx's own error log has a fixed format. The check now requires the id
on access-log lines and still checks every nginx line, error lines included, for a query string. The error
lines are useful: they are where the allow-list's refusals of the administration name are recorded.

**6. The restore starts Keycloak from the whole base.** `restore_db.sh` applies `k8s/base` with kustomize and
not the Keycloak file on its own, because the file names a ConfigMap that only kustomize completes.

**7. The README's rebuild section is the quick start for Part 2,** and the per-phase sections stay as the
record of how each part was built. Each of them states where a later phase changed a command.

**8. The demonstration has three scenes and a fixed budget** (three logins become one; disable a user and
show the effect; lose the database and restore it), with a preparation list and a recovery table, so that
every figure it quotes can be traced to a test in this record.

### Process

1. The regulatory text was read first: 45 CFR 164.306, 164.308, 164.312, 164.316 and 164.514(d) on the eCFR,
   the Federal Register entry of the January 2025 proposal, the HHS fact sheet on it, and the status of the
   rulemaking. Each table row was written from a piece of evidence that exists in the repository.
2. The rebuild was run in steps: safety copies, deletion and a new clone with a generated `.env`;
   the preflight, the cluster and Calico; cert-manager, the certificate authority and its trust, and the
   Secrets; the images and the backup key; `k apply -k k8s/base` and the rollouts; the fictional users and
   the master realm's frontend URL; the first backup; the administrators; the realm settings and the checks;
   the six `verify_phase*` scripts; and the restore drill. The commands are those of the README section.
3. Each failure was diagnosed from the cluster, fixed in the repository, committed and pulled into the clean
   checkout, and the step was run again (see the next section).
4. The documents were written after the rebuild, from the commands that worked, and the figures in them were
   compared with the recorded outputs.

### Issues encountered

**1. Keycloak crashed once on the first start.** `RESTARTS 1` appeared on the Keycloak pod, and the log of
the previous container held a refused connection to PostgreSQL and `Failed to start server in
(production) mode`. Cause: Keycloak started before PostgreSQL accepted connections (decision 4). The first
version of the init container never finished: its pod stayed at `Init:0/1` with the log line
`waiting for postgres` repeating and did not finish. `pg_isready` answered `no attempt` (exit status 3) and, run with
`-U postgres`, `accepting connections` (exit status 0): the pod runs as user ID 1000, which has no name in
the PostgreSQL image, and without a user name `pg_isready` cannot form its request. The command now carries
`-U postgres`, as the server's own probes do. Proof: PostgreSQL was scaled to zero and the Keycloak pod
deleted; the new pod stayed at `Init:0/1` printing `waiting for postgres`, and when PostgreSQL was scaled
back up it started with `RESTARTS 0`. Commit `39384fe`.

**2. One check failed because of a log line that is not an access line.** `test_audit.py` ended with 14
passed and 1 failed: the check that every nginx log line ends with a request id found one line without. The
line was an error-log line, `[error] ... access forbidden by rule`, written by nginx when `test_isolation.sh`
presented an address outside the allow-list of the administration name. The audit test read it because it
reads everything the nginx pod printed in the last 15 minutes. The same flaw was in `verify_phase6.sh`, which
counts nginx's last 200 lines. Cause: nginx's error log has a fixed format of its own (decision 5). Both
scripts now separate the error-log lines (a date and time in the form `2026/12/16 HH:MM:SS` followed by `[`)
from the access-log lines. After the change the audit test ended `15 passed, 0 failed` with 410 access-log
lines checked for a request id, one error-log line set aside, and 411 lines checked for a query string.
Commit `62331a3`.

**3. The verification scripts could not read the Keycloak manifest any more, and one image pin had drifted.**
`verify_phase3.sh`, `verify_phase5.sh` and `verify_phase6.sh` each read the image of Keycloak with a search
for `image:` lines in `k8s/base/keycloak.yaml` and expected one line. The init container added a second, so
each reported that the image differed from `KEYCLOAK_LOCAL_IMAGE`; `restore_db.sh` used the same search and
would have printed a false warning. They now skip the line of the PostgreSQL image. Separately,
`verify_phase6.sh` and `sync_image_pins.py --check` reported that `k8s/base/audit.yaml` carried the Python
digest `7249d558...` while `versions.env` and `app/Dockerfile` carried `168d3a5d...`. The history shows the
cause: commit `04da7e4` (Phase 6) changed the pin in `versions.env` and `audit.yaml` from the older digest to
the newer, and commit `7a2e42b` (the Phase 7 change to the CronJob start windows) wrote the older digest back
into `audit.yaml`, because the copy of the file that was committed predated the Phase 6 pin. The check that
would have caught it, `sync_image_pins.py --check`, had not been run since. `sync_image_pins.py` rewrote the
line. Commit `cbb273e`.

**4. The restore drill's last step could not start Keycloak.** `restore_db.sh --rebuild-volume` restored the
database (14 user rows) and then ran `kubectl apply -f k8s/base/keycloak.yaml`, which rolled out a Keycloak
pod that stayed at `Init:0/1` until the script's 420 seconds ended: `error: timed out waiting for the
condition`. The pod's event was `MountVolume.SetUp failed for volume "password-blocklist" : configmap
"keycloak-password-blocklist" not found`. Since Phase 6 the blocklist is a ConfigMap generated by kustomize,
whose name carries a hash (`keycloak-password-blocklist-5gk8c2hc98`), and kustomize rewrites the reference in
the Deployment; the file applied alone still names the unhashed ConfigMap. The restore drill had last been
run in Phase 5, before the blocklist existed, and nothing in Phases 6 and 7 ran it again. The script now
applies the whole base with `kubectl apply -k k8s/base`. The broken Deployment of the first attempt was
repaired with the same command, the checks of that drill passed, and the whole drill was run again with the
fixed script (see "Observations"). Commit `c8013c6`. The same defect was in the upgrade procedure
(`docs/upgrade.md`, step 6) and in the upgrade commands of the README and the testing guide, which are
corrected to `k apply -k k8s/base`.

**5. Two mistakes of the rebuild instructions, corrected in the README.** The first instructions removed the
bootstrap variables from `.env` before `retire-bootstrap` and did not delete the Secret `keycloak-admin`. The
first order worked only because the shell still held the variables from an earlier step; the Secret remained,
and `verify_phase6.sh` reported `Secret keycloak-admin still exists` and a warning that the shell still held
`KC_BOOTSTRAP_ADMIN_PASSWORD`. The README now runs `retire-bootstrap` first and then removes the variables,
deletes the Secret and unsets the variables. A second point is stated in the README: the two named
administrators must sign in once, to set a password and enrol an authenticator, before `retire-bootstrap`
will run, and `admin_setup.py status` reports them as not enrolled until they do (`Fewer than two named
administrators have finished enrolment`). A third is a small one: `k get tigerastatus` prints `No resources
found` for the first seconds after Calico is created.

### Observations

- *The rebuild took 2 hours 30 minutes 54 seconds on the wall clock*, from 07:33:07 to 10:04:01 on
  2026-12-16. That figure includes the diagnosis and repair of the four defects above, waiting for a Keycloak
  start that could not succeed (420 seconds), and the pauses between steps. It is not the time of an
  uninterrupted rebuild, which was not measured.

  The recorded points are: start 07:33:07; the cluster, Calico and the Secrets checked by about 07:54; the
  init-container fix pulled by about 08:40; `test_audit.py` passing by about 09:13; the first restore drill
  timing out by about 09:56; and the end, 10:04:01. The times other than the start and the end are those at
  which the outputs were reported, not measured times of the steps.

- *The images came from Docker's cache where they could,* so the time before the deployment is shorter than
  on a machine that has never built them. No time for a cold machine is claimed.
- *The first backup of the new cluster* was verified: 101 tables with data, and the checksum recorded in the
  cluster matched the copy on the workstation.
- *The audit export on the new cluster* wrote 5 files and 22 lines from 7 pods, with 0 days pruned.
- *The administrators were created as in Phase 6.* `retire-bootstrap` refused until both named
  administrators had enrolled, then deleted the bootstrap administrator and reported that its credentials
  were refused (HTTP 400).
- *The restore drill, run again with the fixed script.* The backup of 15:01:36 UTC was restored 7 seconds
  later with `--rebuild-volume --yes`. Keycloak was out of service for 42 seconds: decrypting and preparing 1,
  Keycloak stopped to database restored 14, database restored to Keycloak ready 28; the whole script took 43.
  The user created after the backup was gone, the drill user signed in with the existing authenticator and was
  not asked to enrol again, and the realm's signing keys and the master realm's frontend URL were
  unchanged. The Phase 5 drill took 21 seconds; the longer start of Keycloak (28 seconds against 7) was not
  investigated further.
- *The revocation window on the new cluster.* The EHR served a disabled, signed-out user for 296 seconds and
  refused access at 301; the second case of the test, which includes
  an application restart, ended access after 13 seconds.

### Verification

| Check | Result |
|---|---|
| Workstation and cluster | `preflight.sh` `0 failure(s), 0 warning(s)`; every row of `tigerastatus` Available; `verify_phase2.sh` `0 failure(s), 0 warning(s)` |
| Start order | PostgreSQL scaled to zero and Keycloak deleted: the new pod waits at `Init:0/1`, then starts with `RESTARTS 0` once PostgreSQL returns |
| Realm | `apply_realm_settings.py --check`: every line `[ OK ]` |
| Network | `test_isolation.sh` `16 passed, 0 failed` |
| Sign-in and roles | `test_sso.py grid` `20 passed`; `admin` `6 passed`; `revocation` `4 passed` (all with `0 failed`) |
| Kubernetes roles | `test_rbac.sh`: every answer matches the expectation (49 cases) |
| Audit | `test_audit.py` `15 passed, 0 failed`; `check_logs_clean.sh` `11 passed, 0 failed`, none of the nine secret values of `.env` in any log |
| Phases 2 to 5 | `verify_phase2.sh` to `verify_phase5.sh`: `0 failure(s), 0 warning(s)` after the repairs |
| Phase 6 | `verify_phase6.sh` `0 failure(s), 1 warning(s)`: the two CRITICAL findings in the PostgreSQL image, accepted with reasons in `docs/image-security.md` |
| Phase 7 | `verify_phase7.sh` `0 failure(s), 1 warning(s)`: a break-glass sign-in in the last 24 hours, made by the drill of the rebuild |
| Restore drill | `Keycloak is ready.`; `test_restore.py verify` `5 passed, 0 failed` |
| Documents | `docs/hipaa-mapping.md`: eleven rows, each with its provision, type, evidence and gap; every figure of the documents compared with the outputs recorded above |

### State at the end of Part 2, Phase 8

```
hospital-iam/
  README.md                  status Complete; the rebuild section is the Part 2 quick start
  k8s/base/keycloak.yaml     init container wait-for-postgres
  k8s/base/audit.yaml        Python image pin equal to versions.env
  scripts/restore_db.sh      starts Keycloak with kubectl apply -k k8s/base
  scripts/test_audit.py      request-id check on access-log lines only
  scripts/verify_phase3.sh, verify_phase5.sh, verify_phase6.sh   read the Keycloak image, skip the init container
  docs/
    hipaa-mapping.md         design decisions against 45 CFR 164, with the status of the proposed rule
    demo-script.md           the five-minute demonstration
    build-process.md         this section
```

Part 2 is complete: the Git tag `part2-complete` marks the commit that holds these files.

### Limitations

- *The rebuild was not made from the tag.* It was made from branch `part2`, cloned at `843f9af` and brought up to
  date with four commits during the run. The tag `part2-complete` marks a later commit that includes those
  commits and the documents, and a second rebuild from the tag was not made.
- *The README was written from the rebuild and not followed by a second person.* The rebuild followed the
  same commands, given as numbered steps during the run, and the README section was written afterwards from
  the ones that worked. That the README alone reproduces the system rests on those commands being the ones
  that were run; it was not tested by following the README text.
- *The rebuild is not a cold-machine time.* Docker's cache and the base images were present, and the time
  includes the repairs and the pauses.
- *The upgrade procedure was not run again.* Its command was corrected to `k apply -k k8s/base`, the form
  that the restore, the rollout of Phase 6 and the rebuild all used, but the upgrade and its rollback were
  not rehearsed after Phase 6.
- *The first sign-in of the two named administrators was made by hand in a browser,* as the procedure says,
  and is not automated.
- *nginx's error log records the request line as it was received.* A refused request that carries a query
  string would be written to that log with it, whereas the access log never holds one. The refusals seen in
  the rebuild carried none, and a request with a query string was not tried.
- *The regulatory status is a status on a date.* The mapping was checked on 15 and 16 December 2026; the
  proposed Security Rule had not been finalized, and the Privacy Rule of November 2026 was read through
  summaries for the one provision this project cites. Both should be checked again before the document is
  relied on.
- *Evidence in the mapping is the evidence of a fictional installation.* The numbers are this project's
  choices and tests, and the mapping is not legal or compliance advice.
