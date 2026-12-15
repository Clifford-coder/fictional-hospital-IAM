#!/usr/bin/env python3
"""How the repository's scripts sign in to the Keycloak admin API.

Part 2, Phase 6 replaced the bootstrap administrator (a full administrator whose password sat
in .env) with a service-account client, iam-automation, whose roles are limited to the hospital
realm. The scripts choose the credential from the environment:

    KC_AUTOMATION_CLIENT_SECRET set      client credentials  (client id KC_AUTOMATION_CLIENT_ID,
                                         default iam-automation); the normal case after Phase 6
    KC_BOOTSTRAP_ADMIN_USERNAME and      password grant of the bootstrap administrator; used only
    KC_BOOTSTRAP_ADMIN_PASSWORD set      until Phase 6 has retired that account (and by
                                         scripts/admin_setup.py, which creates the replacements)

Used as a module:
    import kc_auth
    form = kc_auth.token_form()          # a dict for POST /realms/master/protocol/openid-connect/token
Used from a shell (prints the access token and nothing else):
    python3 scripts/kc_auth.py token http://localhost:8080

Standard library only; works with the macOS system Python 3.9.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

TOKEN_PATH = "/realms/master/protocol/openid-connect/token"


def mode():
    """'automation', 'bootstrap' or None, from the environment."""
    if os.environ.get("KC_AUTOMATION_CLIENT_SECRET"):
        return "automation"
    if os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME") and os.environ.get("KC_BOOTSTRAP_ADMIN_PASSWORD"):
        return "bootstrap"
    return None


def token_form(force=None):
    """The form for the token request, or None when no credential is in the environment.
    force='bootstrap' insists on the bootstrap administrator (admin_setup.py uses this)."""
    which = force or mode()
    if which == "automation":
        return {"grant_type": "client_credentials",
                "client_id": os.environ.get("KC_AUTOMATION_CLIENT_ID", "iam-automation"),
                "client_secret": os.environ["KC_AUTOMATION_CLIENT_SECRET"]}
    if which == "bootstrap":
        user = os.environ.get("KC_BOOTSTRAP_ADMIN_USERNAME")
        password = os.environ.get("KC_BOOTSTRAP_ADMIN_PASSWORD")
        if not user or not password:
            return None
        return {"grant_type": "password", "client_id": "admin-cli", "username": user, "password": password}
    return None


def describe():
    which = mode()
    if which == "automation":
        return "the automation client %s" % os.environ.get("KC_AUTOMATION_CLIENT_ID", "iam-automation")
    if which == "bootstrap":
        return "the bootstrap administrator"
    return "no credential"


MISSING = ("No admin credential in the environment. Load it first:  . scripts/k8s_env.sh\n"
           "(.env needs KC_AUTOMATION_CLIENT_SECRET, or, before Phase 6 step 6, the bootstrap "
           "administrator's KC_BOOTSTRAP_ADMIN_USERNAME and KC_BOOTSTRAP_ADMIN_PASSWORD.)")


def fetch_token(base_url, force=None, timeout=30):
    """Request a token from base_url (for example http://localhost:8080). Returns the access
    token string, or exits with a message that never contains a secret."""
    form = token_form(force)
    if form is None:
        sys.exit(MISSING)
    req = urllib.request.Request(base_url.rstrip("/") + TOKEN_PATH, data=urllib.parse.urlencode(form).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read())["access_token"]
    except urllib.error.HTTPError as err:
        detail = ""
        try:
            detail = json.loads(err.read().decode()).get("error_description", "")
        except (ValueError, AttributeError):
            pass
        sys.exit("Keycloak refused the sign-in of %s (HTTP %s%s)." % (describe(), err.code, ": " + detail if detail else ""))
    except urllib.error.URLError as err:
        sys.exit("Could not reach Keycloak at %s (%s). Is the port-forward running?" % (base_url, err.reason))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "token":
        print(fetch_token(sys.argv[2]))
    else:
        sys.exit(__doc__)
