#!/usr/bin/env python3
"""Part 2, Phase 4: end-to-end tests of single sign-on through the nginx proxy.

Everything runs like a browser would: HTTPS to https://apps.hospital.test and
https://iam.hospital.test (certificate verified against the local CA), the Keycloak login
pages submitted as forms, a TOTP code computed from the secret shown at enrollment. Test
users are created through Keycloak's admin API, named zz.<purpose>.<role>, and always removed
at the end. No real person is involved and nothing is written outside the Keycloak realm.

Subcommands:
    grid         one test user per role signs in; for every page of the three applications
                 the result is compared with docs/role-matrix.md; single sign-on (one
                 password and one authenticator code for all three applications) is checked;
                 the address Keycloak records for the sign-in is compared with the one nginx
                 logged.
    admin        the Keycloak administration console through the admin name: the master
                 realm's sign-in form posts to https://iam-admin.hospital.test, the admin REST
                 API answers through the proxy, and the same pages are refused on the public
                 name. (Before Phase 6 retired it, the bootstrap administrator also signed in.)
    revocation   measures how long a signed-in user keeps access after the account is
                 disabled and its Keycloak sessions are ended, and shows that restarting the
                 application removes access at once. Takes up to about six minutes.

Run from the repository root with the environment loaded (. scripts/k8s_env.sh):
    python3 scripts/test_sso.py grid
    python3 scripts/test_sso.py admin
    python3 scripts/test_sso.py revocation

Environment:
    KC_AUTOMATION_CLIENT_SECRET     the iam-automation client's secret (from .env); see scripts/kc_auth.py
                                    (before Phase 6 step 6: KC_BOOTSTRAP_ADMIN_USERNAME and _PASSWORD)
    CA_FILE            default cluster-ca.pem (the local CA, exported in Phase 2)
    APPS_URL           default https://apps.hospital.test
    KEYCLOAK_ADMIN_URL default: a temporary kubectl port-forward to the keycloak Deployment
    NGINX_LOGS_CMD     default: kubectl logs of the nginx Deployment
    RESTART_APP_CMD    default: kubectl rollout restart + status of the sample-app Deployment
Standard library only; works with the macOS system Python 3.9.
"""
import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import socket
import ssl
import string
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc_auth

APPS_URL = os.environ.get("APPS_URL", "https://apps.hospital.test").rstrip("/")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://iam.hospital.test").rstrip("/")
ADMIN_URL = os.environ.get("ADMIN_URL", "https://iam-admin.hospital.test").rstrip("/")
CA_FILE = os.environ.get("CA_FILE", "cluster-ca.pem")
REALM = os.environ.get("REALM", "hospital")
CONTEXT = "kind-" + os.environ.get("KIND_CLUSTER_NAME", "hospital-iam")
NAMESPACE = os.environ.get("NAMESPACE", "hospital-iam")

# From docs/role-matrix.md ("Enforcement in the sample applications"). Written out here
# independently of the application's code, so the test is a real second opinion.
ROLES = ["nurse", "physician", "scheduler", "report-analyst", "compliance-auditor", "it-admin"]
GROUP_FOR_ROLE = {"nurse": "/Nursing", "physician": "/Medicine", "scheduler": "/Front Desk",
                  "report-analyst": "/Analytics", "compliance-auditor": "/Compliance", "it-admin": "/IT"}
ALL = set(ROLES)
EXPECTED = {
    "ehr": {"demographics": {"nurse", "physician", "scheduler"},
            "chart": {"nurse", "physician"},
            "orders": {"physician"},
            "audit": {"compliance-auditor"},
            "admin": {"it-admin"}},
    "wiki": {"read": ALL,
             "edit-nursing": {"nurse"},
             "edit-clinical": {"physician"},
             "admin": {"it-admin"}},
    "dashboard": {"schedule": {"nurse", "physician", "scheduler", "it-admin"},
                  "schedule-edit": {"scheduler", "it-admin"},
                  "reports": {"physician", "report-analyst", "compliance-auditor", "it-admin"},
                  "admin": {"it-admin"}},
}

PASS = 0
FAILS = 0


def ok(msg):
    global PASS
    PASS += 1
    print("[ OK ] " + msg)


