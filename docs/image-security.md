# Image security

What was scanned, what the scan found, what was done about each group of findings, and the
reasons for the findings that remain. The record of how the work was done is in
`docs/build-process.md` (Part 2, Phase 6).

## What is scanned, and how

The scanner is Trivy 0.69.3, run in a container and pinned by digest in `versions.env`
(`TRIVY_IMAGE`). It is pinned by digest because Trivy releases 0.69.4 to 0.69.6 were published
with malicious code in March 2026 (GitHub security advisory GHSA-69fq-xp46-6x23); 0.69.3 is the
release before them, and a digest cannot move to a different image. Trivy reads the images
through the Docker socket and keeps its vulnerability database in the Docker volume
`hospital-iam-trivy-cache`.

```bash
bash scripts/scan_images.sh
```

The script scans the five images the cluster uses and writes `reports/trivy/summary.txt`: for each
image the HIGH and CRITICAL findings, split into those with a fixed version available and those
without. The per-image JSON reports are git-ignored. The first scan is kept as
`reports/trivy/summary-initial.txt` so that the effect of the fixes can be read from the two files.
A scan reports and does not fail: what to do about a finding is decided here.
`python3 scripts/trivy_where.py NAME PACKAGE ...` shows where in an image a scanned package was
found (a file path, or the language target when the report gives none).

## Results

Scans of 2026-12-15, 03:18 UTC (before) and 05:17 UTC (after). Counts are CRITICAL / HIGH; the
parentheses split the findings into those with a fixed version available and those with none.

| Image | Before | After | What changed |
|---|---|---|---|
| Keycloak `hospital-iam-keycloak:0.8.1` | 0 / 5 (4, 1) | unchanged | Nothing; the findings are in the official base image |
| Sample application `hospital-iam-app` (0.6.1, then 0.6.2) | 1 / 64 (18, 47) | 0 / 56 (9, 47) | Authlib upgraded to 1.9.1 (four findings, including the CRITICAL one); `pip` removed from the image (five findings from the copies of msgpack, urllib3 and setuptools that pip bundles) |
| nginx (1.30.6, then 1.30.7) | 5 / 28 (33, 0) | 0 / 14 (14, 0) | Updated to nginx 1.30.7 |
| PostgreSQL 17.12 | 2 / 102 (38, 66) | unchanged | Nothing; the findings are in the official image |
| Python base `python:3.13.18-slim` | 0 / 61 (14, 47) | unchanged | Not deployed on its own: it is the base of the application image and the image the log exporter runs |

## What was fixed

- **Authlib.** `scripts/trivy_where.py` located Authlib 1.6.12 in
  `usr/local/lib/python3.13/site-packages/authlib-1.6.12.dist-info`. Authlib 1.9.1 and urllib3
  2.8.0 are pinned in `app/requirements.txt`. Authlib 1.9.1 passed the single-sign-on tests with
  the real Keycloak and nginx before it was deployed (19 passed in a test outside the cluster, 20
  of 20 on the cluster).
- **Packages inside pip.** pip 26.2.2 carries its own copies of `msgpack` 1.1.2, `urllib3` 2.7.0
  and `setuptools` 70.3.0, and the scanner reports them as findings of the image. The
  application never calls pip, so `python -m pip uninstall -y pip` runs after the requirements
  are installed. The five findings were gone in the rescan, and the image holds no installer. The
  same copies remain in the unmodified Python base image.
- **nginx.** Version 1.30.7 (released 2026-11-18) fixes security flaws that 1.30.6 has, among them
  an HTTP/2 flow-control memory-corruption flaw (CVE-2026-123007). All five CRITICAL and fourteen
  of the HIGH findings went with it. The image is `nginx/nginx-unprivileged:1.30.7-alpine`,
  pinned by digest; the project publishes its unprivileged images under that name from 1.30.7 and
  under `nginxinc/nginx-unprivileged` before. The proxy still serves HTTP/2 (`curl --http2`
  returned `200 HTTP/2`).

## What remains, and why it was accepted

Each reason is a judgement about the role of a package in the image. The individual CVE entries
were not analysed one by one, and a finding is accepted only until the cause in the last column
changes.

