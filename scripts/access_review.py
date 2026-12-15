#!/usr/bin/env python3
"""Part 2, Phase 7: export the data for the quarterly access review and list what needs a decision.

    python3 scripts/access_review.py                        export and report
    python3 scripts/access_review.py --roster roster.csv    also compare with the HR roster
    python3 scripts/access_review.py --out DIR              write the files to DIR

Read-only. For the hospital realm it writes, to access-review/<YYYY-MM-DD-HHMM>/ (git-ignored, mode 700,
files mode 600):

    users.csv            every user: username, name, email, enabled, groups, hospital roles, direct
                         roles, authenticator enrolled, required actions, last sign-in seen, findings
    groups.csv           every group: its role, its members and how many are enabled
    administrators.csv   every account in the master realm (the administrators of the identity system)
    findings.txt         the same findings that are printed

Findings it looks for (each is a question for the reviewer, not a decision made by the script):
    disabled account that is still in a group    offboarding removes group membership
    enabled account in no group                  no access, or a missed onboarding step
    enabled account in more than one group       the policy is exactly one department group
    role assigned directly to a user             roles come from groups only
    enabled account without an authenticator     with "first sign-in pending" when it never signed in
    enabled account with no sign-in in the stored events (the realm keeps 90 days of them)
    temporary (bootstrap) administrator, or an administrator without an authenticator
    with --roster: an enabled account that is not on the roster (a disabled one is a departure, listed separately), and a roster name with no account

--roster takes a CSV file with a column named username, or a text file with one username per line.
Environment: KEYCLOAK_ADMIN_URL (default: a temporary kubectl port-forward) and the admin credential
of scripts/kc_auth.py. Standard library only; works with the macOS system Python 3.9.
"""
import csv
import datetime
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sso as t

HOSPITAL_ROLES = ["nurse", "physician", "scheduler", "report-analyst", "compliance-auditor", "it-admin"]


def get(admin, path, allow_404=False):
    status, body = admin.call("GET", path)
    if status == 404 and allow_404:
        return None
    if status != 200:
        sys.exit("GET %s answered HTTP %s." % (path, status))
    return body


def all_users(admin, realm):
    users, first = [], 0
    while True:
        page = get(admin, "/admin/realms/%s/users?first=%d&max=100" % (realm, first))
        users += page
        if len(page) < 100:
            return users
        first += 100


def last_login(admin, realm, uid):
    events = get(admin, "/admin/realms/%s/events?%s" % (realm, urllib.parse.urlencode(
        [("user", uid), ("type", "LOGIN"), ("max", 1)])))
    return events[0]["time"] if events else None


def utc(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, tz=datetime.timezone.utc).strftime("%Y-%m-%d")


