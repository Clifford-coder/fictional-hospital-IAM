#!/usr/bin/env python3
"""Point the master realm at the admin host name (Part 2, Phase 4).

Keycloak creates the master realm itself on first start, so it is not part of the realm file
that is imported at start. By default the master realm's sign-in pages post their forms to the
public host name (KC_HOSTNAME). The nginx proxy answers the public name with 404 for
/realms/master and /admin/, so an administrator signing in at https://iam-admin.hospital.test
would be sent to a page that does not exist. Setting the master realm's "Frontend URL" to the
admin name makes every master-realm page and token use that name instead.

Idempotent: it changes nothing if the setting is already correct. The value is stored in the
database, so a restored backup carries it.

Usage (from the repository root, with a port-forward to Keycloak running):
    . scripts/k8s_env.sh
    KEYCLOAK_URL=http://localhost:18080 python3 scripts/set_admin_frontend_url.py
    python3 scripts/set_admin_frontend_url.py --check      # report only, change nothing

Environment:
    KC_BOOTSTRAP_ADMIN_USERNAME, KC_BOOTSTRAP_ADMIN_PASSWORD   admin sign-in
    KEYCLOAK_URL     default http://localhost:8080
    ADMIN_FRONTEND_URL   default https://iam-admin.hospital.test
Standard library only.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

KC = os.environ.get("KEYCLOAK_URL", "http://localhost:8080").rstrip("/")
TARGET = os.environ.get("ADMIN_FRONTEND_URL", "https://iam-admin.hospital.test").rstrip("/")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, token=None, data=None, form=None):
    headers = {}
    body = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(KC + path, data=body, headers=headers, method=method)
    try:
        with OPENER.open(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", "replace")
    except urllib.error.URLError as err:
        sys.exit("Could not reach Keycloak at %s (%s). Is the port-forward running?" % (KC, err.reason))


def main():
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "--check"):
        sys.exit(__doc__)
    check_only = len(sys.argv) == 2
    user = os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME")
    password = os.environ.get("KC_BOOTSTRAP_ADMIN_PASSWORD")
    if not user or not password:
        sys.exit("Load the environment first:  . scripts/k8s_env.sh")
    status, body = call("POST", "/realms/master/protocol/openid-connect/token", form={
        "client_id": "admin-cli", "grant_type": "password", "username": user, "password": password})
    if status != 200:
        sys.exit("Keycloak refused the admin sign-in (HTTP %s)." % status)
    token = body["access_token"]
    status, realm = call("GET", "/admin/realms/master", token)
    if status != 200:
        sys.exit("Could not read the master realm (HTTP %s)." % status)
    current = (realm.get("attributes") or {}).get("frontendUrl", "")
    print("master realm Frontend URL: %s" % (current or "(not set)"))
    if current == TARGET:
        print("Already set to %s; nothing to change." % TARGET)
        return
    if check_only:
        print("Expected %s." % TARGET)
        sys.exit(1)
    realm.setdefault("attributes", {})["frontendUrl"] = TARGET
    status, body = call("PUT", "/admin/realms/master", token, data=realm)
    if status != 204:
        sys.exit("Could not update the master realm (HTTP %s): %s" % (status, body))
    print("Set the master realm Frontend URL to %s." % TARGET)


if __name__ == "__main__":
    main()
