#!/usr/bin/env python3
"""Part 2, Phase 6: bring the live hospital realm to the audit and hardening settings.

The realm file (keycloak/realm/hospital-realm.json) is imported only into an empty database, so a
setting changed there reaches an existing installation through this script. It states the values
once, applies the ones that differ, and reads everything back.

    event retention        sign-in events 90 days, administrator events 365 days
    audit detail           events and administrator events on, with the representation of the
                           changed object, sent to the log (jboss-logging) as well as the database
    password blocklist     passwordBlacklist(hospital-blocklist.txt) added to the password policy
    offline_access         removed from the three applications' optional scopes and from the realm's
                           default optional scopes, so no client can ask for a token that outlives
                           the session limits; no offline session may exist
    unchanged, checked     sslRequired external, registration off, brute-force protection on, SCIM off

Usage (from the repository root, environment loaded with  . scripts/k8s_env.sh):
    python3 scripts/apply_realm_settings.py             apply what differs, then verify
    python3 scripts/apply_realm_settings.py --check     change nothing; exit 1 if anything differs
    python3 scripts/apply_realm_settings.py --file keycloak/realm/hospital-realm.json
                                                        check that the realm FILE holds the same values
Environment: KEYCLOAK_ADMIN_URL (default: a temporary port-forward) and the admin credential of
scripts/kc_auth.py. Standard library only.
"""
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sso as t

REALM = t.REALM
USER_EVENTS_SECONDS = 90 * 86400
ADMIN_EVENTS_SECONDS = 365 * 86400
BLOCKLIST_POLICY = "passwordBlacklist(hospital-blocklist.txt)"
APP_CLIENTS = ["ehr-demo", "wiki-demo", "dashboard-demo"]
FAILS = 0


def ok(msg):
    print("[ OK ] " + msg)


def bad(msg):
    global FAILS
    FAILS += 1
    print("[FAIL] " + msg)


def info(msg):
    print("[info] " + msg)


# What the realm must hold: (description, getter on the realm representation, wanted value)
def wanted(realm):
    attrs = realm.get("attributes") or {}
    return [
        ("eventsEnabled", realm.get("eventsEnabled"), True),
        ("eventsExpiration (seconds)", realm.get("eventsExpiration"), USER_EVENTS_SECONDS),
        ("adminEventsEnabled", realm.get("adminEventsEnabled"), True),
        ("adminEventsDetailsEnabled (representation)", realm.get("adminEventsDetailsEnabled"), True),
        ("adminEventsExpiration (seconds)", str(attrs.get("adminEventsExpiration")), str(ADMIN_EVENTS_SECONDS)),
        ("event listener jboss-logging", "jboss-logging" in (realm.get("eventsListeners") or []), True),
        ("password policy contains the blocklist", BLOCKLIST_POLICY in (realm.get("passwordPolicy") or ""), True),
        ("sslRequired", realm.get("sslRequired"), "external"),
        ("registrationAllowed", realm.get("registrationAllowed"), False),
        ("bruteForceProtected", realm.get("bruteForceProtected"), True),
        ("permanentLockout", realm.get("permanentLockout"), False),
        ("scimApiEnabled", str(attrs.get("scimApiEnabled", "false")).lower(), "false"),
    ]


def report(realm, extra=()):
    extra = list(extra)
    good = True
    for what, have, want in wanted(realm) + extra:
        if have == want:
            ok("%s: %s" % (what, have))
        else:
            good = False
            bad("%s: %r (expected %r)" % (what, have, want))
    return good


def check_file(path):
    with open(path, encoding="utf-8") as f:
        realm = json.load(f)
    print("Realm file %s:" % path)
    report(realm)
    for c in realm.get("clients", []):
        if c["clientId"] in APP_CLIENTS:
            scopes = set(c.get("defaultClientScopes") or []) | set(c.get("optionalClientScopes") or [])
            (bad if "offline_access" in scopes else ok)("client %s %s offline_access" % (
                c["clientId"], "still lists" if "offline_access" in scopes else "does not list"))


