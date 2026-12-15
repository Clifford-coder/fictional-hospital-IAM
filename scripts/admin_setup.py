#!/usr/bin/env python3
"""Part 2, Phase 6: replace the bootstrap administrator with accountable administrator accounts.

Keycloak creates one administrator, from KC_BOOTSTRAP_ADMIN_USERNAME / _PASSWORD, the first time
it starts. That account is shared in spirit (its password sits in .env), has no authenticator and
is not tied to a person. This script sets up what replaces it in the master realm:

  named administrators   one account per person, each with a temporary password and a required
                         authenticator (TOTP) enrollment at the first sign-in
  break-glass account    one sealed account, password and authenticator secret written to a file
                         outside the repository, for the day the named accounts cannot be used
  iam-automation client  a service-account client for the repository's scripts; its roles cover the
                         hospital realm (and read-only on the master realm, events included), not the whole server
  master realm audit     events and administrator events switched on, TOTP enrolment made the
                         default for every new master account, a password policy and brute-force
                         protection for the master realm

Subcommands (run from the repository root, with the environment loaded: . scripts/k8s_env.sh):
    python3 scripts/admin_setup.py create [NAME ...]    create everything above; the named
                                                        administrators default to ivy.it.admin and
                                                        sam.it.admin. Idempotent. Needs the
                                                        bootstrap administrator in .env.
    python3 scripts/admin_setup.py status               read everything back and report; exit 1 if
                                                        anything is not as designed
    python3 scripts/admin_setup.py drill-break-glass    sign in once to the administration console
                                                        as the break-glass account to prove the
                                                        sealed credentials work
    python3 scripts/admin_setup.py retire-bootstrap     delete the bootstrap administrator, after
                                                        checking that its replacements work
    python3 scripts/admin_setup.py break-glass-code     print the current six-digit authenticator code of the
                                                        break-glass account, computed from the sealed file
                                                        (the secret itself is never printed)
    python3 scripts/admin_setup.py rotate-break-glass   give the break-glass account a new password and
                                                        a new authenticator secret and write them to the
                                                        sealed file; asks for the sign-in of a named
                                                        administrator (password and authenticator code)

Files are written to ADMIN_SECRETS_DIR (default ~/.hospital-iam-admin, mode 700), each with mode 600:
    initial-passwords.txt   the temporary passwords of the named administrators
    break-glass.txt         the break-glass account's username, password and authenticator secret
Secrets are never printed. Standard library only; works with the macOS system Python 3.9.

Environment:
    KC_BOOTSTRAP_ADMIN_USERNAME, KC_BOOTSTRAP_ADMIN_PASSWORD   for create and retire-bootstrap
    KC_AUTOMATION_CLIENT_SECRET     the secret the iam-automation client is given (create) or uses
    KEYCLOAK_ADMIN_URL              default: a temporary kubectl port-forward to the keycloak Deployment
    ADMIN_URL, CA_FILE              for drill-break-glass and rotate-break-glass (defaults as in scripts/test_sso.py)
    ROTATE_ADMIN_USERNAME           rotate-break-glass: the named administrator (asked for if unset); the
                                    password and the authenticator code are always asked for, never read
                                    from the environment
"""
import base64
import getpass
import hashlib
import json
import os
import re
import secrets
import stat
import string
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc_auth
import test_sso as t

SECRETS_DIR = os.path.expanduser(os.environ.get("ADMIN_SECRETS_DIR", "~/.hospital-iam-admin"))
PASSWORDS_FILE = os.path.join(SECRETS_DIR, "initial-passwords.txt")
BREAK_GLASS_FILE = os.path.join(SECRETS_DIR, "break-glass.txt")
BREAK_GLASS_USER = "break-glass"
DEFAULT_NAMED = ["ivy.it.admin", "sam.it.admin"]
AUTOMATION_ID = os.environ.get("KC_AUTOMATION_CLIENT_ID", "iam-automation")

# Roles of the service account. "hospital-realm" is the client that holds the hospital realm's
# management roles, "master-realm" the master realm's.
HOSPITAL_ROLES = ["view-realm", "manage-realm", "view-users", "manage-users", "query-users", "query-groups",
                  "view-clients", "manage-clients", "query-clients", "view-events", "manage-events"]
