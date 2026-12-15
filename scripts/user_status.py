#!/usr/bin/env python3
"""Part 2, Phase 7: show, read-only, what the identity system holds about one hospital user.

Used by the runbooks to confirm each step (onboarding, role change, offboarding, MFA reset)
without reading several console pages:

    python3 scripts/user_status.py taylor.quinn
    python3 scripts/user_status.py taylor.quinn --expect enabled,group=Nursing,role=nurse,otp
    python3 scripts/user_status.py taylor.quinn --expect disabled,no-groups,no-sessions,no-offline-sessions

It prints the account state, the department group(s), the roles the user holds (and where each
comes from), the authenticator, the required actions, the active sessions, the offline sessions
and the last events. With --expect it also checks each named condition and exits 1 if any fails.

Conditions for --expect (comma-separated):
    enabled | disabled           the account's Enabled switch
    group=NAME                   member of the group NAME (Nursing, Medicine, Front Desk, ...)
    no-groups                    member of no group
    one-group                    member of exactly one group
    role=NAME | no-role          holds the hospital role NAME (nurse, physician, scheduler,
                                 report-analyst, compliance-auditor, it-admin) / holds none of them
    no-direct-roles              no role is assigned to the user directly (only through a group)
    otp | no-otp                 an authenticator is enrolled / none is
    action=NAME | no-actions     the required action NAME is pending (UPDATE_PASSWORD, CONFIGURE_TOTP)
                                 / no required action is pending
    no-sessions                  no active sign-in session
    no-offline-sessions          no offline session for any of the three applications

Options: --realm NAME (default hospital; use master for the administrators of the identity system).
Environment: KEYCLOAK_ADMIN_URL (default: a temporary kubectl port-forward) and the admin credential
of scripts/kc_auth.py. Standard library only; works with the macOS system Python 3.9.
"""
import datetime
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sso as t

HOSPITAL_ROLES = ["nurse", "physician", "scheduler", "report-analyst", "compliance-auditor", "it-admin"]
APP_CLIENTS = ["ehr-demo", "wiki-demo", "dashboard-demo"]
FAILS = 0


def when(ms):
    d = datetime.datetime.fromtimestamp(ms / 1000, tz=datetime.timezone.utc)
    return d.strftime("%Y-%m-%d %H:%M:%S UTC")


def get(admin, path):
    status, body = admin.call("GET", path)
    if status != 200:
        sys.exit("GET %s answered HTTP %s." % (path, status))
    return body


def collect(admin, realm, username):
    found = get(admin, "/admin/realms/%s/users?%s" % (realm, urllib.parse.urlencode({"username": username, "exact": "true"})))
    if not found:
        return None
    user = found[0]
    uid = user["id"]
    base = "/admin/realms/%s/users/%s" % (realm, uid)
    info = {"user": user}
    info["groups"] = get(admin, base + "/groups")
    info["direct"] = [r["name"] for r in get(admin, base + "/role-mappings/realm") if r["name"] != "default-roles-" + realm]
    info["effective"] = sorted(r["name"] for r in get(admin, base + "/role-mappings/realm/composite"))
    via_group = {}
    for g in info["groups"]:
        for r in get(admin, "/admin/realms/%s/groups/%s/role-mappings/realm/composite" % (realm, g["id"])):
            via_group.setdefault(r["name"], []).append(g["name"])
    info["via_group"] = via_group
    info["credentials"] = get(admin, base + "/credentials")
    info["sessions"] = get(admin, base + "/sessions")
    offline = []
    for client_id in APP_CLIENTS:
        status, clients = admin.call("GET", "/admin/realms/%s/clients?%s" % (realm, urllib.parse.urlencode({"clientId": client_id})))
        if status != 200 or not clients:
            continue
        status, sessions = admin.call("GET", "%s/offline-sessions/%s" % (base, clients[0]["id"]))
        if status == 200 and sessions:
            offline += [(client_id, s) for s in sessions]
    info["offline"] = offline
    info["events"] = get(admin, "/admin/realms/%s/events?%s" % (realm, urllib.parse.urlencode({"user": uid, "max": 8})))
    return info


