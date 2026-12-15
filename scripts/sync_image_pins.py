#!/usr/bin/env python3
"""Part 2, Phase 6: copy the image pins of versions.env into the manifests and the app Dockerfile.

versions.env holds one pinned reference for each third-party image (NGINX_IMAGE, POSTGRES_IMAGE,
PYTHON_IMAGE). The manifests and app/Dockerfile cannot read that file, so each carries a copy of the
same reference. This script rewrites every copy to match, so a changed pin
(bash scripts/pin_image.sh VARIABLE repository:tag) reaches every place that uses it in one step.

    python3 scripts/sync_image_pins.py            rewrite the copies that differ and say which
    python3 scripts/sync_image_pins.py --check    change nothing; exit 1 if any copy differs

The copies it maintains:
    k8s/base/*.yaml    lines   image: <repository>:<tag>@sha256:<digest>
    app/Dockerfile     lines   FROM <repository>:<tag>@sha256:<digest>
The KEYCLOAK_IMAGE copy in keycloak/Dockerfile is kept by scripts/set_keycloak_version.sh.
Standard library only; works with the macOS system Python 3.9.
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Each pin and the repository names a reference to it may carry. NGINX publishes its unprivileged images
# as nginx/nginx-unprivileged from 1.30.7 on; releases up to 1.30.6 are only under the older nginxinc/ name.
# The first name is the current one; a copy under another name is rewritten to the pinned reference.
PINS = {
    "NGINX_IMAGE": ("nginx/nginx-unprivileged", "nginxinc/nginx-unprivileged"),
    "POSTGRES_IMAGE": ("postgres",),
    "PYTHON_IMAGE": ("python",),
}
REF = re.compile(r"^[a-z0-9./_-]+:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}$")


def read_pins():
    values = {}
    with open(os.path.join(ROOT, "versions.env")) as handle:
        for line in handle:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key] = value
    out = {}
    for var, repos in PINS.items():
        value = values.get(var, "")
        if not REF.match(value) or not value.startswith(tuple(r + ":" for r in repos)):
            sys.exit("versions.env: %s must be %s:<tag>@sha256:<64 hex>; it is %r" % (var, " or ".join(repos), value))
        for repo in repos:
            out[repo] = value
    return out


def targets():
    paths = sorted(glob.glob(os.path.join(ROOT, "k8s", "base", "*.yaml")))
    paths.append(os.path.join(ROOT, "app", "Dockerfile"))
    return paths


def main():
    check = "--check" in sys.argv[1:]
    pins = read_pins()
    pattern = re.compile(r"(?m)^(\s*image:\s*|FROM\s+)(%s):[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}(?=\s*(?:AS\s+\S+)?\s*$)"
                         % "|".join(re.escape(r) for r in pins))
    differs = 0
    for path in targets():
        with open(path) as handle:
            text = handle.read()
        count = [0]

        def swap(match):
            new = match.group(1) + pins[match.group(2)]
            if new != match.group(0):
                count[0] += 1
            return new

        new_text = pattern.sub(swap, text)
        rel = os.path.relpath(path, ROOT)
        if count[0]:
            differs += count[0]
            print("%s  %s: %d reference(s) %s" % ("DIFF" if check else "SET ", rel, count[0],
                                                  "differ from versions.env" if check else "rewritten"))
            if not check:
                with open(path, "w") as handle:
                    handle.write(new_text)
    if differs == 0:
        print("OK   every image reference in k8s/base and app/Dockerfile matches versions.env")
    sys.exit(1 if (check and differs) else 0)


if __name__ == "__main__":
    main()
