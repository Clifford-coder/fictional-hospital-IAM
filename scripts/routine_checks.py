#!/usr/bin/env python3
"""Part 2, Phase 7: the daily and weekly checks of the identity system, in one command.

    python3 scripts/routine_checks.py daily
    python3 scripts/routine_checks.py weekly       the daily checks and the weekly ones

Read-only. Run from the repository root with the environment loaded (. scripts/k8s_env.sh). Each line
starts with [ OK ], [WARN], [FAIL] or [info]; the exit status is 1 if any line is [FAIL]. The runbook
docs/runbooks/routine-checks.md says what to do about each.

Daily
    every pod is Running and Ready (a pod of a finished Job is Completed)
    no container restarted in the last 24 hours
    the nightly backup succeeded within 36 hours, and no later backup Job failed
    the hourly audit export succeeded within 130 minutes
    failed sign-ins in the last 24 hours (a user with 5 or more is locked out for a while)
    sign-ins to the master realm by the break-glass account in the last 24 hours
    administrator events in the last 24 hours, by administrator (the review reads them with
    scripts/audit_query.py admin-actions 1)

Weekly, in addition
    certificate expiry (warning under 30 days, failure under 7 days or not Ready)
    volume use: PostgreSQL's data, the backup volume and the audit archive against each claim's size,
    and what the audit archive would need for the full retention period at its present rate
    the age of the last image scan (warning after 7 days)

Environment: KEYCLOAK_ADMIN_URL (default: a temporary kubectl port-forward) and the admin credential of
scripts/kc_auth.py; KUBECTL (default kubectl) for the Kubernetes calls. Standard library only; works
with the macOS system Python 3.9.
"""
import datetime
import http.client
import json
import os
import re
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sso as t

NS = t.NAMESPACE
CTX = t.CONTEXT
KUBECTL = os.environ.get("KUBECTL", "kubectl")
NOW = datetime.datetime.now(datetime.timezone.utc)
FAILS = 0
WARNS = 0

BACKUP_MAX_HOURS = 36
EXPORT_OK_MINUTES = 130
FAILED_LOGINS_WARN_TOTAL = 20
FAILED_LOGINS_WARN_USER = 5
CERT_WARN_DAYS, CERT_FAIL_DAYS = 30, 7
VOLUME_WARN, VOLUME_FAIL = 0.70, 0.90
SCAN_MAX_DAYS = 7
RETAIN_DAYS = 2190


def ok(msg):
    print("[ OK ] " + msg)


def info(msg):
    print("[info] " + msg)


def warn(msg):
    global WARNS
    WARNS += 1
    print("[WARN] " + msg)


def fail(msg):
    global FAILS
    FAILS += 1
    print("[FAIL] " + msg)


def kube(*args):
    """Run kubectl and return (exit code, stdout)."""
    p = subprocess.run([KUBECTL, "--context", CTX] + list(args), capture_output=True, text=True)
    return p.returncode, p.stdout


