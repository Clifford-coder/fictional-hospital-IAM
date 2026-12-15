#!/usr/bin/env python3
"""Hourly export of the namespace's pod logs to the audit archive volume.

Runs as the CronJob audit-export (k8s/base/audit.yaml) with a ServiceAccount that may read pods
and their logs in this namespace and nothing else. For every pod labelled part-of=hospital-iam and
every container in it (and the previous container of one that restarted) it reads the log since the
last export and writes one compressed file of JSON lines:

    /archive/<YYYY-MM-DD>/<pod>.<container>.<YYYYMMDDTHHMMSSZ>.jsonl.gz
    /archive/<YYYY-MM-DD>/<pod>.<container>.<YYYYMMDDTHHMMSSZ>.jsonl.gz.sha256

Each line of a file is one log line: {"ts", "pod", "container", "app", "log"} when the line is
itself JSON (Keycloak) or {"ts", "pod", "container", "app", "text"} when it is not (nginx, the
application). "ts" is the time the container runtime stamped on the line.

Files whose day is older than RETAIN_DAYS are deleted. The state (the time of the last line
exported for each container) is kept in /archive/state.json; a line is exported once.

Only the Python standard library is used. Environment:
    RETAIN_DAYS        days to keep (default 2190, six years)
    ARCHIVE_DIR        default /archive
    SELECTOR           default app.kubernetes.io/part-of=hospital-iam
    KUBE_API           default https://$KUBERNETES_SERVICE_HOST:$KUBERNETES_SERVICE_PORT
    KUBE_TOKEN_FILE, KUBE_CA_FILE, KUBE_NAMESPACE_FILE   defaults under /var/run/secrets/kubernetes.io/serviceaccount
"""
import datetime
import gzip
import hashlib
import json
import os
import shutil
import ssl
import urllib.error
import urllib.parse
import urllib.request

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"
ARCHIVE = os.environ.get("ARCHIVE_DIR", "/archive")
SELECTOR = os.environ.get("SELECTOR", "app.kubernetes.io/part-of=hospital-iam")
RETAIN_DAYS = int(os.environ.get("RETAIN_DAYS", "2190"))
STATE_FILE = os.path.join(ARCHIVE, "state.json")


def api_base():
    if os.environ.get("KUBE_API"):
        return os.environ["KUBE_API"].rstrip("/")
    return "https://%s:%s" % (os.environ["KUBERNETES_SERVICE_HOST"], os.environ["KUBERNETES_SERVICE_PORT"])


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


class Kube:
    def __init__(self):
        self.base = api_base()
        self.token = read(os.environ.get("KUBE_TOKEN_FILE", SA_DIR + "/token"))
        self.namespace = read(os.environ.get("KUBE_NAMESPACE_FILE", SA_DIR + "/namespace"))
        if self.base.startswith("https"):
            ctx = ssl.create_default_context(cafile=os.environ.get("KUBE_CA_FILE", SA_DIR + "/ca.crt"))
            self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
        else:
            self.opener = urllib.request.build_opener()

    def get(self, path, query=None, allow=()):
        url = self.base + path + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + self.token})
        try:
            with self.opener.open(req, timeout=60) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            body = err.read()
            if err.code in allow:
                return err.code, body
            raise SystemExit("Kubernetes API answered HTTP %s for %s: %s" % (err.code, path, body[:200].decode("utf-8", "replace")))


def split_line(line):
    """'2026-12-14T23:00:01.123456789Z message' -> (stamp, message)."""
    stamp, _, message = line.partition(" ")
    return stamp, message


def containers_of(pod):
    """(container name, previous?) pairs for one pod."""
    names = [c["name"] for c in pod["spec"].get("containers", [])]
    out = [(n, False) for n in names]
    for status in pod.get("status", {}).get("containerStatuses", []) or []:
        if status.get("restartCount", 0) > 0:
            out.append((status["name"], True))
    return out


def stamp_key(stamp):
    """Sortable key for a Kubernetes log timestamp (nanosecond precision, 'Z' suffix)."""
    base, _, frac = stamp.rstrip("Z").partition(".")
    return base + "." + (frac + "000000000")[:9]


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"last": {}}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, STATE_FILE)