MASTER_ROLES = ["view-realm", "view-users", "view-events"]

# Master realm settings (days are written as seconds, as Keycloak stores them).
USER_EVENTS_SECONDS = 90 * 86400
ADMIN_EVENTS_SECONDS = 365 * 86400
MASTER_POLICY = "length(14) and notUsername and passwordHistory(5) and passwordBlacklist(hospital-blocklist.txt)"

FAILS = 0


def say(tag, msg):
    print("[%s] %s" % (tag, msg))


def ok(msg):
    say(" OK ", msg)


def bad(msg):
    global FAILS
    FAILS += 1
    say("FAIL", msg)


def info(msg):
    say("info", msg)


def random_password(length=28):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length - 4)) + "-" + secrets.choice(string.digits) + \
        secrets.choice(string.ascii_lowercase) + secrets.choice(string.ascii_uppercase)


def secure_write(path, text):
    os.makedirs(SECRETS_DIR, mode=0o700, exist_ok=True)
    os.chmod(SECRETS_DIR, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


class Api(t.Admin):
    """The admin API with an explicit credential (the bootstrap administrator or the automation client)."""

    def __init__(self, base, force=None):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.token = None
        self.token_time = 0
        self.force = force

    def _token(self):
        if self.token and time.time() - self.token_time < 40:
            return self.token
        form = kc_auth.token_form(self.force)
        if form is None:
            sys.exit(kc_auth.MISSING)
        status, body = self.call("POST", "/realms/master/protocol/openid-connect/token", form=form, auth=False)
        if status != 200:
            hint = ""
            if self.force == "bootstrap" and status == 400:
                hint = (" An account that is not fully set up (a pending required action) is refused here; "
                        "delete it in the administration console as a named administrator instead.")
            sys.exit("Keycloak refused the sign-in of %s (HTTP %s).%s" % (self.force or kc_auth.describe(), status, hint))
        self.token, self.token_time = body["access_token"], time.time()
        return self.token

    def raw(self, method, path, **kw):
        """(status, body, headers); the error case of _raw has no headers, so pad it."""
        result = self._raw(method, path, **kw)
        return result if len(result) == 3 else (result[0], result[1], None)


def find_user(api, username):
    q = urllib.parse.urlencode({"username": username, "exact": "true"})
    status, body = api.call("GET", "/admin/realms/master/users?" + q)
    return body[0] if status == 200 and body else None


def client_id_of(api, client_id):
    status, body = api.call("GET", "/admin/realms/master/clients?" + urllib.parse.urlencode({"clientId": client_id}))
    return body[0]["id"] if status == 200 and body else None


def realm_roles(api, client_id, names):
    cid = client_id_of(api, client_id)
    status, roles = api.call("GET", "/admin/realms/master/clients/%s/roles" % cid)
    if status != 200:
        sys.exit("Could not read the roles of %s (HTTP %s)." % (client_id, status))
    have = {r["name"]: r for r in roles}
    missing = [n for n in names if n not in have]
    if missing:
        sys.exit("The client %s has no role(s) %s: is this Keycloak version different from 26.8?" % (client_id, ", ".join(missing)))
    return cid, [have[n] for n in names]


# --------------------------------------------------------------------------------------
# create
# --------------------------------------------------------------------------------------
def configure_master_realm(api):
    status, realm = api.call("GET", "/admin/realms/master")
    if status != 200:
        sys.exit("Could not read the master realm (HTTP %s)." % status)
    want = {"eventsEnabled": True, "eventsExpiration": USER_EVENTS_SECONDS, "adminEventsEnabled": True,
            "adminEventsDetailsEnabled": True, "eventsListeners": ["jboss-logging"],
            "passwordPolicy": MASTER_POLICY, "bruteForceProtected": True, "failureFactor": 5,
            "maxFailureWaitSeconds": 900, "permanentLockout": False,
            "ssoSessionIdleTimeout": 900, "ssoSessionMaxLifespan": 28800}
    changed = []
    for k, v in want.items():
        if realm.get(k) != v:
            realm[k] = v
            changed.append(k)
    attrs = realm.setdefault("attributes", {})
    if attrs.get("adminEventsExpiration") != str(ADMIN_EVENTS_SECONDS):
        attrs["adminEventsExpiration"] = str(ADMIN_EVENTS_SECONDS)
        changed.append("adminEventsExpiration")
    if changed:
        status, body = api.call("PUT", "/admin/realms/master", data=realm)
        if status != 204:
            sys.exit("Could not update the master realm (HTTP %s): %s" % (status, body))
        ok("master realm updated: %s" % ", ".join(changed))
    else:
        ok("master realm already has the audit, password and session settings")
    status, action = api.call("GET", "/admin/realms/master/authentication/required-actions/CONFIGURE_TOTP")
    if status == 200 and not (action.get("enabled") and action.get("defaultAction")):
        action.update({"enabled": True, "defaultAction": True})
        status, body = api.call("PUT", "/admin/realms/master/authentication/required-actions/CONFIGURE_TOTP", data=action)
        if status == 204:
            ok("every new master-realm account must now enrol an authenticator at its first sign-in")
        else:
            bad("could not make CONFIGURE_TOTP a default action (HTTP %s)" % status)
    elif status == 200:
        ok("CONFIGURE_TOTP is already a default action in the master realm")
    else:
        bad("could not read the CONFIGURE_TOTP required action (HTTP %s)" % status)


def ensure_automation_client(api):
    secret = os.environ.get("KC_AUTOMATION_CLIENT_SECRET", "")
    if len(secret) < 32 or re.search(r"[^A-Za-z0-9._-]", secret):
        sys.exit("KC_AUTOMATION_CLIENT_SECRET in .env must be at least 32 characters of letters, digits, '.', '_' or '-'.")
    cid = client_id_of(api, AUTOMATION_ID)
    rep = {"clientId": AUTOMATION_ID, "name": "IAM automation (repository scripts)", "enabled": True,
           "publicClient": False, "serviceAccountsEnabled": True, "standardFlowEnabled": False,
           "implicitFlowEnabled": False, "directAccessGrantsEnabled": False, "protocol": "openid-connect",
           "clientAuthenticatorType": "client-secret", "secret": secret,
           "description": "Service account for the scripts in the repository. Roles: hospital realm management, read-only master realm."}
    if cid is None:
        status, body, _ = api.raw("POST", "/admin/realms/master/clients", data=rep)
        if status != 201:
            sys.exit("Could not create the client %s (HTTP %s)." % (AUTOMATION_ID, status))
        cid = client_id_of(api, AUTOMATION_ID)
        ok("client %s created" % AUTOMATION_ID)
    else:
        status, body = api.call("PUT", "/admin/realms/master/clients/%s" % cid, data=rep)
        if status != 204:
            sys.exit("Could not update the client %s (HTTP %s)." % (AUTOMATION_ID, status))
        ok("client %s exists; its settings and secret were set from .env" % AUTOMATION_ID)
    # The admin API of Keycloak 26.8 accepts only tokens that carry the kc-admin-api scope.
    status, scopes = api.call("GET", "/admin/realms/master/client-scopes")
    scope_id = next((s["id"] for s in scopes if s["name"] == "kc-admin-api"), None) if status == 200 else None
    if scope_id:
        api.call("PUT", "/admin/realms/master/clients/%s/default-client-scopes/%s" % (cid, scope_id))
    else:
        bad("the client scope kc-admin-api does not exist: Keycloak older than 26.8 does not need it")
    status, sa = api.call("GET", "/admin/realms/master/clients/%s/service-account-user" % cid)
    if status != 200:
        sys.exit("The client has no service-account user (HTTP %s)." % status)
    for target, names in (("hospital-realm", HOSPITAL_ROLES), ("master-realm", MASTER_ROLES)):
        tid, roles = realm_roles(api, target, names)
        status, body = api.call("POST", "/admin/realms/master/users/%s/role-mappings/clients/%s" % (sa["id"], tid), data=roles)
        if status != 204:
            bad("could not assign the %s roles to the service account (HTTP %s)" % (target, status))
        else:
            ok("service account has %s: %s" % (target, ", ".join(names)))


def admin_role(api):
    status, role = api.call("GET", "/admin/realms/master/roles/admin")
    if status != 200:
        sys.exit("Could not read the master realm's admin role (HTTP %s)." % status)
    return role


def create_named(api, names):
    role = admin_role(api)
    lines = []
    for name in names:
        existing = find_user(api, name)
        if existing:
            ok("%s exists; left unchanged" % name)
            continue
        password = random_password()
        first = name.split(".")[0].capitalize()
        rep = {"username": name, "firstName": first, "lastName": "IT Administrator",
               "email": "%s@example.org" % name, "emailVerified": True, "enabled": True,
               "requiredActions": ["CONFIGURE_TOTP"],
               "credentials": [{"type": "password", "value": password, "temporary": True}]}
        status, body, _ = api.raw("POST", "/admin/realms/master/users", data=rep)
        if status != 201:
            bad("could not create %s (HTTP %s): %s" % (name, status, body))
            continue
        uid = find_user(api, name)["id"]
        api.call("POST", "/admin/realms/master/users/%s/role-mappings/realm" % uid, data=[role])
        lines.append("%s  %s" % (name, password))
        ok("%s created: temporary password, authenticator enrolment required at the first sign-in" % name)
    if lines:
        header = ("Temporary passwords of the named administrators (Part 2, Phase 6).\n"
                  "Each is valid for the first sign-in only; the account is then asked for a new password and an authenticator.\n")
        existing = ""
        if os.path.exists(PASSWORDS_FILE):
            with open(PASSWORDS_FILE) as f:
                existing = f.read()
        secure_write(PASSWORDS_FILE, (existing if existing else header) + "\n".join(lines) + "\n")
        ok("temporary passwords written to %s (mode 600)" % PASSWORDS_FILE)


def create_break_glass(api):
    if find_user(api, BREAK_GLASS_USER):
        ok("%s exists; left unchanged (its credentials are only in %s)" % (BREAK_GLASS_USER, BREAK_GLASS_FILE))
        return
    role = admin_role(api)
    password = random_password(32)
    raw_secret = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20))
    b32 = base64.b32encode(raw_secret.encode()).decode().rstrip("=")
    rep = {"username": BREAK_GLASS_USER, "firstName": "Break-glass", "lastName": "Sealed",
           "email": "break-glass@example.org", "emailVerified": True, "enabled": True,
           "credentials": [
               {"type": "password", "value": password, "temporary": False},
               {"type": "otp", "userLabel": "break-glass",
                "secretData": json.dumps({"value": raw_secret}),
                "credentialData": json.dumps({"subType": "totp", "digits": 6, "period": 30,
                                              "algorithm": "HmacSHA1", "counter": 0})}]}
    status, body, _ = api.raw("POST", "/admin/realms/master/users", data=rep)
    if status != 201:
        bad("could not create %s (HTTP %s): %s" % (BREAK_GLASS_USER, status, body))
        return
    created = find_user(api, BREAK_GLASS_USER)
    uid = created["id"]
    # CONFIGURE_TOTP is a default action of the realm, so Keycloak added it to this account; the
    # authenticator is already enrolled, so the account must not be asked to enrol another.
    created["requiredActions"] = []
    api.call("PUT", "/admin/realms/master/users/%s" % uid, data=created)
    api.call("POST", "/admin/realms/master/users/%s/role-mappings/realm" % uid, data=[role])
    issuer = urllib.parse.quote("Hospital IAM break-glass")
    text = ("Break-glass administrator (Part 2, Phase 6). Sealed: use only when no named administrator can sign in.\n"
            "Every use appears in the master realm's events and in the exported audit log.\n\n"
            "username          %s\n"
            "password          %s\n"
            "authenticator     %s   (base32 secret; time-based, 6 digits, 30 seconds, SHA-1)\n"
            "otpauth URI       otpauth://totp/%s:%s?secret=%s&issuer=%s&digits=6&period=30\n"
            % (BREAK_GLASS_USER, password, b32, issuer, BREAK_GLASS_USER, b32, issuer))
    secure_write(BREAK_GLASS_FILE, text)
    ok("%s created; credentials written to %s (mode 600)" % (BREAK_GLASS_USER, BREAK_GLASS_FILE))