def kube_json(*args):
    code, out = kube(*(list(args) + ["-o", "json"]))
    if code != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def parse_time(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def age_text(delta):
    minutes = int(delta.total_seconds() // 60)
    if minutes < 120:
        return "%d minute(s)" % minutes
    if minutes < 48 * 60:
        return "%.1f hours" % (minutes / 60.0)
    return "%.1f days" % (minutes / 1440.0)


def quantity(text):
    m = re.match(r"^(\d+(?:\.\d+)?)([KMGTP]i?)?$", str(text))
    if not m:
        return None
    mult = {None: 1, "K": 1000, "M": 1000 ** 2, "G": 1000 ** 3, "T": 1000 ** 4, "P": 1000 ** 5,
            "Ki": 1024, "Mi": 1024 ** 2, "Gi": 1024 ** 3, "Ti": 1024 ** 4, "Pi": 1024 ** 5}[m.group(2)]
    return float(m.group(1)) * mult


def human(n):
    for unit in ("bytes", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return "%d bytes" % n if unit == "bytes" else "%.1f %s" % (n, unit)
        n /= 1024.0


# ---------------------------------------------------------------- Kubernetes

def check_pods():
    data = kube_json("-n", NS, "get", "pods")
    if data is None:
        fail("could not read the pods of namespace %s (is the cluster up? kubectl --context %s get pods -n %s)" % (NS, CTX, NS))
        return
    bad, total, restarted = [], 0, []
    for pod in data.get("items", []):
        name = pod["metadata"]["name"]
        phase = pod.get("status", {}).get("phase")
        if phase == "Succeeded":
            continue
        total += 1
        statuses = pod.get("status", {}).get("containerStatuses") or []
        notready = [c["name"] for c in statuses if not c.get("ready")]
        if pod["metadata"].get("deletionTimestamp"):
            bad.append("%s (terminating)" % name)
        elif phase != "Running" or notready or not statuses:
            bad.append("%s (%s%s)" % (name, phase, ", not ready: " + ", ".join(notready) if notready else ""))
        for c in statuses:
            if c.get("restartCount", 0) > 0:
                fin = (c.get("lastState", {}).get("terminated") or {}).get("finishedAt")
                if fin and NOW - parse_time(fin) < datetime.timedelta(hours=24):
                    restarted.append("%s/%s (%d restart(s), last at %s)" % (name, c["name"], c["restartCount"], fin))
    if total == 0:
        fail("no pod in namespace %s" % NS)
    elif bad:
        fail("%d of %d pod(s) not Running and Ready: %s" % (len(bad), total, "; ".join(bad)))
    else:
        ok("all %d pod(s) are Running and Ready" % total)
    if restarted:
        warn("restarted in the last 24 hours: " + "; ".join(restarted))
    else:
        ok("no container restarted in the last 24 hours")


EXPECTED_WORKLOADS = (("deployments", "keycloak"), ("deployments", "nginx"), ("deployments", "sample-app"),
                      ("statefulsets", "postgres"))


def check_workloads():
    """Every workload of the system must have a ready replica. A pod check alone says 'all pods are
    ready' when a Deployment was scaled to zero and no pod exists to be unready."""
    found = {}
    for kind in ("deployments", "statefulsets"):
        data = kube_json("-n", NS, "get", kind)
        if data is None:
            fail("could not read the %s of namespace %s" % (kind, NS))
            return
        for item in data.get("items", []):
            found[(kind, item["metadata"]["name"])] = item
    bad = []
    for kind, name in EXPECTED_WORKLOADS:
        item = found.get((kind, name))
        if item is None:
            bad.append("%s %s does not exist" % (kind[:-1], name))
            continue
        want = item.get("spec", {}).get("replicas", 1)
        ready = item.get("status", {}).get("readyReplicas", 0) or 0
        if want == 0:
            bad.append("%s is scaled to zero" % name)
        elif ready < want:
            bad.append("%s has %d of %d replica(s) ready" % (name, ready, want))
    if bad:
        fail("workload(s) not serving: %s" % "; ".join(bad))
    else:
        ok("keycloak, postgres, nginx and sample-app each have all their replicas ready")


def cronjob_age(name):
    cj = kube_json("-n", NS, "get", "cronjob", name)
    if cj is None:
        return None, None
    last = cj.get("status", {}).get("lastSuccessfulTime")
    return cj, (NOW - parse_time(last)) if last else None


def check_backup():
    cj, age = cronjob_age("postgres-backup")
    if cj is None:
        fail("CronJob postgres-backup does not exist")
        return
    if cj.get("spec", {}).get("suspend"):
        fail("CronJob postgres-backup is suspended")
    if age is None:
        fail("the backup has never succeeded (bash scripts/backup_now.sh)")
        return
    if age > datetime.timedelta(hours=BACKUP_MAX_HOURS):
        fail("the last successful backup is %s old (the limit is %d hours)" % (age_text(age), BACKUP_MAX_HOURS))
    else:
        ok("the last successful backup is %s old" % age_text(age))
    jobs = kube_json("-n", NS, "get", "jobs")
    if jobs is not None:
        last_ok = NOW - age
        later_failed = []
        for j in jobs.get("items", []):
            owners = [o.get("name") for o in j["metadata"].get("ownerReferences", [])]
            if "postgres-backup" not in owners:
                continue
            created = parse_time(j["metadata"]["creationTimestamp"])
            if j.get("status", {}).get("failed", 0) > 0 and created > last_ok and not j.get("status", {}).get("succeeded"):
                later_failed.append(j["metadata"]["name"])
        if later_failed:
            fail("a backup Job failed after the last success: %s (kubectl -n %s logs job/%s)" % (", ".join(later_failed), NS, later_failed[-1]))
        else:
            ok("no backup Job failed since the last success")


def check_export():
    cj, age = cronjob_age("audit-export")
    if cj is None:
        fail("CronJob audit-export does not exist")
        return
    if cj.get("spec", {}).get("suspend"):
        fail("CronJob audit-export is suspended")
    if age is None:
        fail("the audit export has never succeeded (bash scripts/audit_export_now.sh)")
    elif age <= datetime.timedelta(minutes=EXPORT_OK_MINUTES):
        ok("the last audit export was %s ago" % age_text(age))
    elif age <= datetime.timedelta(hours=24):
        warn("the last audit export was %s ago (hourly expected); run bash scripts/audit_export_now.sh" % age_text(age))
    else:
        fail("the last audit export was %s ago; logs written since are at risk (bash scripts/audit_export_now.sh)" % age_text(age))


def check_certificates():
    data = kube_json("-n", NS, "get", "certificates.cert-manager.io")
    if data is None or not data.get("items"):
        fail("could not read the certificates (kubectl -n %s get certificates)" % NS)
        return
    for c in data["items"]:
        name = c["metadata"]["name"]
        st = c.get("status", {})
        ready = any(x.get("type") == "Ready" and x.get("status") == "True" for x in st.get("conditions", []))
        not_after = st.get("notAfter")
        if not not_after:
            fail("certificate %s has no expiry date in its status" % name)
            continue
        left = parse_time(not_after) - NOW
        days = left.total_seconds() / 86400.0
        renew = st.get("renewalTime", "not set")
        text = "certificate %s expires %s (%.0f days); renewal at %s" % (name, not_after, days, renew)
        if not ready or days < CERT_FAIL_DAYS:
            fail(text + ("" if ready else "; NOT Ready"))
        elif days < CERT_WARN_DAYS:
            warn(text)
        else:
            ok(text)


def pvc_sizes():
    data = kube_json("-n", NS, "get", "pvc")
    out = {}
    for p in (data or {}).get("items", []):
        out[p["metadata"]["name"]] = quantity(p["spec"]["resources"]["requests"]["storage"])
    return out


def volume_line(label, used, capacity):
    ratio = used / capacity if capacity else 0
    text = "%s holds %s of %s (%d%%)" % (label, human(used), human(capacity), round(ratio * 100))
    if ratio >= VOLUME_FAIL:
        fail(text)
    elif ratio >= VOLUME_WARN:
        warn(text)
    else:
        ok(text)


def check_volumes():
    sizes = pvc_sizes()
    if not sizes:
        warn("could not read the volume claims")
        return
    code, out = kube("-n", NS, "exec", "postgres-0", "-c", "postgres", "--", "du", "-sk", "/var/lib/postgresql/data")
    if code == 0 and out.split():
        claim = [n for n in sizes if n.startswith("data-postgres")]
        if claim:
            volume_line("PostgreSQL's data directory", int(out.split()[0]) * 1024, sizes[claim[0]])
    else:
        warn("could not measure PostgreSQL's data directory (kubectl exec postgres-0)")
    p = subprocess.run(["bash", "scripts/backup_fetch.sh", "--list"], capture_output=True, text=True)
    if p.returncode == 0 and "backup-data" in sizes:
        used = sum(int(m.group(1)) for m in re.finditer(r"^\s+(\d+) keycloak-.*\.dump\.gpg$", p.stdout, re.M))
        n = len(re.findall(r"\.dump\.gpg$", p.stdout, re.M))
        volume_line("the backup volume (%d backup(s))" % n, used, sizes["backup-data"])
    else:
        warn("could not list the backup volume (bash scripts/backup_fetch.sh --list)")
    p = subprocess.run(["bash", "scripts/audit_fetch.sh", "--list"], capture_output=True, text=True)
    days = re.findall(r"^(\d{4}-\d{2}-\d{2})\s+\d+ file\(s\)\s+(\d+) bytes$", p.stdout, re.M) if p.returncode == 0 else []
    if days and "audit-archive" in sizes:
        used = sum(int(b) for _, b in days)
        volume_line("the audit archive (%d day(s))" % len(days), used, sizes["audit-archive"])
        per_day = used / float(len(days))
        need = per_day * RETAIN_DAYS
        text = ("at the average of %s a day the archive needs %s for %d days; the claim is %s"
                % (human(per_day), human(need), RETAIN_DAYS, human(sizes["audit-archive"])))
        if need > sizes["audit-archive"]:
            warn(text + "; enlarge the claim or shorten the retention before it fills")
        else:
            ok(text)
    else:
        warn("could not list the audit archive (bash scripts/audit_fetch.sh --list)")


def check_scan():
    path = os.path.join("reports", "trivy", "summary.txt")
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        warn("%s does not exist (bash scripts/scan_images.sh)" % path)
        return
    m = re.search(r"^date\s+(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2}) UTC", text, re.M)
    if not m:
        warn("%s has no scan date" % path)
        return
    when = datetime.datetime(int(m.group(1)[:4]), int(m.group(1)[5:7]), int(m.group(1)[8:10]), int(m.group(2)),
                             int(m.group(3)), tzinfo=datetime.timezone.utc)
    days = (NOW - when).total_seconds() / 86400.0
    if days > SCAN_MAX_DAYS:
        warn("the last image scan is %.0f days old (bash scripts/scan_images.sh)" % days)
    else:
        ok("the last image scan is %.1f days old" % days)


# ---------------------------------------------------------------- Keycloak

def keycloak_checks():
    forward = None
    try:
        base = os.environ.get("KEYCLOAK_ADMIN_URL")
        if not base:
            try:
                forward = t.PortForward()
            except SystemExit as err:
                fail("could not reach Keycloak: %s" % err)
                return
            base = forward.url
        try:
            admin = t.Admin(base)
            check_failed_logins(admin)
            check_break_glass(admin)
            check_admin_events(admin)
        except SystemExit as err:
            fail("the Keycloak checks stopped: %s" % err)
        except (OSError, http.client.HTTPException) as err:
            fail("the Keycloak checks stopped: Keycloak did not answer (%s: %s). If the pod check above is also red, this is an outage: docs/runbooks/break-glass.md, section 5"
                 % (type(err).__name__, err))
    finally:
        if forward:
            forward.close()


def since_ms(hours):
    return int((NOW - datetime.timedelta(hours=hours)).timestamp() * 1000)


def check_failed_logins(admin):
    date_from = (NOW - datetime.timedelta(days=2)).strftime("%Y-%m-%d")
    status, events = admin.call("GET", "/admin/realms/%s/events?%s" % (t.REALM, urllib.parse.urlencode(
        [("type", "LOGIN_ERROR"), ("dateFrom", date_from), ("max", 1000)])))
    if status != 200:
        fail("could not read the sign-in events (HTTP %s)" % status)
        return
    cutoff = since_ms(24)
    recent = [e for e in events if e["time"] >= cutoff]
    if len(events) >= 1000:
        warn("1000 or more failed-sign-in events were returned; the counts below are a floor")
    by_user, by_ip, by_error = {}, {}, {}
    for e in recent:
        by_user[e.get("userId") or "(no such user)"] = by_user.get(e.get("userId") or "(no such user)", 0) + 1
        by_ip[e.get("ipAddress") or "-"] = by_ip.get(e.get("ipAddress") or "-", 0) + 1
        by_error[e.get("error") or "-"] = by_error.get(e.get("error") or "-", 0) + 1
    names = {}
    for uid in by_user:
        if uid != "(no such user)":
            s, u = admin.call("GET", "/admin/realms/%s/users/%s" % (t.REALM, uid))
            names[uid] = u.get("username") if s == 200 and isinstance(u, dict) else uid
    heavy = sorted(((n, names.get(uid, uid)) for uid, n in by_user.items() if n >= FAILED_LOGINS_WARN_USER), reverse=True)
    summary = ", ".join("%s %d" % (k, v) for k, v in sorted(by_error.items(), key=lambda kv: -kv[1]))
    if len(recent) >= FAILED_LOGINS_WARN_TOTAL or heavy:
        warn("%d failed sign-in(s) in the last 24 hours (%s)%s" % (
            len(recent), summary or "-", "; %d or more for: %s" % (FAILED_LOGINS_WARN_USER, ", ".join("%s (%d)" % (u, n) for n, u in heavy)) if heavy else ""))
        top = sorted(by_ip.items(), key=lambda kv: -kv[1])[:3]
        info("most failures came from: " + ", ".join("%s (%d)" % kv for kv in top))
    else:
        ok("%d failed sign-in(s) in the last 24 hours%s" % (len(recent), " (%s)" % summary if summary else ""))


def check_break_glass(admin):
    status, found = admin.call("GET", "/admin/realms/master/users?%s" % urllib.parse.urlencode({"username": "break-glass", "exact": "true"}))
    if status != 200 or not found:
        fail("the break-glass account does not exist in the master realm")
        return
    uid = found[0]["id"]
    if not found[0].get("enabled"):
        fail("the break-glass account is disabled")
    date_from = (NOW - datetime.timedelta(days=2)).strftime("%Y-%m-%d")
    status, events = admin.call("GET", "/admin/realms/master/events?%s" % urllib.parse.urlencode(
        [("user", uid), ("dateFrom", date_from), ("max", 200)]))
    if status == 403:
        warn("the break-glass account's events could not be read (the automation client needs the master-realm role view-events); "
             "check them in the console: master realm, Events, user ID %s" % uid)
        return
    if status != 200:
        fail("could not read the master realm's events (HTTP %s)" % status)
        return
    cutoff = since_ms(24)
    used = [e for e in events if e["time"] >= cutoff and e["type"] in ("LOGIN", "LOGIN_ERROR")]
    if used:
        fail("the break-glass account was used or tried %d time(s) in the last 24 hours (%s); there must be a recorded reason "
             "(python3 scripts/audit_query.py breakglass)" % (len(used), ", ".join(sorted({e["type"] for e in used}))))
    else:
        ok("the break-glass account was not used in the last 24 hours")


def check_admin_events(admin):
    date_from = (NOW - datetime.timedelta(days=2)).strftime("%Y-%m-%d")
    cutoff = since_ms(24)
    total, by_actor = 0, {}
    for realm in ("hospital", "master"):
        status, events = admin.call("GET", "/admin/realms/%s/admin-events?%s" % (realm, urllib.parse.urlencode(
            {"dateFrom": date_from, "max": 1000})))
        if status == 403:
            warn("the %s realm's administrator events could not be read" % realm)
            continue
        if status != 200:
            fail("could not read the %s realm's administrator events (HTTP %s)" % (realm, status))
            continue
        for e in events:
            if e["time"] < cutoff:
                continue
            total += 1
            auth = e.get("authDetails") or {}
            key = auth.get("userId") or "?"
            by_actor[key] = by_actor.get(key, 0) + 1
    names = {}
    for uid in by_actor:
        for realm in ("master", t.REALM):
            s, u = admin.call("GET", "/admin/realms/%s/users/%s" % (realm, uid))
            if s == 200 and isinstance(u, dict):
                names[uid] = u.get("username")
                break
    if total == 0:
        ok("no administrator event in the last 24 hours")
    else:
        info("%d administrator event(s) in the last 24 hours, to be read in the daily review: %s" % (
            total, ", ".join("%s %d" % (names.get(k, k + " (account gone)"), v) for k, v in sorted(by_actor.items(), key=lambda kv: -kv[1]))))
        info("read them with: python3 scripts/audit_query.py admin-actions 1")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("daily", "weekly"):
        sys.exit(__doc__)
    mode = sys.argv[1]
    print("Routine checks (%s), %s UTC\n" % (mode, NOW.strftime("%Y-%m-%d %H:%M")))
    print("== Workloads and jobs")
    check_pods()
    check_workloads()
    check_backup()
    check_export()
    print("\n== Sign-ins and administration")
    keycloak_checks()
    if mode == "weekly":
        print("\n== Weekly")
        check_certificates()
        check_volumes()
        check_scan()
    print("\n%d failure(s), %d warning(s)." % (FAILS, WARNS))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