def apply(admin, check_only):
    status, realm = admin.call("GET", "/admin/realms/%s" % REALM)
    if status != 200:
        sys.exit("Could not read the %s realm (HTTP %s)." % (REALM, status))
    changed = []
    if not check_only:
        realm["eventsEnabled"] = True
        realm["eventsExpiration"] = USER_EVENTS_SECONDS
        realm["adminEventsEnabled"] = True
        realm["adminEventsDetailsEnabled"] = True
        listeners = realm.get("eventsListeners") or []
        if "jboss-logging" not in listeners:
            realm["eventsListeners"] = listeners + ["jboss-logging"]
        realm.setdefault("attributes", {})["adminEventsExpiration"] = str(ADMIN_EVENTS_SECONDS)
        if BLOCKLIST_POLICY not in (realm.get("passwordPolicy") or ""):
            realm["passwordPolicy"] = ((realm.get("passwordPolicy") or "") + " and " + BLOCKLIST_POLICY).strip()
        status, body = admin.call("PUT", "/admin/realms/%s" % REALM, data=realm)
        if status != 204:
            sys.exit("Could not update the realm (HTTP %s): %s" % (status, body))
        changed.append("realm settings written")
    # offline_access
    status, scopes = admin.call("GET", "/admin/realms/%s/client-scopes" % REALM)
    scope_id = next((s["id"] for s in scopes if s["name"] == "offline_access"), None) if status == 200 else None
    def realm_default_optional():
        st, cur = admin.call("GET", "/admin/realms/%s/default-optional-client-scopes" % REALM)
        return {x["name"] for x in cur} if st == 200 else set()
    if scope_id and "offline_access" in realm_default_optional() and not check_only:
        status, _ = admin.call("DELETE", "/admin/realms/%s/default-optional-client-scopes/%s" % (REALM, scope_id))
        if status == 204:
            changed.append("offline_access removed from the realm's default optional scopes")
    for name in APP_CLIENTS:
        status, found = admin.call("GET", "/admin/realms/%s/clients?%s" % (REALM, urllib.parse.urlencode({"clientId": name})))
        if status != 200 or not found:
            bad("client %s not found" % name)
            continue
        cid = found[0]["id"]
        for kind in ("default", "optional"):
            status, current = admin.call("GET", "/admin/realms/%s/clients/%s/%s-client-scopes" % (REALM, cid, kind))
            names = {s["name"] for s in current} if status == 200 else set()
            if "offline_access" in names and not check_only and scope_id:
                status, _ = admin.call("DELETE", "/admin/realms/%s/clients/%s/%s-client-scopes/%s" % (REALM, cid, kind, scope_id))
                if status == 204:
                    changed.append("offline_access removed from %s (%s scopes)" % (name, kind))
    for line in changed:
        info(line)
    # read everything back
    status, realm = admin.call("GET", "/admin/realms/%s" % REALM)
    print("Live realm %s:" % REALM)
    report(realm, [("offline_access not in the realm's default optional scopes",
                    "offline_access" not in realm_default_optional(), True)])
    for name in APP_CLIENTS:
        status, found = admin.call("GET", "/admin/realms/%s/clients?%s" % (REALM, urllib.parse.urlencode({"clientId": name})))
        cid = found[0]["id"]
        names = set()
        for kind in ("default", "optional"):
            status, current = admin.call("GET", "/admin/realms/%s/clients/%s/%s-client-scopes" % (REALM, cid, kind))
            names |= {s["name"] for s in current}
        if "offline_access" in names:
            bad("client %s can still request offline_access" % name)
        else:
            ok("client %s cannot request offline_access" % name)
        status, count = admin.call("GET", "/admin/realms/%s/clients/%s/offline-session-count" % (REALM, cid))
        n = count.get("count") if status == 200 and isinstance(count, dict) else None
        if n == 0:
            ok("client %s has no offline sessions" % name)
        else:
            bad("client %s: offline session count is %r" % (name, n))


def main():
    args = sys.argv[1:]
    if args[:1] == ["--file"] and len(args) == 2:
        check_file(args[1])
        sys.exit(1 if FAILS else 0)
    if args not in ([], ["--check"]):
        sys.exit(__doc__)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = t.PortForward()
        base = forward.url
    try:
        admin = t.Admin(base)
        apply(admin, args == ["--check"])
    finally:
        if forward:
            forward.close()
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