def cmd_create(base, names):
    if kc_auth.token_form("bootstrap") is None:
        sys.exit("create needs the bootstrap administrator: KC_BOOTSTRAP_ADMIN_USERNAME and _PASSWORD in .env.")
    api = Api(base, force="bootstrap")
    configure_master_realm(api)
    ensure_automation_client(api)
    create_named(api, names or DEFAULT_NAMED)
    create_break_glass(api)
    print("\nNext: each named administrator signs in once at https://iam-admin.hospital.test to set a new password and enrol an authenticator.")


# --------------------------------------------------------------------------------------
# status
# --------------------------------------------------------------------------------------
def credentials_of(api, uid):
    status, body = api.call("GET", "/admin/realms/master/users/%s/credentials" % uid)
    return {c["type"] for c in body} if status == 200 else set()


def cmd_status(base):
    api = Api(base)
    info("signed in as %s" % kc_auth.describe())
    status, realm = api.call("GET", "/admin/realms/master")
    if status != 200:
        bad("could not read the master realm (HTTP %s)" % status)
        return
    attrs = realm.get("attributes") or {}
    checks = [("eventsEnabled", True), ("adminEventsEnabled", True), ("adminEventsDetailsEnabled", True),
              ("eventsExpiration", USER_EVENTS_SECONDS), ("bruteForceProtected", True),
              ("passwordPolicy", MASTER_POLICY)]
    for k, v in checks:
        (ok if realm.get(k) == v else bad)("master realm %s is %r" % (k, realm.get(k)) + ("" if realm.get(k) == v else " (expected %r)" % (v,)))
    got = attrs.get("adminEventsExpiration")
    (ok if got == str(ADMIN_EVENTS_SECONDS) else bad)("master realm adminEventsExpiration is %r" % got)
    if "jboss-logging" in (realm.get("eventsListeners") or []):
        ok("master realm events go to the log (jboss-logging)")
    else:
        bad("master realm events are not sent to the log")
    status, action = api.call("GET", "/admin/realms/master/authentication/required-actions/CONFIGURE_TOTP")
    if status == 200 and action.get("defaultAction") and action.get("enabled"):
        ok("CONFIGURE_TOTP is a default action in the master realm")
    else:
        bad("CONFIGURE_TOTP is not a default action in the master realm")

    status, admins = api.call("GET", "/admin/realms/master/roles/admin/users?max=200")
    if status != 200:
        bad("could not list the master realm's administrators (HTTP %s)" % status)
        return
    names = sorted(u["username"] for u in admins)
    info("accounts with the master realm's admin role: %s" % ", ".join(names))
    temporary = temporary_admins(api)
    for u in sorted(admins, key=lambda x: x["username"]):
        n = u["username"]
        if n.startswith("service-account-"):
            bad("%s is a service account with the admin role" % n)
            continue
        if n in temporary:
            continue   # reported below
        if not u.get("enabled"):
            info("%s is disabled" % n)
            continue
        creds = credentials_of(api, u["id"])
        if "otp" in creds and "password" in creds and not u.get("requiredActions"):
            ok("%s has a password and an authenticator and no pending required action" % n)
        elif n == BREAK_GLASS_USER:
            bad("%s lacks a password or an authenticator" % n)
        else:
            pending = ", ".join(u.get("requiredActions") or []) or "none"
            bad("%s has not finished enrolment (credentials: %s; pending required actions: %s)" % (n, ", ".join(sorted(creds)) or "none", pending))
    named = [u["username"] for u in admins if u["username"] != BREAK_GLASS_USER and not u["username"].startswith("service-account-")
             and u["username"] not in temporary]
    (ok if len(named) >= 2 else bad)("%d named administrator(s) (at least 2, so that one person leaving never locks the others out)" % len(named))
    (ok if BREAK_GLASS_USER in names else bad)("the break-glass account exists")
    if temporary:
        info("the bootstrap administrator has not been retired yet (%s)" % ", ".join(temporary))
    else:
        ok("the bootstrap administrator is gone: no temporary administrator exists in the master realm")