def write_day_file(day, pod, container, run_stamp, records):
    folder = os.path.join(ARCHIVE, day)
    os.makedirs(folder, exist_ok=True)
    name = "%s.%s.%s.jsonl.gz" % (pod, container, run_stamp)
    path = os.path.join(folder, name)
    tmp = path + ".part"
    digest = hashlib.sha256()
    with open(tmp, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            for rec in records:
                gz.write((json.dumps(rec, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8"))
    with open(tmp, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    os.replace(tmp, path)
    with open(path + ".sha256", "w", encoding="utf-8") as f:
        f.write("%s  %s\n" % (digest.hexdigest(), name))
    return path


def prune(today):
    """Delete day folders older than RETAIN_DAYS. Returns the number of days removed."""
    cutoff = (today - datetime.timedelta(days=RETAIN_DAYS)).isoformat()
    removed = 0
    for entry in sorted(os.listdir(ARCHIVE)):
        full = os.path.join(ARCHIVE, entry)
        if os.path.isdir(full) and len(entry) == 10 and entry[4] == "-" and entry[7] == "-" and entry < cutoff:
            shutil.rmtree(full)
            removed += 1
    return removed


def main():
    kube = Kube()
    os.makedirs(ARCHIVE, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    run_stamp = now.strftime("%Y%m%dT%H%M%SZ")
    state = load_state()
    last = state.setdefault("last", {})

    _, body = kube.get("/api/v1/namespaces/%s/pods" % kube.namespace, {"labelSelector": SELECTOR})
    pods = json.loads(body).get("items", [])
    summary = {"pods": len(pods), "files": 0, "lines": 0}

    for pod in sorted(pods, key=lambda p: p["metadata"]["name"]):
        name = pod["metadata"]["name"]
        app = pod["metadata"].get("labels", {}).get("app.kubernetes.io/name", "")
        uid = pod["metadata"]["uid"]
        for container, previous in containers_of(pod):
            key = "%s/%s/%s%s" % (uid, name, container, "/previous" if previous else "")
            since = last.get(key)
            query = {"container": container, "timestamps": "true"}
            if previous:
                query["previous"] = "true"
            if since:
                query["sinceTime"] = since.split(".")[0] + "Z"
            status, raw = kube.get("/api/v1/namespaces/%s/pods/%s/log" % (kube.namespace, name), query, allow=(400, 404))
            if status != 200:
                # No log yet (a container that has not started) or no previous container: not an error.
                continue
            records_by_day = {}
            newest = since
            for line in raw.decode("utf-8", "replace").splitlines():
                if not line:
                    continue
                stamp, message = split_line(line)
                if since and stamp_key(stamp) <= stamp_key(since):
                    continue
                rec = {"ts": stamp, "pod": name, "container": container, "app": app}
                if previous:
                    rec["previous"] = True
                try:
                    parsed = json.loads(message)
                    if isinstance(parsed, dict):
                        rec["log"] = parsed
                    else:
                        rec["text"] = message
                except ValueError:
                    rec["text"] = message
                records_by_day.setdefault(stamp[:10], []).append(rec)
                if newest is None or stamp_key(stamp) > stamp_key(newest):
                    newest = stamp
            for day, recs in sorted(records_by_day.items()):
                write_day_file(day, name + ("-previous" if previous else ""), container, run_stamp, recs)
                summary["files"] += 1
                summary["lines"] += len(recs)
            if newest:
                last[key] = newest

    # Forget containers of pods that no longer exist, so the state file does not grow forever.
    live = {"%s/%s" % (p["metadata"]["uid"], p["metadata"]["name"]) for p in pods}
    for key in list(last):
        if "/".join(key.split("/")[:2]) not in live:
            del last[key]

    state["last_run"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    save_state(state)
    summary["pruned_days"] = prune(now.date())
    summary["retain_days"] = RETAIN_DAYS
    print(json.dumps({"audit_export": summary, "time": state["last_run"]}))


if __name__ == "__main__":
    main()
