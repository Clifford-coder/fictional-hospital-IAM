# Mapping the design decisions to HIPAA Security Rule requirements

## Purpose and limits

This document connects each design decision in the hospital identity system (one identity per
person, role-based access, mandatory TOTP, password policy and lockout, session limits, offboarding,
audit logging, TLS, backups, break-glass access, and documentation kept in Git) to the provision of the
HIPAA Security Rule (45 CFR Part 164, Subpart C) that a hospital IT department would need to satisfy
with it. Every row points to evidence in this repository: a configuration value, a test result, a
runbook or a measurement.

What the document claims and does not claim:

- The system **supports** the provisions named below. It is one technical control. It is not "HIPAA
  compliant", and no software is. Compliance is a property of an organization.
- The project is fictional. No real patient or personal health data was used anywhere. The three
  sample applications show pages and hold no records, so what is shown is access to the *application*,
  not access to any particular patient's record.
- The numbers (timeouts, retention periods, thresholds) are the values this project chose and
  tested. The rule prescribes almost none of them, and a hospital's own risk analysis would set its own.
- This is a technical plan, not legal or compliance advice.

How to read the "Type" column: *Required* means the implementation specification (or standard) must be
implemented. *Addressable* does not mean optional: the entity implements it, implements an equivalent
alternative, or documents why neither is reasonable and appropriate (45 CFR 164.306(d)(3)). A *standard*
with no implementation specification listed is required as a whole.

## Regulatory status, checked on 15 and 16 December 2026

| Item | Status |
|---|---|
| Rule in force | The Security Rule as codified in 45 CFR 164.302 to 164.318. The provisions cited here were read in the eCFR editions that showed "up to date as of" 9 and 10 July 2026 (title last amended 2 July 2026) and, for the implementation specifications, in the Appendix A matrix to Subpart C. The CFR print of these sections shows their latest amendments in 2013 (78 FR 5693 and 5694 on 25 January 2013, and 78 FR 34266 on 7 June 2013) |
| Proposed rule | HHS published a notice of proposed rulemaking, "HIPAA Security Rule To Strengthen the Cybersecurity of Electronic Protected Health Information", on 6 January 2025 (90 FR 898, RIN 0945-AA22; comments closed 7 March 2025). It is **a proposal, not a requirement** |
| Where the proposal stands | In the Unified Agenda released in July 2026, HHS moved the rulemaking to its *long-term actions* list with a planned final action of July 2027, an estimate and not a deadline. A December 2026 outlook from the accounting and advisory firm Forvis Mazars still describes the proposal as pending with final action projected for July 2027. No final rule had been published when this document was last checked, on 16 December 2026. HHS states that the current Security Rule remains in effect while the rulemaking proceeds |
| A different final rule, in the Privacy Rule | HHS issued a final rule, "HIPAA Privacy Rule: Changes to Support Coordinated Care and Individual Engagement and Reduce Regulatory Burdens", on 16 November 2026 (published in the Federal Register on 19 November 2026). It concerns individuals' access to their records and disclosures for care coordination, not the Security Rule. Law-firm and trade summaries (Morgan Lewis, HFMA) report that HHS did not finalize the proposed exception to the minimum necessary standard for care-coordination disclosures, so the minimum necessary reference below is unchanged. The text of 164.514(d) in the final rule was not read for this document |
| Compliance date if finalized | The proposal would apply the standard compliance date of 180 days after the effective date, with the effective date 60 days after publication |

The sections below label every provision as **current requirement** (the table in the next section) or
**proposed** (the section "If the proposed rule is finalized"). Commentary that describes the proposal as law
is wrong: mandatory multi-factor authentication and mandatory encryption are proposals today.

The minimum-necessary provisions (45 CFR 164.502(b) and 164.514(d)) belong to the Privacy Rule, not the Security
Rule, and are cited only for the part that role-based access helps to carry out: 164.514(d)(2) asks the covered entity to identify
the persons or classes of persons in its workforce who need access to protected health information, the
categories to which each needs access, and to make reasonable efforts to limit access to that.

## The mapping

