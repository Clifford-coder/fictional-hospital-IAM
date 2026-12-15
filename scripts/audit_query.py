#!/usr/bin/env python3
"""Part 2, Phase 6: answer audit questions from Keycloak's event store and the exported logs.

    python3 scripts/audit_query.py who-disabled ivy.it
        Who disabled this user, and when? Reads the administrator events Keycloak stores for the
        hospital realm, resolves the administrator's name, and looks for the same change in the pod
        log (and in an archive folder, if given), so that the answer is corroborated by a second
        record that lives somewhere else.

    python3 scripts/audit_query.py signins ivy.it
        The recent sign-in events of one user (successes and failures) with the address each came from.

    python3 scripts/audit_query.py signins ivy.it.admin --realm master
        The same for an account in the master realm (the administrators of the identity system).

    python3 scripts/audit_query.py breakglass
        Every sign-in, failed sign-in and administrator action of the sealed break-glass account,
        from the pod log and the archive (and from the stored master realm events when the
        automation client may read them). No output of events means the account has not been used.

    python3 scripts/audit_query.py admin-actions [DAYS]
        The administrator events of the last DAYS days (default 1) in the hospital realm, and in the
        master realm when readable: when, who, what, on which user or group (names, not ids, while
        the object still exists).

Options:
    --realm NAME     the realm of the user for signins (default hospital)
    --archive DIR    also search the exported log files under DIR (see scripts/audit_fetch.sh)
    --no-live-log    do not read the live pod log
    --max N          how many events to read from Keycloak (default 1000)
Environment: KEYCLOAK_ADMIN_URL (default: a temporary port-forward), the admin credential of
scripts/kc_auth.py, KEYCLOAK_LOGS_CMD (default: kubectl logs of the keycloak Deployment).
Standard library only; works with the macOS system Python 3.9. Times are shown in UTC and local time.
"""
import datetime
import glob
import gzip
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sso as t

PAIR = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def when(ms):
    utc = datetime.datetime.fromtimestamp(ms / 1000.0, datetime.timezone.utc)
    return "%s UTC (%s local)" % (utc.strftime("%Y-%m-%d %H:%M:%S"), utc.astimezone().strftime("%H:%M:%S %Z"))


def parse_message(message):
    return {k: v.replace('\\"', '"') for k, v in PAIR.findall(message or "")}


def live_log_records():
    cmd = os.environ.get("KEYCLOAK_LOGS_CMD") or (
        "kubectl --context %s -n %s logs deploy/keycloak --tail=-1" % (t.CONTEXT, t.NAMESPACE))
    code, out = t.run_command(cmd)
    if code != 0:
        return None
    records = []
    for line in out.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("loggerName") == "org.keycloak.events":
            records.append((obj.get("timestamp", ""), parse_message(obj.get("message", "")), "live pod log"))
    return records


def archive_records(folder):
    records = []
    for path in sorted(glob.glob(os.path.join(folder, "*", "*.jsonl.gz"))):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                log = rec.get("log")
                if isinstance(log, dict) and log.get("loggerName") == "org.keycloak.events":
                    records.append((log.get("timestamp", rec.get("ts", "")), parse_message(log.get("message", "")),
                                    "archive " + os.path.relpath(path, folder)))
    return records


def iso_to_ms(text):
    try:
        text = re.sub(r"(\.\d{6})\d+", r"\1", text).replace("Z", "+00:00")
        return int(datetime.datetime.fromisoformat(text).timestamp() * 1000)
    except ValueError:
        return None


def actor_name(admin, realm_names, auth):
    uid, rid = auth.get("userId"), auth.get("realmId")
    realm = realm_names.get(rid, rid)
    status, user = admin.call("GET", "/admin/realms/master/users/%s" % uid) if realm == "master" else (404, None)
    if status == 200 and isinstance(user, dict):
        return user.get("username"), realm
    return None, realm


def realm_names(admin):
    names = {}
    for name in ("master", t.REALM):
        status, body = admin.call("GET", "/admin/realms/%s" % name)
        if status == 200 and isinstance(body, dict):
            names[body["id"]] = name
    return names


