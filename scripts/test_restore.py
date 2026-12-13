#!/usr/bin/env python3
"""Part 2, Phase 5: the restore drill, checked the way a user would notice it.

The drill proves that a restored backup still contains what matters most for an identity
system: an existing authenticator (TOTP) enrollment, and the realm's signing keys. It runs in
three steps around the backup and the restore:

    prepare       create the test user zz.drill.nurse, sign in as that user over HTTPS (password,
                  authenticator enrollment, forced password change), then sign in a second time
                  with only the password and an authenticator code. Records the user's secret
                  and the realm's signing key ids in backups/restore-drill-state.json (mode 600).
    after-backup  create a second user, zz.drill.postbackup. Run it AFTER the backup is taken.
                  This user is the data the restore is expected to lose.
    verify        run it after the restore. Checks that
                    - the administrator can still sign in and use the admin API
                    - zz.drill.nurse signs in with the existing authenticator and is asked for
                      neither enrollment nor a password change (login, otp, application)
                    - zz.drill.postbackup does not exist (it was created after the backup, so
                      a restore removes it; after an upgrade it is still absent)
                    - the realm's signing key ids are the ones recorded before the backup
                    - the master realm still sends its pages to the admin host name
    cleanup       delete both test users and the state file.

Run from the repository root with the environment loaded (. scripts/k8s_env.sh):
    python3 scripts/test_restore.py prepare
    python3 scripts/test_restore.py after-backup
    python3 scripts/test_restore.py verify
    python3 scripts/test_restore.py cleanup
Environment: the same as scripts/test_sso.py (CA_FILE, APPS_URL, KEYCLOAK_ADMIN_URL, ...).
Standard library only; works with the macOS system Python 3.9.
"""
import json
import os
import sys

import test_sso as t

STATE = os.environ.get("DRILL_STATE", "backups/restore-drill-state.json")
CERTS = t.PUBLIC_URL + "/realms/%s/protocol/openid-connect/certs" % t.REALM
USER = "zz.drill.nurse"
LATE = "zz.drill.postbackup"


def key_ids():
    page = t.NoProxyOpener().request(CERTS)
    try:
        return sorted(k["kid"] for k in json.loads(page.body)["keys"])
    except (ValueError, KeyError):
        return []


def save(person, user_id, kids):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    fd = os.open(STATE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"username": person.username, "password": person.password, "secret": person.secret,
                   "last_counter": person.last_counter, "user_id": user_id, "kids": kids}, f)


def load():
    if not os.path.exists(STATE):
        sys.exit("%s not found. Run 'prepare' first." % STATE)
    with open(STATE) as f:
        data = json.load(f)
    person = t.Person(data["username"])
    person.password, person.secret, person.last_counter = data["password"], data["secret"], data["last_counter"]
    return person, data


def prepare(admin):
    t.remove_leftovers(admin, "zz.drill.")
    person = t.Person(USER)
    uid = admin.create_user(person, "nurse")
    log = []
    page = t.sign_in(t.NoProxyOpener(), t.APPS_URL + "/ehr/", person, log)
    if t.classify(page) != "app-home" or log != ["login", "totp-setup", "update-password", "app-home"]:
        t.bad("first sign-in of %s did not complete as expected (saw %s)" % (USER, ",".join(log)))
        return
    t.ok("%s signed in for the first time: password, authenticator enrollment, forced password change" % USER)
    log = []
    page = t.sign_in(t.NoProxyOpener(), t.APPS_URL + "/ehr/", person, log)
    if t.classify(page) == "app-home" and log == ["login", "otp", "app-home"]:
        t.ok("second sign-in needs only the password and an authenticator code")
    else:
        t.bad("second sign-in was not login, otp, application (saw %s)" % ",".join(log))
        return
    kids = key_ids()
    if kids:
        t.ok("recorded %d realm signing key id(s)" % len(kids))
    else:
        t.bad("could not read the realm's signing keys from %s" % CERTS)
        return
    save(person, uid, kids)
    t.info("state saved to %s (mode 600); take the backup now, then run: after-backup" % STATE)


def after_backup(admin):
    load()
    t.remove_leftovers(admin, LATE)
    person = t.Person(LATE)
    admin.create_user(person, "nurse")
    t.ok("%s created (it exists only after the backup)" % LATE)


def verify(admin):
    person, data = load()
    # 1. the administrator
    status, body = admin.call("GET", "/admin/realms/%s" % t.REALM)
    if status == 200:
        t.ok("the administrator signed in and the admin API answers")
    else:
        t.bad("the admin API answered HTTP %s" % status)
        return
    # 2. the existing authenticator
    if not admin.find_user(USER):
        t.bad("%s does not exist after the restore" % USER)
        return
    log = []
    page = t.sign_in(t.NoProxyOpener(), t.APPS_URL + "/ehr/", person, log)
    if t.classify(page) == "app-home" and log == ["login", "otp", "app-home"]:
        t.ok("%s signed in with the existing authenticator and was not asked to enroll again or change the password" % USER)
    else:
        t.bad("%s: expected login, otp, application; saw %s (final page %s, HTTP %s)"
              % (USER, ",".join(log), page.url.split("?")[0], page.status))
    # 3. the data written after the backup is gone
    if admin.find_user(LATE) is None:
        t.ok("%s does not exist (it was created after the backup, so the restore removed it)" % LATE)
    else:
        t.bad("%s exists: it was created after the backup, so the database was not restored from that backup" % LATE)
    # 4. signing keys
    kids = key_ids()
    if kids and kids == data["kids"]:
        t.ok("the realm signing keys are the same as before the backup (%d key id(s))" % len(kids))
    else:
        t.bad("the realm signing keys differ from those recorded before the backup")
    # 5. master realm host name
    status, master = admin.call("GET", "/admin/realms/master")
    front = (master.get("attributes") or {}).get("frontendUrl") if status == 200 and isinstance(master, dict) else None
    want = os.environ.get("ADMIN_FRONTEND_URL", "https://iam-admin.hospital.test")
    if front == want:
        t.ok("the master realm's Frontend URL is still %s" % want)
    else:
        t.bad("the master realm's Frontend URL is %r, expected %s: run scripts/set_admin_frontend_url.py" % (front, want))


def cleanup(admin):
    t.remove_leftovers(admin, "zz.drill.")
    if os.path.exists(STATE):
        os.remove(STATE)
    t.info("drill users and state file removed")


def main():
    commands = {"prepare": prepare, "after-backup": after_backup, "verify": verify, "cleanup": cleanup}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    if not os.path.exists(t.CA_FILE):
        sys.exit("%s not found. Run from the repository root; the file is the local CA exported in Phase 2." % t.CA_FILE)
    forward = None
    base = os.environ.get("KEYCLOAK_ADMIN_URL")
    if not base:
        forward = t.PortForward()
        base = forward.url
    try:
        admin = t.Admin(base)
        admin._token()
        commands[sys.argv[1]](admin)
    finally:
        if forward:
            forward.close()
    print("\n%d passed, %d failed." % (t.PASS, t.FAILS))
    sys.exit(1 if t.FAILS else 0)


if __name__ == "__main__":
    main()