| Image | Findings | Reason | Ends when |
|---|---|---|---|
| PostgreSQL | 2 CRITICAL: `libxml2` (no fixed Debian version) and the Go standard library v1.24.6 | `libxml2` serves PostgreSQL's XML functions, which Keycloak does not use, and only Keycloak and the backup Job can reach the database (NetworkPolicy). The Go standard library is inside `usr/local/bin/gosu` (confirmed by `trivy_where.py`), which the image's entrypoint uses to drop privileges when it starts as root; the pod starts as user 999 and never runs it | Debian ships a fixed `libxml2`; the official image rebuilds `gosu` with Go 1.24.13 or later |
| PostgreSQL | 102 HIGH (38 with a fix, 66 without), 26 of them the same Go library in `gosu`, the rest Debian packages | As above; the Debian utilities (`util-linux`, `login`, `mount`) are not reachable through the database port | The next official image |
| Keycloak | 5 HIGH: `guava`, `glibc` (three packages), OpenJDK with no fix | These are in the base image Keycloak publishes; a Keycloak patch release replaces them. Keycloak's own web port is reachable only through nginx | The next Keycloak patch release (see `docs/upgrade.md`) |
| nginx | 14 HIGH, all Alpine packages: `busybox`, `busybox-binsh`, `ssl_client`; `libcrypto3` and `libssl3` (CVE-2026-107494 and CVE-2026-124709); `libxml2` (seven findings) | The two OpenSSL findings concern OpenSSL's QUIC implementation, and the nginx configuration has no QUIC listener (only `listen 8080` and `listen 8443 ssl`). `libxml2` is used by nginx's XSLT module, which is not loaded; the configuration loads no modules. BusyBox is reachable only by someone who can already run commands in the pod, which runs as an unprivileged user with a read-only root filesystem and no capabilities. Fixed Alpine packages exist, and the image repository updates its Alpine base only with a new nginx release | The next nginx release |
| Application and Python base | 56 and 61 HIGH, of which 47 have no fixed version (`util-linux` libraries, `libacl1`, `libncursesw6`, among others) and 9 (application) or 14 (base) are fixed in newer Debian packages (`openssl`, `libzstd1`, `libc6`, and in the base image the packages bundled with pip) | The 47 have no fix to take. The OpenSSL findings concern QUIC, which Python's standard library does not implement. The remaining fixed ones are the base image's packages and are the Python project's to rebuild | The next `python:3.13-slim` rebuild, or a derived image with `apt-get upgrade` if a reachable finding appears |

Re-pulling the Python tag during the work gave a new digest and the same Debian package versions
(`libc6` `2.41-12+deb13u5`, `openssl` `3.5.9-1~deb13u1`, while fixed versions `deb13u6` and
`3.5.10-1~deb13u1` exist), so the fixed Debian packages are not in the official image yet.

## The rebuild policy

- **Scan on a schedule and after every change of an image,** with `scripts/scan_images.sh`. A scan
  describes one moment: new findings appear without any change to an image. A weekly scan is the
  proposal for this system; `verify_phase6.sh` fails if the scanner is not pinned by digest or no
  summary exists, and warns when a CRITICAL finding remains.
- **Pin by digest and move the pin on purpose.** `scripts/pin_image.sh VARIABLE repo:tag` records
  the digest the registry serves for a tag, and `scripts/sync_image_pins.py` copies the pins into
  the manifests and the application's Dockerfile (`--check` reports a difference). A tag that is
  rebuilt upstream changes nothing until someone runs the pin again.
- **Take upstream fixes on the same cadence.** When the official image is rebuilt with fixed
  packages, re-pin it, rebuild the images this repository owns (the application and Keycloak) on
  top, scan again, and deploy. The Keycloak procedure is in `docs/upgrade.md`.
- **A reachable HIGH or CRITICAL finding with a fix in a package the official image has not
  updated is handled with a derived image** that upgrades that package (`apt-get upgrade` on
  Debian, `apk upgrade` on Alpine) and is pinned and scanned like any other. No finding so far has
  needed it.
- **Take the scanner's own supply chain seriously.** The scanner is pinned by digest and moved
  only after reading its release notes and advisories.
- **Record each accepted finding** in the table above with its reason and the event that ends it.
  A CRITICAL finding without a recorded reason is a warning in `verify_phase6.sh`.

## Limitations

- Trivy reports known vulnerabilities in installed packages. It does not find flaws in the
  repository's own code or its configuration, and it says nothing about a flaw that has no
  published entry.
- The scan covers the images as built on the workstation. The nodes' operating system and
  Kubernetes itself were not scanned.
- Reachability is argued from the role of each package. It was not tested by attempting to use a
  finding.
