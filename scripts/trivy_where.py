#!/usr/bin/env python3
"""Part 2, Phase 6: show where in an image a scanned package was found.

    python3 scripts/trivy_where.py postgres stdlib libxml2
    python3 scripts/trivy_where.py app msgpack urllib3 setuptools Authlib

The first argument is the image's name in reports/trivy/ (keycloak, app, nginx, postgres, python); the
others are package names. For every HIGH or CRITICAL finding in those packages it prints the file or
operating-system layer the scanner read it from, which says whether the package is the application's
own dependency, a tool bundled in the base image, or a system library.
Standard library only; works with the macOS system Python 3.9.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    name, wanted = sys.argv[1], {p.lower() for p in sys.argv[2:]}
    path = os.path.join(ROOT, "reports", "trivy", name + ".json")
    if not os.path.exists(path):
        sys.exit("No report at %s (run scripts/scan_images.sh)." % path)
    with open(path) as handle:
        report = json.load(handle)
    seen = set()
    for result in report.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            if vuln.get("Severity") not in ("HIGH", "CRITICAL") or vuln.get("PkgName", "").lower() not in wanted:
                continue
            where = vuln.get("PkgPath") or result.get("Target")
            key = (vuln["PkgName"], vuln.get("InstalledVersion"), result.get("Type"), where)
            if key in seen:
                continue
            seen.add(key)
            print("%-14s %-14s %-10s %-9s %s" % (vuln["PkgName"], vuln.get("InstalledVersion", ""),
                                                 result.get("Type", ""), result.get("Class", ""), where))
    if not seen:
        print("No HIGH or CRITICAL finding for those packages in %s." % name)


if __name__ == "__main__":
    main()