def read_roster(path):
    """A CSV with a header row that has a column named username (one column or more), or a text
    file with one username per line. A byte-order mark and Windows line endings are accepted."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        lines = [ln for ln in f.read().splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    names = set()
    header = [c.strip().lower() for c in next(csv.reader(lines[:1]))] if lines else []
    if "username" in header:
        for row in csv.DictReader(lines):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            if row.get("username"):
                names.add(row["username"].lower())
    else:
        for line in lines:
            names.add(line.strip().lower())
    return names


def review_hospital(admin, realm, roster, window_days):
    users = all_users(admin, realm)
    rows, findings = [], []
    group_members = {}
    for u in sorted(users, key=lambda u: u["username"]):
        base = "/admin/realms/%s/users/%s" % (realm, u["id"])
        groups = get(admin, base + "/groups")
        direct = [r["name"] for r in get(admin, base + "/role-mappings/realm") if r["name"] != "default-roles-" + realm]
        effective = [r["name"] for r in get(admin, base + "/role-mappings/realm/composite")]
        held = sorted(r for r in effective if r in HOSPITAL_ROLES)
        otp = any(c.get("type") == "otp" for c in get(admin, base + "/credentials"))
        seen = last_login(admin, realm, u["id"])
        name = u["username"]
        enabled = bool(u.get("enabled"))
        for g in groups:
            group_members.setdefault(g["name"], []).append((name, enabled))
        row = {
            "username": name, "name": ("%s %s" % (u.get("firstName", ""), u.get("lastName", ""))).strip(),
            "email": u.get("email", ""), "enabled": "yes" if enabled else "no",
            "groups": "; ".join(g["name"] for g in groups), "hospital_roles": "; ".join(held),
            "direct_roles": "; ".join(direct), "authenticator": "yes" if otp else "no",
            "required_actions": "; ".join(u.get("requiredActions") or []),
            "last_sign_in_seen": utc(seen) if seen else "", "findings": [],
        }
        f = row["findings"]
        if not enabled and groups:
            f.append("disabled but still in group %s" % ", ".join(g["name"] for g in groups))
        if enabled and not groups:
            f.append("enabled, in no group")
        if enabled and len(groups) > 1:
            f.append("enabled, in %d groups" % len(groups))
        if direct:
            f.append("role assigned directly: %s" % ", ".join(direct))
        if enabled and not otp:
            f.append("no authenticator" + (" (first sign-in pending)" if not seen else ""))
        if enabled and not seen:
            f.append("no sign-in in the stored events (%d days)" % window_days)
        if roster is not None and enabled and name.lower() not in roster:
            f.append("not on the roster")
        rows.append(row)
        for x in f:
            findings.append((name, x))
    if roster is not None:
        have = {u["username"].lower() for u in users}
        for missing in sorted(roster - have):
            findings.append((missing, "on the roster, no account"))
    groups_out = []
    for g in get(admin, "/admin/realms/%s/groups" % realm):
        roles = [r["name"] for r in get(admin, "/admin/realms/%s/groups/%s/role-mappings/realm" % (realm, g["id"]))]
        members = sorted(group_members.get(g["name"], []))
        groups_out.append({"group": g["name"], "roles": "; ".join(roles), "members": len(members),
                           "enabled_members": sum(1 for m in members if m[1]),
                           "member_list": "; ".join(m[0] + ("" if m[1] else " (disabled)") for m in members)})
    return rows, groups_out, findings


def review_administrators(admin):
    rows, findings = [], []
    for u in sorted(all_users(admin, "master"), key=lambda u: u["username"]):
        base = "/admin/realms/master/users/%s" % u["id"]
        roles = sorted(r["name"] for r in get(admin, base + "/role-mappings/realm/composite") if r["name"] in ("admin", "create-realm"))
        otp = any(c.get("type") == "otp" for c in get(admin, base + "/credentials"))
        status, events = admin.call("GET", "/admin/realms/master/events?%s" % urllib.parse.urlencode(
            [("user", u["id"]), ("type", "LOGIN"), ("max", 1)]))
        if status == 403:
            seen, unreadable = None, True
        elif status == 200:
            seen, unreadable = (events[0]["time"] if events else None), False
        else:
            sys.exit("GET master events answered HTTP %s." % status)
        attrs = u.get("attributes") or {}
        temporary = "true" in [str(v).lower() for v in (attrs.get("is_temporary_admin") or [])]
        enabled = bool(u.get("enabled"))
        row = {"username": u["username"], "enabled": "yes" if enabled else "no", "roles": "; ".join(roles),
               "authenticator": "yes" if otp else "no", "temporary_admin": "yes" if temporary else "no",
               "last_sign_in_seen": utc(seen) if seen else ("not readable: the automation client lacks view-events on the master realm" if unreadable else "")}
        rows.append(row)
        if temporary:
            findings.append((u["username"], "temporary (bootstrap) administrator still exists"))
        if enabled and not otp and not u["username"].startswith("service-account-"):
            findings.append((u["username"], "administrator account without an authenticator"))
    return rows, findings


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            r = dict(r)
            if isinstance(r.get("findings"), list):
                r["findings"] = "; ".join(r["findings"])
            w.writerow(r)
    os.chmod(path, 0o600)


def main():
    argv = sys.argv[1:]
    roster_file, out = None, None
    i = 0
    while i < len(argv):
        if argv[i] == "--roster" and i + 1 < len(argv):
            roster_file = argv[i + 1]
            i += 2
        elif argv[i] == "--out" and i + 1 < len(argv):
            out = argv[i + 1]
            i += 2
        else:
            sys.exit(__doc__)
    roster = read_roster(roster_file) if roster_file else None
    if out is None:
        # One folder per run (UTC date and time), so a second run on the same day never overwrites the first.
        stem = os.path.join("access-review", datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d-%H%M"))
        out, n = stem, 1
        while os.path.exists(out):
            n += 1
            out = "%s-%d" % (stem, n)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = t.PortForward()
        base = forward.url
    try:
        admin = t.Admin(base)
        realm_info = get(admin, "/admin/realms/%s" % t.REALM)
        window_days = int(realm_info.get("eventsExpiration", 0) or 0) // 86400
        rows, groups, findings = review_hospital(admin, t.REALM, roster, window_days)
        admins, admin_findings = review_administrators(admin)
    finally:
        if forward:
            forward.close()
    os.makedirs(out, exist_ok=True)
    os.chmod(out, 0o700)
    write_csv(os.path.join(out, "users.csv"), rows, ["username", "name", "email", "enabled", "groups", "hospital_roles",
                                                      "direct_roles", "authenticator", "required_actions",
                                                      "last_sign_in_seen", "findings"])
    write_csv(os.path.join(out, "groups.csv"), groups, ["group", "roles", "members", "enabled_members", "member_list"])
    write_csv(os.path.join(out, "administrators.csv"), admins, ["username", "enabled", "roles", "authenticator",
                                                                 "temporary_admin", "last_sign_in_seen"])
    lines = []
    lines.append("Access review of realm %s, %s UTC" % (t.REALM, datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")))
    enabled = sum(1 for r in rows if r["enabled"] == "yes")
    lines.append("  %d user(s): %d enabled, %d disabled; %d group(s); %d account(s) in the master realm"
                 % (len(rows), enabled, len(rows) - enabled, len(groups), len(admins)))
    if roster is not None:
        lines.append("  roster: %d name(s) from %s" % (len(roster), roster_file))
    lines.append("")
    lines.append("Groups")
    for g in groups:
        lines.append("  %-12s role %-18s %d member(s), %d enabled" % (g["group"], g["roles"] or "-", g["members"], g["enabled_members"]))
    lines.append("")
    lines.append("Disabled accounts: %s" % (", ".join(r["username"] for r in rows if r["enabled"] == "no") or "none"))
    lines.append("Accounts in no group: %s" % (", ".join(r["username"] for r in rows if not r["groups"]) or "none"))
    lines.append("")
    all_findings = findings + [("master:" + n, m) for n, m in admin_findings]
    lines.append("Findings (%d)" % len(all_findings))
    for name, msg in all_findings:
        lines.append("  %-22s %s" % (name, msg))
    if not all_findings:
        lines.append("  none")
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out, "findings.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(os.path.join(out, "findings.txt"), 0o600)
    print(text)
    print("Files written to %s/ (users.csv, groups.csv, administrators.csv, findings.txt)." % out.rstrip("/"))


if __name__ == "__main__":
    main()