| # | Design decision | Provision (45 CFR 164) | Type | Evidence in this project | Gaps and limits |
|---|---|---|---|---|---|
| 1 | **One identity per person across all three systems.** One realm, `hospital`; self-registration is off (`registrationAllowed` false); every application signs in through it; a person has one account and one group | 312(a)(2)(i) unique user identification | Required | `keycloak/realm/hospital-realm.json`; `docs/role-matrix.md` ("How access is granted"); every event in `docs/audit-logging.md` carries the username and the client; `scripts/user_status.py`; `docs/runbooks/onboarding.md` (naming rule, one group) | Two non-person accounts exist and are named as such: the sealed `break-glass` account (row 10) and the `iam-automation` service-account client. The identity system names who signed in to which application; it does not record which patient's record a user opened, which only an application that holds records can do |
| 2 | **Roles come from groups only; a role matrix of six roles by thirteen pages**, enforced by the applications and tested | 312(a)(1) access control (standard); 308(a)(4)(i) information access management (standard), (ii)(B) access authorization and (ii)(C) access establishment and modification; 514(d)(2) minimum necessary (Privacy Rule) | 308(a)(4)(ii)(B) and (C) are addressable | `docs/role-matrix.md`: 78 cells with a reason each (28 allowed, 50 denied); `python3 scripts/test_sso.py grid` ended `20 passed, 0 failed` on the cluster over HTTPS; `scripts/access_review.py` reports a role assigned directly to a user; approvers by group in `docs/runbooks/onboarding.md`; quarterly confirmation in `docs/runbooks/access-review.md` | The granularity is the department and the page. Limiting access to the categories of information a person needs (the record level of 514(d)(2)(i)(B)) is the application's job. The roles are the project's own and were not derived from a hospital's job analysis |
| 3 | **TOTP at every sign-in**, with no way round it: the realm's browser flow is `browser-mandatory-otp`, the authenticator is enrolled at the first sign-in, and the administrators of the identity system use it too | 312(d) person or entity authentication (standard) | Required (standard) | `hospital-realm.json` (`browserFlow` `browser-mandatory-otp`; OTP policy: TOTP, 6 digits, 30 s, a code accepted once); `docs/testing-guide.md` test 7 (a user whose authenticator is deleted is sent back to enrolment, and a password alone does not sign in); the restore drill showed enrolments surviving a restore; `docs/runbooks/mfa-reset.md` (identity check first); `python3 scripts/admin_setup.py status` | The current rule does not name multi-factor authentication; it requires verifying that a person is who they claim to be, and TOTP is how this project does it. A TOTP code can be phished and is based on SHA-1 for the widest app support; phishing-resistant authenticators (WebAuthn) are not used. The reset is a human procedure, rehearsed once without a real second person. The automation client signs in with a secret, not a second factor |
| 4 | **Length-based password policy and lockout**: length 14, not the username or email, history 5, a blocklist, no composition rules and no scheduled expiry; temporary lockout after 5 failures (wait from 1 to 15 minutes) | 308(a)(5)(ii)(D) password management; 308(a)(5)(ii)(C) log-in monitoring (both under the security awareness and training standard) | Addressable | `hospital-realm.json` (`passwordPolicy`, `failureFactor` 5, `maxFailureWaitSeconds` 900); `docs/testing-guide.md` tests 5 and 6; `docs/build-process.md` (password policy decisions; the blocklist of Phase 6); failed sign-ins are `LOGIN_ERROR` events, counted by `python3 scripts/routine_checks.py daily` (it reported 6 in 24 hours on the cluster, by reason); `docs/runbooks/routine-checks.md`. The rationale is NIST SP 800-63B: length and screening against known-bad passwords over composition rules and rotation | Nothing alerts on a burst of failures; a person reads the daily check. The 14 characters are one factor of two. NIST SP 800-63B Revision 4 (2025) requires 15 where a password is the only authenticator and sets a lower minimum where it is one of two factors. Temporary lockout lets an attacker delay a known user but not lock the account out permanently |
| 5 | **Idle timeout and short tokens**: SSO session idle 15 minutes, maximum 12 hours, access tokens 5 minutes; no offline tokens for any application | 312(a)(2)(iii) automatic logoff | Addressable | `hospital-realm.json` (`ssoSessionIdleTimeout` 900, `ssoSessionMaxLifespan` 43200, `accessTokenLifespan` 300); `offline_access` removed from the applications' scopes and checked (`docs/build-process.md`, Phase 6, decision 8); the measured application-session window of row 6 | A session in an application ends when its token expires, up to 5 minutes after Keycloak ends the sign-in, so logoff is not instant. Twelve hours is long for a shared workstation. The applications' own idle behaviour was not measured separately; only the revocation window was |
| 6 | **Termination in one place**: disable the account, end all sessions, remove the group, replace the password; the window afterwards is measured and a lever shortens it | 308(a)(3)(ii)(C) termination procedures | Addressable | `docs/runbooks/offboarding.md`; measured on the cluster: the EHR served a disabled, signed-out user at 297 s and refused at 302 s (the 300 s token lifespan), and at 296 s and 301 s on the cluster rebuilt in Phase 8 (`python3 scripts/test_sso.py revocation`, `4 passed, 0 failed`); restarting the application removed access in 4 s (2 s on repeat; the Phase 8 test, which counts from the disable and includes the restart, reported 13 s); the scheduled offboarding took 8 min 11 s and the urgent path 6 min 13 s; the refused sign-in is a `LOGIN_ERROR` with `user_disabled`; `python3 scripts/audit_query.py who-disabled USER` names the administrator; quarterly review of disabled accounts in `docs/runbooks/access-review.md` | Up to 5 minutes of access after a disable unless the application is restarted. Offboarding starts when a person tells IT; there is no feed from a human resources system. A disabled account is kept 365 days so that audit records still name it |
| 7 | **Audit controls and their review**: sign-in and administrator events recorded, written as JSON, exported hourly to an archive, kept 90 days (sign-in), 365 days (administrator) and six years (archive); a daily and weekly review | 312(b) audit controls (standard); 308(a)(1)(ii)(D) information system activity review | Required (both) | `docs/audit-logging.md` (what is recorded, retention and the reason for each period, no secrets in the logs); `python3 scripts/test_audit.py` (five audited actions found in the logs); `bash scripts/check_logs_clean.sh` (no password, token or secret in any container log); `scripts/audit_query.py`; `docs/runbooks/routine-checks.md` (daily skim of administrator events by actor, weekly read by a person not named in them); `docs/runbooks/access-review.md` | Nothing raises an alarm: a person runs the checks, and a day not run is a day not reviewed. The archive is on the same node as the database. The retention periods are proposals, because HIPAA sets none for audit logs (164.316(b)(2) sets six years for documentation and the same period is applied by analogy). These events are about identity, not about the use of records |
| 8 | **TLS at the edge**: nginx terminates TLS 1.2 and 1.3 with a certificate from a local authority; HSTS; one public name per audience; the administration console only from an allow-listed address | 312(e)(1) transmission security (standard); (e)(2)(i) integrity controls and (e)(2)(ii) encryption | Addressable (the two specifications) | `k8s/base/nginx.yaml` (`ssl_protocols TLSv1.2 TLSv1.3`, `Strict-Transport-Security`, the allow list); `k8s/base/pki.yaml` (certificates `hospital-ca` and `hospital-tls`, with automatic renewal); `docs/testing-guide.md` (HTTPS checks with `curl --cacert` and `openssl s_client`); `docs/runbooks/routine-checks.md` (weekly certificate expiry); `scripts/test_isolation.sh` (an address outside the allow-list is refused with HTTP 403, and nginx writes each refusal to its error log) | **Plain HTTP inside the cluster**: nginx to Keycloak and to the application, and Keycloak to PostgreSQL (the JDBC address has no TLS). NetworkPolicies decide who can reach whom (default deny, proven by negative tests in `scripts/test_isolation.sh`) but do not encrypt. The authority is a local one, trusted only on the workstation. Mutual TLS between pods is listed as production work |
| 9 | **Encrypted nightly backups and a restore drill**: a dump every night, encrypted to a public key whose private half stays off the cluster; restored and checked with enrolments intact | 308(a)(7)(ii)(A) data backup plan and (B) disaster recovery plan (required); (D) testing and revision procedures (addressable); (C) emergency mode operation plan (required) | A and B and C required; D addressable | `docs/backup-restore.md` (schedule, encryption, restore, recovery point and time); `python3 scripts/test_restore.py` (a user and a TOTP enrolment made before the backup survive; a user created after the backup does not); measured restore times (Keycloak out of service) of 21 s with `--rebuild-volume` and 10 s in the default mode on a database of 11 users, and 42 s with `--rebuild-volume` on the cluster rebuilt in Phase 8 (14 user rows), recovery point up to 24 hours; `python3 scripts/routine_checks.py daily` fails when the newest backup is older than 36 hours; `docs/runbooks/break-glass.md` (the order of recovery when the identity system is down and the downtime decision) | The times are for a database of 11 users and leave out the time to notice and decide. The backups are on the node and, once fetched, on one workstation: there is no off-site copy. On a cluster that runs on a workstation, a night is skipped when the machine is asleep beyond the 12-hour start window; this happened in Phase 7 and the daily check found it. The emergency mode operation plan is the downtime procedure in the runbook; a hospital's would be wider |
| 10 | **A sealed break-glass administrator** that is used only when no named administrator can sign in, with a witness, a ticket, detection and rotation afterwards | 312(a)(2)(ii) emergency access procedure | Required | `docs/runbooks/break-glass.md`; `python3 scripts/admin_setup.py drill-break-glass` (the account signs in and out); rehearsed on the cluster in 15 min 26 s including rotation; `python3 scripts/audit_query.py breakglass` lists every use; the daily check fails while there has been a sign-in in the last 24 hours | The procedure gives emergency access to the *identity system*. Emergency access to patient information in the electronic health record (clinical break-the-glass) is the record system's. The sealed printed copy is a statement in the runbook that nothing verifies. There is no alert on a use |
| 11 | **Documentation kept in Git and tagged**: every configuration, script, runbook and decision is in the repository with its history | 316(a) policies and procedures; 316(b)(1) documentation; 316(b)(2)(i) retention of six years, (ii) availability, (iii) updates | Required | Git history and the tags `part1-complete` and `part2-complete`; `docs/build-process.md` (every decision and test); `docs/runbooks/` with rehearsal records; `docs/role-matrix.md`; this document | A Git repository is not a records-retention system: keeping it, and the tickets that the runbooks create, for six years is an organizational duty. Policies, as opposed to technical procedures, are not written here |

