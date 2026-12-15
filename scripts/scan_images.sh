#!/usr/bin/env bash
# Part 2, Phase 6: scan the images the cluster runs for known vulnerabilities with Trivy.
# Run from the repository root:  bash scripts/scan_images.sh
# Needs TRIVY_IMAGE in versions.env, pinned by digest (bash scripts/pin_image.sh TRIVY_IMAGE aquasec/trivy:0.69.3),
# and the Docker daemon. Trivy runs in a container, reads the images through the Docker socket, and keeps
# its vulnerability database in the Docker volume hospital-iam-trivy-cache (the database is downloaded on
# the first run, which needs the network).
# For each image it writes reports/trivy/<name>.json (git-ignored) and, for all of them, reports/trivy/summary.txt:
# the HIGH and CRITICAL findings, split into those with a fixed version available and those without.
# The scan reports; it does not fail on findings. What to do about them is decided in docs/build-process.md.
# Written for bash 3.2 and later.

cd "$(dirname "$0")/.." || exit 1
if [ ! -f versions.env ]; then echo "versions.env must exist in the repository root."; exit 1; fi
set -a; . ./versions.env; set +a
case "${TRIVY_IMAGE:-}" in
  *@sha256:*) ;;
  *) echo "TRIVY_IMAGE in versions.env is not pinned by digest. Run:  bash scripts/pin_image.sh TRIVY_IMAGE aquasec/trivy:0.69.3"; exit 1;;
esac
if ! docker info >/dev/null 2>&1; then echo "The Docker daemon is not running."; exit 1; fi
mkdir -p reports/trivy || exit 1

# name=image
IMAGES="keycloak=$KEYCLOAK_LOCAL_IMAGE app=$APP_LOCAL_IMAGE nginx=$NGINX_IMAGE postgres=$POSTGRES_IMAGE python=$PYTHON_IMAGE"
for pair in $IMAGES; do
  name=${pair%%=*}; image=${pair#*=}
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    echo "Pulling $image ..."; docker pull "$image" >/dev/null || { echo "Could not pull $image."; exit 1; }
  fi
done

fail=0
for pair in $IMAGES; do
  name=${pair%%=*}; image=${pair#*=}
  echo "Scanning $name ($image) ..."
  docker run --rm \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -v hospital-iam-trivy-cache:/root/.cache \
    -v "$PWD/reports/trivy:/reports" \
    "$TRIVY_IMAGE" image --scanners vuln --severity HIGH,CRITICAL --format json \
    --output "/reports/$name.json" "$image" >/dev/null 2>"reports/trivy/$name.err"
  if [ ! -s "reports/trivy/$name.json" ]; then echo "  the scan of $name failed; see reports/trivy/$name.err"; fail=1; else rm -f "reports/trivy/$name.err"; fi
done
[ "$fail" -eq 0 ] || exit 1

python3 - "$TRIVY_IMAGE" $IMAGES <<'PY'
import datetime, json, sys
scanner = sys.argv[1]
pairs = [a.split("=", 1) for a in sys.argv[2:]]
lines = ["Image scan summary", "scanner  " + scanner,
         "date     " + datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "",
         "%-10s %-34s %8s %8s %12s %12s" % ("name", "image", "CRITICAL", "HIGH", "with a fix", "no fix yet")]
detail = []
for name, image in pairs:
    data = json.load(open("reports/trivy/%s.json" % name))
    found = []
    for result in data.get("Results") or []:
        for v in result.get("Vulnerabilities") or []:
            found.append((v["Severity"], v["VulnerabilityID"], v["PkgName"], v.get("InstalledVersion", ""),
                          v.get("FixedVersion", ""), result.get("Target", "")))
    crit = sum(1 for f in found if f[0] == "CRITICAL")
    high = sum(1 for f in found if f[0] == "HIGH")
    fixed = sum(1 for f in found if f[4])
    short = image if len(image) <= 34 else image[:31] + "..."
    lines.append("%-10s %-34s %8d %8d %12d %12d" % (name, short, crit, high, fixed, len(found) - fixed))
    for f in sorted(found, key=lambda f: (f[0] != "CRITICAL", f[2], f[1])):
        detail.append("%-10s %-8s %-18s %-24s %-18s %s" % (name, f[0], f[1], f[2], f[3], ("fixed in " + f[4]) if f[4] else "no fix yet"))
text = "\n".join(lines)
if detail:
    text += "\n\nFindings\n" + "\n".join(detail)
open("reports/trivy/summary.txt", "w").write(text + "\n")
print(text)
PY