def who_disabled(admin, username, args):
    status, found = admin.call("GET", "/admin/realms/%s/users?%s" % (t.REALM, urllib.parse.urlencode(
        {"username": username, "exact": "true"})))
    user = found[0] if status == 200 and found else None
    if user:
        print("User %s: id %s, currently %s." % (username, user["id"], "enabled" if user.get("enabled") else "DISABLED"))
    else:
        print("No user named %s exists now; searching the stored events by name." % username)
    status, events = admin.call("GET", "/admin/realms/%s/admin-events?%s" % (t.REALM, urllib.parse.urlencode(
        {"resourceTypes": "USER", "operationTypes": "UPDATE", "max": args["max"]})))
    if status != 200:
        sys.exit("Could not read the administrator events (HTTP %s)." % status)
    names = realm_names(admin)
    hits = []
    for e in sorted(events, key=lambda e: e["time"]):
        try:
            rep = json.loads(e.get("representation") or "{}")
        except ValueError:
            rep = {}
        same = (user and e.get("resourcePath") == "users/%s" % user["id"]) or (not user and rep.get("username") == username)
        if same and rep.get("enabled") is False:
            hits.append(e)
    if not hits:
        print("No stored administrator event shows %s being disabled." % username)
        print("(Administrator events are kept for 365 days; a user disabled by an automatic lock-out is not 'disabled'.)")
        return 1
    records = []
    if not args["no_live_log"]:
        live = live_log_records()
        if live is None:
            print("note: the live pod log could not be read.")
        else:
            records += live
    if args["archive"]:
        records += archive_records(args["archive"])
    for e in hits:
        auth = e.get("authDetails") or {}
        name, realm = actor_name(admin, names, auth)
        print()
        print("Disabled at %s" % when(e["time"]))
        print("  by            %s (id %s, realm %s)" % (name or "an account that no longer exists", auth.get("userId"), realm))
        print("  from address  %s" % auth.get("ipAddress"))
        print("  resource      %s" % e.get("resourcePath"))
        match = [r for r in records
                 if r[1].get("resourcePath") == e.get("resourcePath") and r[1].get("updated_enabled") == "false"
                 and r[1].get("userId") == auth.get("userId")
                 and (iso_to_ms(r[0]) is None or abs(iso_to_ms(r[0]) - e["time"]) < 5000)]
        if match:
            print("  corroborated by %d log record(s): %s" % (len(match), ", ".join(sorted({m[2] for m in match}))))
        else:
            print("  not corroborated: no matching log record in the sources searched")
    return 0


def signins(admin, username, args):
    realm = args["realm"]
    status, found = admin.call("GET", "/admin/realms/%s/users?%s" % (realm, urllib.parse.urlencode(
        {"username": username, "exact": "true"})))
    if status != 200 or not found:
        sys.exit("No user named %s in realm %s." % (username, realm))
    uid = found[0]["id"]
    status, events = admin.call("GET", "/admin/realms/%s/events?%s" % (realm, urllib.parse.urlencode(
        [("user", uid), ("max", args["max"])])))
    if status == 403 and realm == "master":
        sys.exit("The automation client may not read the master realm's events. Read them in the console "
                 "(master realm, Events), or give the client the master-realm role view-events.")
    if status != 200:
        sys.exit("Could not read the events (HTTP %s)." % status)
    for e in sorted(events, key=lambda e: e["time"])[-30:]:
        print("%s  %-22s %-14s %s%s" % (when(e["time"]), e["type"], e.get("clientId") or "-", e.get("ipAddress") or "-",
                                         "  error=" + e["error"] if e.get("error") else ""))
    return 0


def break_glass(admin, args):
    status, found = admin.call("GET", "/admin/realms/master/users?%s" % urllib.parse.urlencode(
        {"username": "break-glass", "exact": "true"}))
    if status != 200 or not found:
        sys.exit("There is no break-glass account in the master realm.")
    uid = found[0]["id"]
    print("Break-glass account: id %s, currently %s." % (uid, "enabled" if found[0].get("enabled") else "DISABLED"))
    records = []
    if not args["no_live_log"]:
        live = live_log_records()
        if live is None:
            print("note: the live pod log could not be read.")
        else:
            records += live
    if args["archive"]:
        records += archive_records(args["archive"])
    mine = [r for r in records if r[1].get("realmName") == "master" and r[1].get("userId") == uid
            and (r[1].get("type") in ("LOGIN", "LOGIN_ERROR", "LOGOUT") or "operationType" in r[1])]
    seen, rows = set(), []
    for stamp, rec, source in mine:
        key = (stamp, rec.get("type") or rec.get("operationType"), rec.get("resourcePath"))
        if key in seen:
            continue
        seen.add(key)
        what = rec.get("type") or ("administrator action %s %s %s" % (rec.get("operationType"), rec.get("resourceType"), rec.get("resourcePath")))
        rows.append((stamp, what, rec.get("ipAddress", "-"), rec.get("error", ""), source))
    rows.sort()
    status, events = admin.call("GET", "/admin/realms/master/events?%s" % urllib.parse.urlencode(
        [("user", uid), ("max", args["max"])]))
    if status == 200:
        print("Stored master realm events for the account: %d." % len(events))
        for e in sorted(events, key=lambda e: e["time"]):
            if e["type"] in ("LOGIN", "LOGIN_ERROR", "LOGOUT"):
                print("  %s  %-12s %s%s   (stored events)" % (when(e["time"]), e["type"], e.get("ipAddress") or "-",
                                                             "  error=" + e["error"] if e.get("error") else ""))
    elif status == 403:
        print("note: the automation client may not read the stored master realm events; the log is used.")
    print()
    if not rows:
        print("No sign-in or administrator action by the break-glass account in the sources searched.")
        return 0
    print("%d record(s) in the pod log%s:" % (len(rows), " and the archive" if args["archive"] else ""))
    for stamp, what, ip, error, source in rows:
        print("  %s  %-48s %-14s %s%s" % (stamp[:19].replace("T", " "), what, ip, source, "  error=" + error if error else ""))
    return 0