## Evidence from the cluster rebuilt in Phase 8

The system was deleted and rebuilt from a clean checkout on 16 December 2026 (`docs/build-process.md`, Part 2,
Phase 8), and the checks that the rows above cite were run again on the rebuilt cluster:

| Check | Result on the rebuilt cluster | Rows |
|---|---|---|
| `python3 scripts/test_sso.py grid` | `20 passed, 0 failed` (six roles, thirteen pages, over HTTPS) | 1, 2, 3 |
| `python3 scripts/test_sso.py admin` | `6 passed, 0 failed` (the administration console only on its own name) | 8 |
| `python3 scripts/test_sso.py revocation` | `4 passed, 0 failed`; access refused 301 s after the disable, 13 s with the application restart | 5, 6 |
| `bash scripts/test_isolation.sh` | `16 passed, 0 failed` | 8 |
| `bash scripts/test_rbac.sh` | every answer matches the expectation (49 cases) | 2 |
| `python3 scripts/test_audit.py` | `15 passed, 0 failed` | 1, 7 |
| `bash scripts/check_logs_clean.sh` | `11 passed, 0 failed`; none of the nine secret values of `.env` in any log | 7 |
| `python3 scripts/admin_setup.py status` | two named administrators with an authenticator, break-glass account present, bootstrap administrator refused (HTTP 400) | 3, 10 |
| Restore drill (`restore_db.sh --rebuild-volume`) | out of service 42 s; the authenticator enrolment survived; the user created after the backup was gone | 3, 9 |
| `bash scripts/verify_phase2.sh` to `verify_phase7.sh` | `0 failure(s)`; the two warnings are the accepted PostgreSQL findings and the break-glass drill | all |

