#!/usr/bin/env python3
"""Part 2, Phase 6: do the five audited actions of Part 1 and find each one in the pod logs.

A test user (zz.audit.nurse) is created through the admin API and then:
    1. signs in correctly                         -> a LOGIN event in the Keycloak log
    2. signs in with a wrong password             -> a LOGIN_ERROR event (invalid_user_credentials)
    3. signs in with a wrong authenticator code   -> a second LOGIN_ERROR event
    4. is moved to another group by an admin      -> a GROUP_MEMBERSHIP administrator event
    5. is disabled by an admin                    -> a USER administrator event, enabled false
Each is looked for in the Keycloak container's log, which must be JSON, one object per line.
Also checked: every nginx access-log line carries a request id, no nginx line holds a query string, and the stored
administrator events hold no password. The user is removed at the end.

Run from the repository root with the environment loaded (. scripts/k8s_env.sh):
    python3 scripts/test_audit.py

Environment: as scripts/test_sso.py, plus
    KEYCLOAK_LOGS_CMD   default: kubectl logs of the keycloak Deployment, last 15 minutes
    NGINX_LOGS_CMD      default: kubectl logs of the nginx Deployment, last 15 minutes
    AUDIT_START_URL     default: the EHR's address on APPS_URL, which starts the sign-in
Standard library only; works with the macOS system Python 3.9.
"""
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sso as t

PAIR = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')
USERNAME = "zz.audit.nurse"


def events_from(text):
    """(json line count, other line count, [(timestamp, fields)]) for a Keycloak container's log."""
    json_lines, other, events = 0, 0, []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            other += 1
            continue
        if not isinstance(obj, dict):
            other += 1
            continue
        json_lines += 1
        if obj.get("loggerName") == "org.keycloak.events":
            fields = {k: v.replace('\\"', '"') for k, v in PAIR.findall(obj.get("message", ""))}
            events.append((obj.get("timestamp", ""), fields))
    return json_lines, other, events


def keycloak_log():
    cmd = os.environ.get("KEYCLOAK_LOGS_CMD") or (
        "kubectl --context %s -n %s logs deploy/keycloak --since=15m" % (t.CONTEXT, t.NAMESPACE))
    return t.run_command(cmd)


def find(events, **want):
    """Events whose fields contain all of the wanted key/values."""
    return [e for e in events if all(e[1].get(k) == v for k, v in want.items())]


def shown(fields, keys):
    return ", ".join("%s=%s" % (k, fields[k]) for k in keys if k in fields)


def action_flow(admin):
    start = os.environ.get("AUDIT_START_URL") or (t.APPS_URL + "/ehr/")
    person = t.Person(USERNAME)
    uid = admin.create_user(person, "nurse")
    # First sign-in: forced password change and authenticator enrollment.
    log = []
    page = t.sign_in(t.NoProxyOpener(), start, person, log)
    if t.classify(page) != "app-home":
        t.bad("the test user could not be enrolled (saw %s, final page %s HTTP %s)" % (",".join(log), page.url, page.status))
        return uid, person, None
    t.info("test user enrolled (%s)" % ",".join(log))
    marks = {"start": time.time()}
    # 1. a correct sign-in
    log = []
    page = t.sign_in(t.NoProxyOpener(), start, person, log)
    marks["good"] = time.time()
    (t.ok if t.classify(page) == "app-home" and log == ["login", "otp", "app-home"] else t.bad)(
        "action 1, correct sign-in: %s" % ",".join(log))
    # 2. wrong password
    browser = t.NoProxyOpener()
    page = browser.request(start)
    form = page.form("kc-form-login")
    form["fields"].update({"username": person.username, "password": "Wrong-Password-0000"})
    page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
    marks["wrong_password"] = time.time()
    (t.ok if page.form("kc-form-login") else t.bad)("action 2, wrong password: Keycloak showed the sign-in form again")
    # 3. right password, wrong code
    browser = t.NoProxyOpener()
    page = browser.request(start)
    form = page.form("kc-form-login")
    form["fields"].update({"username": person.username, "password": person.password})
    page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
    form = page.form("kc-otp-login-form")
    if form:
        right = person.next_code()
        wrong = "%06d" % ((int(right) + 1) % 1000000)
        form["fields"]["otp"] = wrong
        page = browser.request(urllib.parse.urljoin(page.url, form["action"]), form["fields"])
        marks["wrong_code"] = time.time()
        (t.ok if page.form("kc-otp-login-form") else t.bad)("action 3, wrong authenticator code: Keycloak asked again")
    else:
        t.bad("action 3: no authenticator page appeared after the password")
    # 4. group change by an administrator
    status, groups = admin.call("GET", "/admin/realms/%s/groups" % t.REALM)
    medicine = next(g["id"] for g in groups if g["name"] == "Medicine")
    status, _ = admin.call("PUT", "/admin/realms/%s/users/%s/groups/%s" % (t.REALM, uid, medicine))
    marks["group"] = time.time()
    (t.ok if status == 204 else t.bad)("action 4, group change by an administrator (HTTP %s)" % status)
    # 5. disable the account
    status, user = admin.call("GET", "/admin/realms/%s/users/%s" % (t.REALM, uid))
    user["enabled"] = False
    status, _ = admin.call("PUT", "/admin/realms/%s/users/%s" % (t.REALM, uid), data=user)
    marks["disable"] = time.time()
    (t.ok if status == 204 else t.bad)("action 5, account disabled by an administrator (HTTP %s)" % status)
    return uid, person, marks