def temporary_admins(api):
    """Usernames of accounts Keycloak marked as temporary administrators (the bootstrap administrator)."""
    status, found = api.call("GET", "/admin/realms/master/users?" + urllib.parse.urlencode({"q": "is_temporary_admin:true", "max": 20}))
    return sorted(u["username"] for u in found) if status == 200 and isinstance(found, list) else []


# --------------------------------------------------------------------------------------
# drill-break-glass
# --------------------------------------------------------------------------------------
def read_break_glass():
    if not os.path.exists(BREAK_GLASS_FILE):
        sys.exit("%s does not exist." % BREAK_GLASS_FILE)
    text = open(BREAK_GLASS_FILE).read()
    user = re.search(r"^username\s+(\S+)", text, re.M)
    password = re.search(r"^password\s+(\S+)", text, re.M)
    secret = re.search(r"^authenticator\s+([A-Z2-7]+)", text, re.M)
    if not (user and password and secret):
        sys.exit("%s is not in the expected format." % BREAK_GLASS_FILE)
    return user.group(1), password.group(1), secret.group(1)


def cmd_code():
    _, _, b32 = read_break_glass()
    now = time.time()
    print("%s   (valid for %d more seconds)" % (t.totp_code(b32, int(now // 30)), 30 - int(now % 30)))


def cmd_drill():
    user, password, b32 = read_break_glass()
    person = t.Person(user)
    person.password, person.secret = password, b32
    verifier = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    console = t.ADMIN_URL + "/admin/master/console/"
    start = t.ADMIN_URL + "/realms/master/protocol/openid-connect/auth?" + urllib.parse.urlencode({
        "client_id": "security-admin-console", "redirect_uri": console, "response_type": "code",
        "scope": "openid", "code_challenge": challenge, "code_challenge_method": "S256"})
    browser = t.NoProxyOpener()
    page = browser.request(start)
    form = page.form("kc-form-login")
    if not form:
        bad("the sign-in page did not appear at %s (HTTP %s)" % (t.ADMIN_URL, page.status))
        return
    form["fields"].update({"username": person.username, "password": person.password})
    page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
    form = page.form("kc-otp-login-form")
    if not form:
        bad("the password was not accepted, or no authenticator code was asked for (page: %s)" % t.classify(page))
        return
    form["fields"]["otp"] = person.next_code()
    page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
    if page.status == 200 and page.url.startswith(console):
        ok("the break-glass account signed in with its password and authenticator and reached the administration console")
        info("this sign-in is recorded in the master realm's events; run the drill rarely and note it in the change log")
    else:
        bad("the sign-in ended at %s (HTTP %s)" % (page.url.split("?")[0], page.status))


# --------------------------------------------------------------------------------------
# rotate-break-glass
# --------------------------------------------------------------------------------------
class NamedApi(Api):
    """The admin API signed in as a named administrator: password and a current authenticator code,
    asked for here and used once; later tokens come from the refresh token."""

    def __init__(self, base, username, password, code):
        Api.__init__(self, base)
        self.refresh = None
        status, body = self.call("POST", "/realms/master/protocol/openid-connect/token", auth=False, form={
            "grant_type": "password", "client_id": "admin-cli", "username": username, "password": password, "totp": code})
        if status != 200:
            sys.exit("Keycloak refused the sign-in of %s (HTTP %s). Check the password and use a code that has not been used yet." % (username, status))
        self.token, self.token_time, self.refresh = body["access_token"], time.time(), body.get("refresh_token")

    def _token(self):
        if time.time() - self.token_time < 40:
            return self.token
        status, body = self.call("POST", "/realms/master/protocol/openid-connect/token", auth=False, form={
            "grant_type": "refresh_token", "client_id": "admin-cli", "refresh_token": self.refresh})
        if status != 200:
            sys.exit("The named administrator's session ended during the rotation (HTTP %s); rerun the command." % status)
        self.token, self.token_time, self.refresh = body["access_token"], time.time(), body.get("refresh_token", self.refresh)
        return self.token


def cmd_rotate(base):
    if not os.path.exists(t.CA_FILE):
        sys.exit("%s not found. Run from the repository root." % t.CA_FILE)
    username = os.environ.get("ROTATE_ADMIN_USERNAME") or input("Named administrator: ").strip()
    password = getpass.getpass("Password of %s: " % username)
    code = input("Authenticator code of %s: " % username).strip()
    api = NamedApi(base, username, password, code)
    ok("signed in as %s" % username)
    user = find_user(api, BREAK_GLASS_USER)
    if not user:
        sys.exit("The account %s does not exist; run `create` first." % BREAK_GLASS_USER)
    uid = user["id"]
    new_password = random_password(32)
    status, body = api.call("PUT", "/admin/realms/master/users/%s/reset-password" % uid,
                            data={"type": "password", "value": new_password, "temporary": False})
    if status != 204:
        sys.exit("Could not set the new password (HTTP %s): %s" % (status, body))
    ok("new password set")
    status, creds = api.call("GET", "/admin/realms/master/users/%s/credentials" % uid)
    for c in creds if status == 200 else []:
        if c["type"] == "otp":
            api.call("DELETE", "/admin/realms/master/users/%s/credentials/%s" % (uid, c["id"]))
    user = find_user(api, BREAK_GLASS_USER)
    user["requiredActions"] = ["CONFIGURE_TOTP"]
    status, body = api.call("PUT", "/admin/realms/master/users/%s" % uid, data=user)
    if status != 204:
        sys.exit("Could not require a new authenticator (HTTP %s)." % status)
    ok("old authenticator removed; a new one is required at the next sign-in")
    # Enrol the new authenticator through the sign-in page, as the account's own first sign-in would.
    person = t.Person(BREAK_GLASS_USER)
    person.password = new_password
    console = t.ADMIN_URL + "/admin/master/console/"
    verifier = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    start = t.ADMIN_URL + "/realms/master/protocol/openid-connect/auth?" + urllib.parse.urlencode({
        "client_id": "security-admin-console", "redirect_uri": console, "response_type": "code",
        "scope": "openid", "code_challenge": challenge, "code_challenge_method": "S256"})
    browser = t.NoProxyOpener()
    page = browser.request(start)
    form = page.form("kc-form-login")
    if not form:
        sys.exit("The sign-in page did not appear at %s (HTTP %s). The password has already changed: the new one is not saved anywhere; rerun the command." % (t.ADMIN_URL, page.status))
    form["fields"].update({"username": person.username, "password": person.password})
    page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
    form = page.form("kc-totp-settings-form")
    raw = form["fields"].get("totpSecret") if form else None
    if not raw:
        sys.exit("The authenticator enrolment page did not appear (page: %s). The password has already changed; rerun the command." % t.classify(page))
    person.secret = base64.b32encode(raw.encode()).decode().rstrip("=")
    form["fields"].update({"totp": person.next_code(), "userLabel": "break-glass"})
    page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
    if not (page.status == 200 and page.url.startswith(console)):
        sys.exit("The enrolment did not finish (page: %s). The password has already changed; rerun the command." % t.classify(page))
    ok("new authenticator enrolled")
    issuer = urllib.parse.quote("Hospital IAM break-glass")
    text = ("Break-glass administrator (Part 2, Phase 6; rotated %s). Sealed: use only when no named administrator can sign in.\n"
            "Every use appears in the master realm's events and in the exported audit log.\n\n"
            "username          %s\n"
            "password          %s\n"
            "authenticator     %s   (base32 secret; time-based, 6 digits, 30 seconds, SHA-1)\n"
            "otpauth URI       otpauth://totp/%s:%s?secret=%s&issuer=%s&digits=6&period=30\n"
            % (time.strftime("%Y-%m-%d"), BREAK_GLASS_USER, new_password, person.secret, issuer, BREAK_GLASS_USER, person.secret, issuer))
    secure_write(BREAK_GLASS_FILE, text)
    ok("new credentials written to %s (mode 600); the old ones no longer work" % BREAK_GLASS_FILE)
    user = find_user(api, BREAK_GLASS_USER)
    if user and user.get("requiredActions"):
        user["requiredActions"] = []
        api.call("PUT", "/admin/realms/master/users/%s" % uid, data=user)
    api.call("POST", "/admin/realms/master/users/%s/logout" % uid)
    ok("the rotation's own sessions were ended")
    # The enrolment used this 30-second step's code; Keycloak refuses a code twice, so wait for the next step.
    time.sleep(30 - time.time() % 30 + 1)
    cmd_drill()
    info("the rotation signed in as the break-glass account (enrolment) and the drill once more; all appear in the master realm's events")


# --------------------------------------------------------------------------------------
# retire-bootstrap
# --------------------------------------------------------------------------------------
def cmd_retire(base):
    bootstrap = os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME", "")
    if kc_auth.token_form("bootstrap") is None:
        sys.exit("retire-bootstrap needs the bootstrap administrator in .env (it signs in once more to delete itself).")
    # 1. the replacements must work before the old account goes
    auto = Api(base, force="automation") if os.environ.get("KC_AUTOMATION_CLIENT_SECRET") else None
    if auto is None:
        sys.exit("KC_AUTOMATION_CLIENT_SECRET is not in .env; the scripts would have no credential after the retirement.")
    auto._token()
    status, _ = auto.call("GET", "/admin/realms/hospital")
    if status != 200:
        sys.exit("The automation client cannot read the hospital realm (HTTP %s); not retiring the bootstrap administrator." % status)
    ok("the automation client can use the admin API")
    status, admins = auto.call("GET", "/admin/realms/master/roles/admin/users?max=200")
    if status != 200:
        sys.exit("The automation client cannot list the master realm's administrators (HTTP %s)." % status)
    ready = []
    for u in admins:
        n = u["username"]
        if n == bootstrap or n == BREAK_GLASS_USER or n.startswith("service-account-") or not u.get("enabled"):
            continue
        creds = credentials_of(auto, u["id"])
        if "otp" in creds and not u.get("requiredActions"):
            ready.append(n)
    if len(ready) < 2:
        sys.exit("Fewer than two named administrators have finished enrolment (%s). Not retiring the bootstrap administrator." % (", ".join(ready) or "none"))
    ok("named administrators with an authenticator: %s" % ", ".join(ready))
    if not any(u["username"] == BREAK_GLASS_USER for u in admins):
        sys.exit("The break-glass account does not exist. Not retiring the bootstrap administrator.")
    ok("the break-glass account exists")
    # 2. delete the bootstrap administrator (it signs in with its own password one last time)
    boot = Api(base, force="bootstrap")
    user = find_user(boot, bootstrap)
    if not user:
        ok("the bootstrap administrator %s does not exist (already retired)" % bootstrap)
        return
    status, body = boot.call("DELETE", "/admin/realms/master/users/%s" % user["id"])
    if status != 204:
        sys.exit("Could not delete %s (HTTP %s)." % (bootstrap, status))
    ok("the bootstrap administrator %s was deleted" % bootstrap)
    status, _ = boot.call("POST", "/realms/master/protocol/openid-connect/token", form=kc_auth.token_form("bootstrap"), auth=False)
    (ok if status in (400, 401) else bad)("the bootstrap credentials are now refused (HTTP %s)" % status)


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("create", "status", "drill-break-glass", "retire-bootstrap", "rotate-break-glass", "break-glass-code"):
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "break-glass-code":
        cmd_code()
    elif cmd == "drill-break-glass":
        if not os.path.exists(t.CA_FILE):
            sys.exit("%s not found. Run from the repository root." % t.CA_FILE)
        cmd_drill()
    else:
        forward = None
        base = os.environ.get("KEYCLOAK_ADMIN_URL")
        if not base:
            forward = t.PortForward()
            base = forward.url
        try:
            if cmd == "create":
                cmd_create(base, sys.argv[2:])
            elif cmd == "status":
                cmd_status(base)
            elif cmd == "rotate-break-glass":
                cmd_rotate(base)
            else:
                cmd_retire(base)
        finally:
            if forward:
                forward.close()
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