## What this project does not cover

Keycloak and its operating procedures address part of the technical and administrative safeguards. The
following are required of a hospital and are outside this project:

- **Risk analysis and risk management** (164.308(a)(1)(ii)(A) and (B), both required), the sanction
  policy, an assigned security official (164.308(a)(2)), and the evaluation of the whole program
  (164.308(a)(8)). The thresholds in this project are not the output of a risk analysis.
- **Security awareness and training** (164.308(a)(5)(i)) and **security incident procedures**, including
  response and reporting (164.308(a)(6), required). The runbooks give an administrator the technical steps;
  they are not an incident response plan or a breach notification procedure.
- **Business associate agreements** (164.308(b) and 164.314).
- **Physical safeguards** (164.310): facility access, workstation security, device and media controls.
  The workstation that holds the backups and the break-glass file is a laptop.
- **Encryption of the database volume at rest** (164.312(a)(2)(iv), addressable). The backups are
  encrypted; the PostgreSQL data directory on the node is not. Kubernetes Secrets are encoded, not
  encrypted, and etcd encryption is not enabled.
- **Integrity controls** for stored information (164.312(c)), the **protection of the applications' own
  data**, and an audit trail of who viewed which record. The sample applications hold none.
- **The Privacy Rule** beyond the minimum-necessary reference above, and any state law.
- **High availability.** One Keycloak replica and one PostgreSQL pod; a node failure is an outage until a
  restore.