def resolve_path(admin, realm, path, cache):
    def name_for(kind, ident):
        key = (realm, kind, ident)
        if key not in cache:
            status, body = admin.call("GET", "/admin/realms/%s/%s/%s" % (realm, kind, ident))
            field = "username" if kind == "users" else "name"
            cache[key] = body.get(field) if status == 200 and isinstance(body, dict) else None
        return cache[key]
    def sub(m):
        return "%s/%s" % (m.group(1), name_for(m.group(1), m.group(2)) or m.group(2) + " (gone)")
    return re.sub(r"(users|groups)/([0-9a-f]{8}-[0-9a-f-]{27})", sub, path or "")


def admin_actions(admin, days, args):
    since = int((datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).timestamp() * 1000)
    date_from = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days + 1)).strftime("%Y-%m-%d")
    names = realm_names(admin)
    cache, rows = {}, []
    for realm in ("hospital", "master"):
        status, events = admin.call("GET", "/admin/realms/%s/admin-events?%s" % (realm, urllib.parse.urlencode(
            {"dateFrom": date_from, "max": args["max"]})))
        if status == 403:
            print("note: the automation client may not read the %s realm's administrator events." % realm)
            continue
        if status != 200:
            sys.exit("Could not read the administrator events of %s (HTTP %s)." % (realm, status))
        for e in events:
            if e["time"] < since:
                continue
            auth = e.get("authDetails") or {}
            arealm = names.get(auth.get("realmId"), auth.get("realmId"))
            status, user = admin.call("GET", "/admin/realms/%s/users/%s" % (arealm, auth.get("userId"))) if arealm else (404, None)
            actor = user.get("username") if status == 200 and isinstance(user, dict) else "an account that no longer exists"
            rows.append((e["time"], "%s (%s)" % (actor, arealm), e["operationType"], e.get("resourceType", ""),
                         resolve_path(admin, realm, e.get("resourcePath"), cache), realm))
    rows.sort()
    print("Administrator events of the last %s day(s): %d" % (days, len(rows)))
    for ms, actor, op, rtype, path, realm in rows:
        print("  %s  %-30s %-8s %-18s %s%s" % (when(ms).split(" (")[0], actor, op, rtype, path, "" if realm == "hospital" else "   [master realm]"))
    if rows:
        print()
        counts = {}
        for _, actor, *_ in rows:
            counts[actor] = counts.get(actor, 0) + 1
        for actor, n in sorted(counts.items()):
            print("  %-30s %d action(s)" % (actor, n))
    return 0


def main():
    argv = sys.argv[1:]
    args = {"archive": None, "no_live_log": False, "max": 1000, "realm": t.REALM}
    rest = []
    i = 0
    while i < len(argv):
        if argv[i] == "--archive" and i + 1 < len(argv):
            args["archive"] = argv[i + 1]
            i += 2
        elif argv[i] == "--max" and i + 1 < len(argv):
            args["max"] = int(argv[i + 1])
            i += 2
        elif argv[i] == "--realm" and i + 1 < len(argv):
            args["realm"] = argv[i + 1]
            i += 2
        elif argv[i] == "--no-live-log":
            args["no_live_log"] = True
            i += 1
        else:
            rest.append(argv[i])
            i += 1
    ok = (len(rest) == 2 and rest[0] in ("who-disabled", "signins")) or rest == ["breakglass"] or \
        (rest[:1] == ["admin-actions"] and len(rest) <= 2 and (len(rest) == 1 or rest[1].isdigit()))
    if not ok:
        sys.exit(__doc__)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = t.PortForward()
        base = forward.url
    try:
        admin = t.Admin(base)
        if rest[0] == "who-disabled":
            code = who_disabled(admin, rest[1], args)
        elif rest[0] == "signins":
            code = signins(admin, rest[1], args)
        elif rest[0] == "breakglass":
            code = break_glass(admin, args)
        else:
            code = admin_actions(admin, int(rest[1]) if len(rest) == 2 else 1, args)
    finally:
        if forward:
            forward.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