def show(info, realm):
    user = info["user"]
    held = [r for r in info["effective"] if r in HOSPITAL_ROLES]
    print("User %s  (realm %s, id %s)" % (user["username"], realm, user["id"]))
    print("  Account          %s%s" % ("enabled" if user.get("enabled") else "DISABLED",
                                      "" if not user.get("email") else "   " + user["email"]))
    print("  Name             %s %s" % (user.get("firstName", ""), user.get("lastName", "")))
    print("  Groups           %s" % (", ".join(g["path"] for g in info["groups"]) or "none"))
    if held:
        for r in held:
            print("  Hospital role    %s  (from group %s)" % (r, ", ".join(info["via_group"].get(r, [])) or "a direct assignment"))
    else:
        print("  Hospital role    none")
    print("  Direct roles     %s" % (", ".join(info["direct"]) or "none"))
    otps = [c for c in info["credentials"] if c.get("type") == "otp"]
    print("  Authenticator    %s" % ("enrolled: " + ", ".join(c.get("userLabel") or "(no label)" for c in otps) if otps else "NOT ENROLLED"))
    print("  Required actions %s" % (", ".join(user.get("requiredActions") or []) or "none"))
    print("  Sessions         %d active" % len(info["sessions"]))
    for s in info["sessions"]:
        print("    started %s, last access %s, from %s, clients: %s" % (
            when(s["start"]), when(s["lastAccess"]), s.get("ipAddress", "-"), ", ".join(sorted((s.get("clients") or {}).values())) or "-"))
    print("  Offline sessions %s" % (str(len(info["offline"])) if info["offline"] else "none"))
    print("  Latest events")
    if not info["events"]:
        print("    none stored")
    for e in info["events"]:
        print("    %s  %-22s %-16s %s%s" % (when(e["time"]), e["type"], e.get("clientId") or "-", e.get("ipAddress") or "-",
                                            "  error=" + e["error"] if e.get("error") else ""))


def check(ok, message):
    global FAILS
    if ok:
        print("[ OK ] " + message)
    else:
        FAILS += 1
        print("[FAIL] " + message)


def run_expect(info, spec):
    user = info["user"]
    held = [r for r in info["effective"] if r in HOSPITAL_ROLES]
    groups = [g["name"] for g in info["groups"]]
    otps = [c for c in info["credentials"] if c.get("type") == "otp"]
    for item in [x.strip() for x in spec.split(",") if x.strip()]:
        name, _, value = item.partition("=")
        if item == "enabled":
            check(user.get("enabled") is True, "the account is enabled")
        elif item == "disabled":
            check(user.get("enabled") is False, "the account is disabled")
        elif name == "group":
            check(value in groups, "member of group %s" % value)
        elif item == "no-groups":
            check(not groups, "member of no group")
        elif item == "one-group":
            check(len(groups) == 1, "member of exactly one group (%s)" % (", ".join(groups) or "none"))
        elif name == "role":
            check(value in held, "holds the hospital role %s (holds: %s)" % (value, ", ".join(held) or "none"))
        elif item == "no-role":
            check(not held, "holds no hospital role (holds: %s)" % (", ".join(held) or "none"))
        elif item == "no-direct-roles":
            check(not info["direct"], "no role is assigned directly (%s)" % (", ".join(info["direct"]) or "none"))
        elif item == "otp":
            check(bool(otps), "an authenticator is enrolled")
        elif item == "no-otp":
            check(not otps, "no authenticator is enrolled")
        elif name == "action":
            check(value in (user.get("requiredActions") or []), "required action %s is pending" % value)
        elif item == "no-actions":
            check(not user.get("requiredActions"), "no required action is pending")
        elif item == "no-sessions":
            check(not info["sessions"], "no active session (%d)" % len(info["sessions"]))
        elif item == "no-offline-sessions":
            check(not info["offline"], "no offline session (%d)" % len(info["offline"]))
        else:
            sys.exit("Unknown condition in --expect: %s" % item)


def main():
    argv = sys.argv[1:]
    realm, expect, names = t.REALM, None, []
    i = 0
    while i < len(argv):
        if argv[i] == "--realm" and i + 1 < len(argv):
            realm = argv[i + 1]
            i += 2
        elif argv[i] == "--expect" and i + 1 < len(argv):
            expect = (expect + "," if expect else "") + argv[i + 1]
            i += 2
        elif argv[i] in ("-h", "--help"):
            sys.exit(__doc__)
        else:
            names.append(argv[i])
            i += 1
    if len(names) != 1:
        sys.exit(__doc__)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = t.PortForward()
        base = forward.url
    try:
        admin = t.Admin(base)
        info = collect(admin, realm, names[0])
        if info is None:
            print("No user named %s in realm %s." % (names[0], realm))
            sys.exit(1)
        show(info, realm)
        if expect:
            print()
            run_expect(info, expect)
            print("\n%s" % ("All conditions hold." if not FAILS else "%d condition(s) do not hold." % FAILS))
    finally:
        if forward:
            forward.close()
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