## If the proposed rule is finalized

The proposal (90 FR 898 and the HHS fact sheet on it) is described below only as it was proposed on
6 January 2025. A final text may differ.

| Proposed change | What this project has | What it would still need |
|---|---|---|
| Remove the distinction between required and addressable specifications, with limited exceptions | The addressable items above are all implemented or have a stated gap | Every gap above that rests on "addressable" (plain HTTP inside the cluster, the unencrypted database volume, no alert on log-in monitoring) would have to be closed or fall under a documented exception |
| Require multi-factor authentication, with limited exceptions | TOTP for every user and every named administrator, with no bypass; a tested reset procedure | A decision for the non-person accounts (the automation client's secret, the sealed break-glass account); the exceptions and compensating controls written down; phishing-resistant authenticators would be an improvement, not a proposed requirement |
| Require encryption of ePHI at rest and in transit, with limited exceptions | TLS at the proxy; encrypted backups | TLS or mutual TLS between nginx, Keycloak, the applications and PostgreSQL; an encrypted database volume; encryption of Secrets in etcd |
| Require network segmentation | A namespace under the `restricted` Pod Security level, default-deny NetworkPolicies and negative tests that show which paths exist | Segmentation of the hospital network around the system, which is outside a single cluster |
| Require a technology asset inventory and a network map, reviewed at least every 12 months | Pinned versions and digests in `versions.env`, the manifests, and the image scan | A formal inventory of every asset and a map of the movement of ePHI, with a yearly review |
| Written procedures to restore relevant systems and data within 72 hours | A rehearsed restore of 21 s, 10 s and 42 s of outage on small databases, with the recovery point stated | A documented plan for the whole environment, tested with realistic data volumes and including the time to notice and decide |
| A compliance audit at least every 12 months; vulnerability scanning at least every 6 months; penetration testing at least every 12 months | A quarterly access review; an image scan whose age is a weekly check | A yearly audit against the written requirements, a scan of the running systems as well as the images, and a penetration test |
| Written documentation of all policies, procedures, plans and analyses | The runbooks, the build record and this mapping | Policies and the analyses listed in the section above |
| Notification of certain other regulated entities within 24 hours when a workforce member's access is changed or ended | Offboarding and role change are timed and recorded | A step in the offboarding runbook that notifies the entities concerned |

## Sources

Read for this document on 15 and 16 December 2026:

- eCFR, 45 CFR Part 164, Subpart C: sections 164.306, 164.308, 164.312, 164.316 and the Appendix A matrix;
  and 45 CFR 164.514(d), 164.502(b), at https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164
- Federal Register, "HIPAA Security Rule To Strengthen the Cybersecurity of Electronic Protected Health
  Information", 90 FR 898 (6 January 2025), document 2024-30983, at
  https://www.federalregister.gov/documents/2025/01/06/2024-30983/
- HHS Office for Civil Rights, "HIPAA Security Rule Notice of Proposed Rulemaking to Strengthen
  Cybersecurity for Electronic Protected Health Information: Fact Sheet", at
  https://www.hhs.gov/hipaa/for-professionals/security/hipaa-security-rule-nprm/factsheet/
- HHS, "Minimum Necessary Requirement", at
  https://www.hhs.gov/hipaa/for-professionals/privacy/guidance/minimum-necessary-requirement
- The Unified Agenda entry for RIN 0945-AA22 at https://www.reginfo.gov, as reported in July 2026 by
  law-firm summaries (Davis Wright Tremaine, Clark Hill, Alston & Bird, Troutman Pepper) that placed the
  rulemaking on the long-term actions list with a July 2027 target
- HHS, "2026 Privacy Final Rule" and its press release of 16 November 2026, at
  https://www.hhs.gov/hipaa/for-professionals/privacy/2026-privacy-final-rule/; and the Morgan Lewis LawFlash of
  20 November 2026 and the HFMA summary of the same rule, for the treatment of the minimum necessary standard
- Forvis Mazars, "HIPAA in 2027" outlook (December 2026), for the status of the Security Rule proposal
- NIST SP 800-63B (Revision 4, 2025), Digital Identity Guidelines: Authentication and Authenticator
  Management; NIST SP 800-66 Revision 2, Implementing the HIPAA Security Rule