def bad(msg):
    global FAILS
    FAILS += 1
    print("[FAIL] " + msg)


def info(msg):
    print("[INFO] " + msg)


# ---------------------------------------------------------------------------------------
# A minimal browser: cookies, redirects, HTML forms
# ---------------------------------------------------------------------------------------
class FormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self._cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self._cur = {"id": a.get("id", ""), "action": html.unescape(a.get("action", "")),
                         "method": (a.get("method") or "get").lower(), "fields": {}}
            self.forms.append(self._cur)
        elif tag == "input" and self._cur is not None and a.get("name"):
            kind = (a.get("type") or "text").lower()
            if kind in ("checkbox", "radio") and "checked" not in a:
                return
            if kind in ("submit", "button", "image"):
                return
            self._cur["fields"][a["name"]] = html.unescape(a.get("value") or "")

    def handle_endtag(self, tag):
        if tag == "form":
            self._cur = None


class Page:
    def __init__(self, status, url, body):
        self.status, self.url, self.body = status, url, body

    def form(self, form_id):
        parser = FormParser()
        parser.feed(self.body)
        for f in parser.forms:
            if f["id"] == form_id:
                return f
        return None

    def has(self, text):
        return text in self.body


class NoProxyOpener:
    """urllib opener with its own cookie jar, no proxy and the local CA."""

    def __init__(self):
        ctx = ssl.create_default_context(cafile=CA_FILE) if os.path.exists(CA_FILE) else ssl.create_default_context()
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", "hospital-iam-sso-test/1.0")]

    def request(self, url, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        try:
            with self.opener.open(urllib.request.Request(url, data=body), timeout=30) as resp:
                return Page(resp.status, resp.geturl(), resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as err:
            return Page(err.code, err.geturl(), err.read().decode("utf-8", "replace"))


def classify(page):
    """What a page is, in the terms of this test."""
    if page.form("kc-form-login"):
        return "login"
    if page.form("kc-passwd-update-form"):
        return "update-password"
    if page.form("kc-totp-settings-form"):
        return "totp-setup"
    if page.form("kc-otp-login-form"):
        return "otp"
    if page.url.startswith(APPS_URL) and page.status == 200 and "Roles:" in page.body:
        return "app-home"
    if page.url.startswith(APPS_URL) and page.status == 200:
        return "app-page"
    if page.status >= 500:
        return "error"
    return "other"


def totp_code(secret_b32, counter):
    key = base64.b32decode(secret_b32.replace(" ", "").upper() + "=" * (-len(secret_b32.replace(" ", "")) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 15
    return "%06d" % ((struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % 1000000)


class Person:
    """A test user with a password and an authenticator secret."""

    def __init__(self, username):
        self.username = username
        self.temporary_password = self._random_password()
        self.password = self.temporary_password
        self.secret = None
        self.last_counter = 0

    @staticmethod
    def _random_password():
        return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20)) + "-Aa1"

    def next_code(self):
        """A code Keycloak has not seen: the next time step, waiting for it if needed."""
        while True:
            now = int(time.time() // 30)
            counter = max(now, self.last_counter + 1)
            if counter <= now + 1:
                self.last_counter = counter
                return totp_code(self.secret, counter)
            time.sleep(2)


def sign_in(browser, start_url, person, log):
    """Open start_url and complete whatever Keycloak asks until an application page is shown.
    Returns the final Page. log collects the pages Keycloak showed."""
    page = browser.request(start_url)
    for _ in range(10):
        kind = classify(page)
        log.append(kind)
        if kind in ("app-home", "app-page", "error", "other"):
            return page
        if kind == "login":
            f = page.form("kc-form-login")
            f["fields"].update({"username": person.username, "password": person.password})
        elif kind == "update-password":
            f = page.form("kc-passwd-update-form")
            # The temporary password cannot be reused (password history), so choose a new one.
            person.password = person._random_password()
            f["fields"].update({"password-new": person.password, "password-confirm": person.password})
        elif kind == "totp-setup":
            f = page.form("kc-totp-settings-form")
            # The page holds the raw secret in a hidden field; an authenticator app works with
            # its Base32 form (the "enter key manually" text).
            raw = f["fields"].get("totpSecret")
            if not raw:
                return page
            person.secret = base64.b32encode(raw.encode()).decode().rstrip("=")
            f["fields"].update({"totp": person.next_code(), "userLabel": "test"})
        elif kind == "otp":
            f = page.form("kc-otp-login-form")
            f["fields"]["otp"] = person.next_code()
        else:
            return page
        action = urllib.parse.urljoin(page.url, f["action"])
        page = browser.request(action, f["fields"])
    return page


# ---------------------------------------------------------------------------------------
# Keycloak admin API (through a port-forward, so these tests do not depend on the proxy)
# ---------------------------------------------------------------------------------------
class PortForward:
    def __init__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.proc = subprocess.Popen(
            ["kubectl", "--context", CONTEXT, "-n", NAMESPACE, "port-forward", "deploy/keycloak",
             "%d:8080" % self.port], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.url = "http://127.0.0.1:%d" % self.port
        for _ in range(40):
            time.sleep(0.5)
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                return
            except OSError:
                continue
        self.close()
        sys.exit("Could not open a port-forward to the keycloak Deployment.")

    def close(self):
        self.proc.terminate()


class Admin:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if kc_auth.token_form() is None:
            sys.exit(kc_auth.MISSING)
        self.token = None
        self.token_time = 0

    def _token(self):
        if self.token and time.time() - self.token_time < 40:
            return self.token
        status, body = self.call("POST", "/realms/master/protocol/openid-connect/token",
                                 form=kc_auth.token_form(), auth=False)
        if status != 200:
            sys.exit("The admin sign-in of %s was refused (HTTP %s)." % (kc_auth.describe(), status))
        self.token, self.token_time = body["access_token"], time.time()
        return self.token

    def _raw(self, method, path, data=None, form=None, auth=True):
        headers = {}
        body = None
        if auth:
            headers["Authorization"] = "Bearer " + self._token()
        if data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        if form is not None:
            body = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else None), resp.headers
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", "replace")
            return err.code, raw

    def call(self, method, path, **kw):
        result = self._raw(method, path, **kw)
        return result[0], result[1]

    def create_user(self, person, role):
        status, body, headers = self._raw("POST", "/admin/realms/%s/users" % REALM, data={
            "username": person.username, "firstName": "Test", "lastName": role,
            "email": person.username + "@example.org", "enabled": True, "emailVerified": True,
            "groups": [GROUP_FOR_ROLE[role]],
            "credentials": [{"type": "password", "value": person.temporary_password, "temporary": True}]})
        if status != 201:
            raise RuntimeError("could not create %s (HTTP %s)" % (person.username, status))
        return headers["Location"].rsplit("/", 1)[1]

    def delete_user(self, user_id):
        self.call("DELETE", "/admin/realms/%s/users/%s" % (REALM, user_id))

    def find_user(self, username):
        status, body = self.call("GET", "/admin/realms/%s/users?%s" % (
            REALM, urllib.parse.urlencode({"username": username, "exact": "true"})))
        return body[0]["id"] if status == 200 and body else None

    def realm(self):
        return self.call("GET", "/admin/realms/%s" % REALM)[1]


def remove_leftovers(admin, prefix):
    status, body = admin.call("GET", "/admin/realms/%s/users?%s" % (
        REALM, urllib.parse.urlencode({"search": prefix, "max": 50})))
    if status == 200:
        for u in body:
            if u["username"].startswith(prefix):
                admin.delete_user(u["id"])


def apps_home(browser, app):
    return browser.request("%s/%s/" % (APPS_URL, app))


def allowed_slugs(home_page, app):
    """The page links the application shows as allowed on its home page."""
    prefix = "/%s/p/" % app
    out = set()
    for part in home_page.body.split('href="')[1:]:
        link = part.split('"', 1)[0]
        if link.startswith(prefix):
            out.add(link[len(prefix):])
    return out


# ---------------------------------------------------------------------------------------
# grid
# ---------------------------------------------------------------------------------------
def run_command(cmd):
    try:
        out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60)
        return out.returncode, out.stdout
    except subprocess.TimeoutExpired:
        return 1, ""


def nginx_logs():
    cmd = os.environ.get("NGINX_LOGS_CMD") or (
        "kubectl --context %s -n %s logs deploy/nginx --since=15m" % (CONTEXT, NAMESPACE))
    return run_command(cmd)


def grid(admin):
    remove_leftovers(admin, "zz.grid.")
    created = []
    try:
        for role in ROLES:
            person = Person("zz.grid." + role)
            uid = admin.create_user(person, role)
            created.append(uid)
            browser = NoProxyOpener()
            log = []
            page = sign_in(browser, APPS_URL + "/ehr/", person, log)
            expected_log = ["login", "totp-setup", "update-password", "app-home"]
            if classify(page) != "app-home":
                bad("%s: sign-in did not reach the EHR home page (saw %s, final page %s HTTP %s)"
                    % (role, ",".join(log), page.url, page.status))
                continue
            if log == expected_log:
                ok("%s: first sign-in over HTTPS (password, authenticator enrollment, forced password change)" % role)
            else:
                bad("%s: unexpected sign-in steps: %s" % (role, ",".join(log)))

            # Single sign-on: the other two applications must not ask again.
            sso = True
            for app in ("wiki", "dashboard"):
                p = apps_home(browser, app)
                if classify(p) != "app-home":
                    sso = False
                    bad("%s: opening %s asked for a sign-in again (saw %s)" % (role, app, classify(p)))
            if sso:
                ok("%s: the wiki and the dashboard opened without a second sign-in" % role)

            # Every page of every application, compared with the role matrix.
            wrong = []
            checked = 0
            for app, pages in EXPECTED.items():
                home = apps_home(browser, app)
                shown = allowed_slugs(home, app)
                for slug, roles_allowed in pages.items():
                    want = role in roles_allowed
                    resp = browser.request("%s/%s/p/%s" % (APPS_URL, app, slug))
                    checked += 1
                    if want != (resp.status == 200) or resp.status not in (200, 403):
                        wrong.append("%s/%s: expected %s, got HTTP %s" % (app, slug, "200" if want else "403", resp.status))
                    if want != (slug in shown):
                        wrong.append("%s/%s: home page lists it as %s" % (app, slug, "allowed" if slug in shown else "denied"))
            if wrong:
                for w in wrong:
                    bad("%s: %s" % (role, w))
            else:
                ok("%s: all %d pages match the role matrix (allowed pages open, others return 403)" % (role, checked))

            if role == "nurse":
                # Sign out of the EHR: Keycloak ends its session and sends the browser back to
                # the applications' landing page; the EHR then asks for a sign-in again.
                out = browser.request(APPS_URL + "/ehr/logout")
                again = apps_home(browser, "ehr")
                if out.url.rstrip("/") == APPS_URL and classify(again) == "login":
                    ok("nurse: signing out of the EHR ends the Keycloak session (returned to the landing page; the EHR asks for a sign-in again)")
                else:
                    bad("nurse: sign-out did not end the session (landed on %s, then saw %s)" % (out.url, classify(again)))
                wiki = apps_home(browser, "wiki")
                if classify(wiki) == "app-home":
                    info("the wiki session is still open after signing out of the EHR: each application "
                         "keeps its own session until its token expires (there is no back-channel logout)")
                else:
                    info("signing out of the EHR also ended the wiki session")

        # Audit: the address Keycloak records for a sign-in against the address nginx logged.
        status, events = admin.call("GET", "/admin/realms/%s/events?%s" % (
            REALM, urllib.parse.urlencode({"type": "LOGIN", "max": 50})))
        mine = [e for e in events if e.get("userId") in created] if status == 200 else []
        if not mine:
            bad("Keycloak recorded no LOGIN events for the test users")
        else:
            addresses = sorted(set(e.get("ipAddress") for e in mine))
            code, logs = nginx_logs()
            nginx_addresses = set()
            for line in logs.splitlines():
                parts = line.split()
                if len(parts) > 3 and '"apps.hospital.test"' == parts[2] and "/callback" in line:
                    nginx_addresses.add(parts[1])
            if code != 0 or not nginx_addresses:
                info("Keycloak recorded the client address %s for the test sign-ins; "
                     "the nginx log could not be read to compare" % ", ".join(addresses))
            elif set(addresses) <= nginx_addresses:
                ok("Keycloak's audit events carry the address nginx logged (%s)" % ", ".join(addresses))
            else:
                bad("Keycloak recorded %s but nginx logged %s" % (", ".join(addresses), ", ".join(sorted(nginx_addresses))))
    finally:
        for uid in created:
            admin.delete_user(uid)
        info("test users removed")


# ---------------------------------------------------------------------------------------
# revocation
# ---------------------------------------------------------------------------------------
def restart_app():
    cmd = os.environ.get("RESTART_APP_CMD") or (
        "kubectl --context %s -n %s rollout restart deployment/sample-app && "
        "kubectl --context %s -n %s rollout status deployment/sample-app --timeout=120s" % (
            CONTEXT, NAMESPACE, CONTEXT, NAMESPACE))
    return run_command(cmd)[0] == 0


def poll_until_denied(browser, started, max_wait, interval=5):
    """Request the EHR home page until it shows the Keycloak login form (access is gone).
    Returns (seconds until refused or None, seconds of the last request that was still served
    or None)."""
    last_served = None
    while time.time() - started < max_wait:
        page = apps_home(browser, "ehr")
        kind = classify(page)
        if kind == "login":
            return time.time() - started, last_served
        if kind == "app-home":
            last_served = time.time() - started
        time.sleep(interval)
    return None, last_served


def revocation(admin, max_wait):
    realm = admin.realm()
    lifespan = realm.get("accessTokenLifespan")
    info("realm access token lifespan: %s seconds (the application keeps a session until its ID token expires)" % lifespan)
    remove_leftovers(admin, "zz.revoke.")
    created = []
    try:
        # --- A: disable the account and end its Keycloak sessions; leave the application alone.
        person = Person("zz.revoke.a")
        uid = admin.create_user(person, "nurse")
        created.append(uid)
        browser = NoProxyOpener()
        log = []
        page = sign_in(browser, APPS_URL + "/ehr/", person, log)
        if classify(page) != "app-home":
            bad("A: the test user could not sign in (saw %s)" % ",".join(log))
            return
        for app in ("wiki", "dashboard"):
            apps_home(browser, app)
        ok("A: signed in to the three applications")
        t0 = time.time()
        admin.call("PUT", "/admin/realms/%s/users/%s" % (REALM, uid), data={"enabled": False})
        admin.call("POST", "/admin/realms/%s/users/%s/logout" % (REALM, uid))
        info("A: account disabled and Keycloak sessions ended; waiting for the application to refuse access")
        waited, served = poll_until_denied(browser, t0, max_wait)
        if served is not None:
            info("A: the EHR was still serving the user %d seconds after the account was disabled" % served)
        else:
            info("A: the EHR refused the user at the first request")
        if waited is None:
            bad("A: the EHR still granted access %d seconds after the account was disabled" % max_wait)
        else:
            bound = lifespan if lifespan else "the token lifespan"
            if lifespan and waited <= lifespan + 15:
                ok("A: access ended %d seconds after the account was disabled (limit: token lifespan %s s)" % (waited, lifespan))
            else:
                bad("A: access ended after %d seconds, longer than the token lifespan (%s)" % (waited, bound))

        # --- B: the same, then restart the application, which discards its in-memory sessions.
        person_b = Person("zz.revoke.b")
        uid_b = admin.create_user(person_b, "nurse")
        created.append(uid_b)
        browser_b = NoProxyOpener()
        log = []
        page = sign_in(browser_b, APPS_URL + "/ehr/", person_b, log)
        if classify(page) != "app-home":
            bad("B: the test user could not sign in (saw %s)" % ",".join(log))
            return
        ok("B: signed in to the EHR")
        t1 = time.time()
        admin.call("PUT", "/admin/realms/%s/users/%s" % (REALM, uid_b), data={"enabled": False})
        admin.call("POST", "/admin/realms/%s/users/%s/logout" % (REALM, uid_b))
        if not restart_app():
            bad("B: the application restart did not complete")
            return
        waited_b, _ = poll_until_denied(browser_b, t1, 120, interval=2)
        if waited_b is None:
            bad("B: the EHR still granted access after disabling the account and restarting the application")
        else:
            ok("B: access ended %d seconds after the account was disabled, with the application restart" % waited_b)
    finally:
        for uid in created:
            admin.delete_user(uid)
        info("test users removed")



# ---------------------------------------------------------------------------------------
# admin
# ---------------------------------------------------------------------------------------
def admin_console():
    verifier = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    console = ADMIN_URL + "/admin/master/console/"

    def auth_url(base):
        return base + "/realms/master/protocol/openid-connect/auth?" + urllib.parse.urlencode({
            "client_id": "security-admin-console", "redirect_uri": console, "response_type": "code",
            "scope": "openid", "code_challenge": challenge, "code_challenge_method": "S256"})

    browser = NoProxyOpener()
    page = browser.request(auth_url(ADMIN_URL))
    form = page.form("kc-form-login")
    if not form:
        bad("the admin sign-in page did not appear at %s (HTTP %s)" % (ADMIN_URL, page.status))
        return
    if urllib.parse.urlparse(form["action"]).netloc == urllib.parse.urlparse(ADMIN_URL).netloc:
        ok("the master realm's sign-in form posts to the admin name")
    else:
        bad("the master realm's sign-in form posts to %s: run scripts/set_admin_frontend_url.py" % form["action"].split("?")[0])
        return
    # Until Phase 6 retires it, the bootstrap administrator can also be taken through the console
    # sign-in. Afterwards the console sign-in needs a named administrator's authenticator, which
    # a script cannot (and should not) hold: scripts/admin_setup.py status checks those accounts.
    if kc_auth.mode() == "bootstrap":
        user = os.environ["KC_BOOTSTRAP_ADMIN_USERNAME"]
        password = os.environ["KC_BOOTSTRAP_ADMIN_PASSWORD"]
        form["fields"].update({"username": user, "password": password})
        done = browser.request(form["action"], form["fields"])
        if done.status == 200 and done.url.startswith(console):
            ok("the bootstrap administrator signed in and reached the administration console")
        else:
            bad("the administrator's sign-in ended at %s (HTTP %s)" % (done.url.split("?")[0], done.status))
            return
    token_form = kc_auth.token_form()
    if token_form is None:
        bad(kc_auth.MISSING.splitlines()[0])
        return
    tok = browser.request(ADMIN_URL + "/realms/master/protocol/openid-connect/token", token_form)
    try:
        token = json.loads(tok.body)["access_token"]
    except (ValueError, KeyError):
        bad("no admin token was issued through the admin name (HTTP %s)" % tok.status)
        return
    ok("%s received a token through the admin name" % kc_auth.describe())
    req = urllib.request.Request(ADMIN_URL + "/admin/realms/%s" % REALM, headers={"Authorization": "Bearer " + token})
    try:
        status = browser.opener.open(req, timeout=30).status
    except urllib.error.HTTPError as err:
        status = err.code
    if status == 200:
        ok("the admin REST API answers through the proxy on the admin name")
    else:
        bad("the admin REST API answered HTTP %s through the admin name" % status)
    for path in ("/admin/master/console/", "/admin/realms/%s" % REALM, "/realms/master/protocol/openid-connect/auth"):
        p = NoProxyOpener().request(PUBLIC_URL + path)
        if p.status == 404:
            ok("the public name answers %s with 404" % path)
        else:
            bad("the public name answered %s with HTTP %s (expected 404)" % (path, p.status))


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("grid", "revocation", "admin"):
        sys.exit(__doc__)
    if not os.path.exists(CA_FILE):
        sys.exit("%s not found. Run from the repository root; the file is the local CA exported in Phase 2." % CA_FILE)
    if sys.argv[1] == "admin":
        admin_console()
        print("\n%d passed, %d failed." % (PASS, FAILS))
        sys.exit(1 if FAILS else 0)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = PortForward()
        base = forward.url
    try:
        admin = Admin(base)
        admin._token()
        if sys.argv[1] == "grid":
            grid(admin)
        else:
            max_wait = int(os.environ.get("REVOCATION_MAX_WAIT", "420"))
            revocation(admin, max_wait)
    finally:
        if forward:
            forward.close()
    print("\n%d passed, %d failed." % (PASS, FAILS))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