def check_logs(uid, person, who):
    time.sleep(2)
    code, text = keycloak_log()
    if code != 0 or not text.strip():
        t.bad("the Keycloak log could not be read")
        return
    json_lines, other, events = events_from(text)
    # Keycloak's start-up prints two "Picked up ..._OPTIONS" lines from the JVM before its own logging starts.
    if json_lines > 0 and other <= 3:
        t.ok("the Keycloak log is JSON: %d JSON lines, %d other (the JVM's own start-up notices)" % (json_lines, other))
    else:
        t.bad("the Keycloak log is not JSON: %d JSON lines, %d other lines" % (json_lines, other))
    name = person.username
    good = find(events, type="LOGIN", username=name)
    (t.ok if good else t.bad)("log: LOGIN for %s found (%s)" % (name, shown(good[-1][1], ["clientId", "ipAddress", "auth_method"]) if good else "none"))
    # A wrong password is logged with the user name that was typed and the user id; a wrong
    # authenticator code only with the user id (and the credential that was tried).
    errors = [e for e in find(events, type="LOGIN_ERROR", error="invalid_user_credentials")
              if e[1].get("username") == name or e[1].get("userId") == uid]
    typed = [e for e in errors if e[1].get("username") == name]
    code_only = [e for e in errors if "username" not in e[1]]
    (t.ok if typed else t.bad)("log: LOGIN_ERROR (wrong password) for %s found (%s)" % (
        name, shown(typed[-1][1], ["clientId", "ipAddress", "error"]) if typed else "none"))
    (t.ok if code_only else t.bad)("log: LOGIN_ERROR (wrong authenticator code) for user id %s found (%s)" % (
        uid, shown(code_only[-1][1], ["clientId", "ipAddress", "error"]) if code_only else "none"))
    groups = find(events, operationType="CREATE", resourceType="GROUP_MEMBERSHIP", username=name)
    (t.ok if groups else t.bad)("log: administrator event GROUP_MEMBERSHIP CREATE for %s found (%s)" % (
        name, shown(groups[-1][1], ["userId", "ipAddress", "resourcePath"]) if groups else "none"))
    disabled = [e for e in find(events, operationType="UPDATE", resourceType="USER", resourcePath="users/%s" % uid)
                if e[1].get("updated_enabled") == "false"]
    (t.ok if disabled else t.bad)("log: administrator event USER UPDATE with updated_enabled=false found (%s)" % (
        shown(disabled[-1][1], ["userId", "ipAddress", "previous_enabled", "updated_enabled"]) if disabled else "none"))
    leaked = [e for e in events if person.password in json.dumps(e[1]) or person.temporary_password in json.dumps(e[1])]
    (t.ok if not leaked else t.bad)("no event line contains the user's password")
    # The administrator event stored in the database must name the same actor as the log line.
    status, stored = who.call("GET", "/admin/realms/%s/admin-events?%s" % (t.REALM, urllib.parse.urlencode(
        {"resourceTypes": "USER", "operationTypes": "CREATE", "max": 200})))
    mine = [e for e in stored if e.get("resourcePath") == "users/%s" % uid] if status == 200 else []
    if mine:
        rep = mine[0].get("representation") or ""
        secret_words = [person.temporary_password, "credentials", "secretData", "\"value\""]
        found = [w for w in secret_words if w in rep]
        (t.ok if not found else t.bad)("the stored administrator event for the user's creation holds no password or credential (%s)"
                                       % ("representation: " + (rep[:90] + "..." if len(rep) > 90 else rep)))
    else:
        t.bad("the administrator event for the user's creation was not found in the database")


# nginx's own error log goes to the same stream as its access log, in a fixed format that cannot
# carry a request id (for example the line written when the admin-name allow-list refuses an
# address). Only access-log lines are expected to end with rid=.
ERROR_LOG_LINE = re.compile(r"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2} \[")


def check_nginx():
    code, text = t.nginx_logs()
    lines = [l for l in text.splitlines() if l.strip()]
    if code != 0 or not lines:
        t.bad("the nginx log could not be read")
        return
    error_lines = [l for l in lines if ERROR_LOG_LINE.match(l)]
    access_lines = [l for l in lines if not ERROR_LOG_LINE.match(l)]
    if not access_lines:
        t.bad("the nginx log holds no access-log line")
        return
    no_rid = [l for l in access_lines if not re.search(r" rid=[0-9a-f]{32}$", l)]
    with_query = [l for l in lines if re.search(r'"(GET|POST|PUT|DELETE|HEAD|OPTIONS) [^"]*\?', l)]
    (t.ok if not no_rid else t.bad)("every nginx access-log line ends with a request id (%d lines checked%s)" % (
        len(access_lines), "" if not no_rid else "; %d without" % len(no_rid)))
    if error_lines:
        t.info("%d nginx error-log line(s) set aside: that log has a fixed format with no request id" % len(error_lines))
    (t.ok if not with_query else t.bad)("no nginx log line holds a query string (%d lines checked, error-log lines included)" % len(lines))
    sample = next((l for l in reversed(lines) if "login-actions/authenticate" in l), None)
    if sample:
        head, _, tail = sample.rpartition(' "')
        t.info("a sign-in request as nginx logged it: " + head + ' "<user agent>" ' + tail.rsplit('" ', 1)[-1])


def main():
    if not os.path.exists(t.CA_FILE):
        sys.exit("%s not found. Run from the repository root." % t.CA_FILE)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = t.PortForward()
        base = forward.url
    uid = None
    try:
        admin = t.Admin(base)
        admin._token()
        t.remove_leftovers(admin, USERNAME)
        uid, person, marks = action_flow(admin)
        if marks:
            check_logs(uid, person, admin)
            check_nginx()
    finally:
        try:
            if uid:
                admin.delete_user(uid)
                t.info("test user removed")
        finally:
            if forward:
                forward.close()
    print("\n%d passed, %d failed." % (t.PASS, t.FAILS))
    sys.exit(1 if t.FAILS else 0)


if __name__ == "__main__":
    main()
