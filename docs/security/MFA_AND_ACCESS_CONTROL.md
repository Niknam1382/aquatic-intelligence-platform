# MFA and Access Control (A5)

**Status:** Implemented and tested. Staging/production force MFA. Real payment providers remain disabled by policy.

## Authentication boundary

- Customers authenticate through the email/password form; public catalog, cart, and customer order routes stay usable without staff MFA.
- Staff and superusers authenticate through the same identity model. In production and staging (`AIP_MFA_ENFORCED=True`), every protected administrative path under `/admin` and `/dashboard` requires a server-side MFA-verified session.
- `/admin/login/` and `/admin/logout/` stay reachable for the login/logout flow. All other `/admin` paths and privileged APIs are gated by `MFARequiredMiddleware`.
- The MFA state lives in the Django session database row (`_aip_mfa_user_id`, `_aip_mfa_verified_at`). Client fields or headers such as `is_mfa_verified` or `X-MFA-Verified` are ignored. Sessions are bound to the user primary key and expire after `AIP_MFA_SESSION_MAX_AGE_SECONDS` (default 12 hours).
- Production settings force `AIP_MFA_ENFORCED=True`. `config.settings.production` refuses to start without a valid Fernet `AIP_MFA_ENCRYPTION_KEY`. Development keeps `AIP_MFA_ENFORCED=False` so local staff workflows remain usable.

## TOTP design (ADR-007)

- Factor: RFC 6238 TOTP, SHA-1, 6 digits, 30-second step, ±1 step window. This is a local implementation; no paid MFA provider was added.
- Secret storage: 160-bit random Base32 secret encrypted at rest with `cryptography.fernet` using `AIP_MFA_ENCRYPTION_KEY`. Secrets are never logged and `MFADevice.__str__` does not expose them.
- Replay prevention: `last_used_step` is updated inside a row-locked transaction; any code at or below the last accepted step is rejected.
- Throttling: MFA failures use the existing login throttle with a per-user MFA key. Excess failures return a temporary block.
- Time assumptions: server clock must stay synchronized (NTP). A ±1 step window tolerates small clock drift.
- Enrollment: authenticated staff open `/fa/account/mfa/setup/` (or `/en/...`), scan the provisioning URI/secret, and confirm a valid code. Confirmation issues recovery codes once.
- Recovery: ten high-entropy one-time codes per user. Only PBKDF2 hashes are stored. Use consumes the code once and is audited. `/account/mfa/recovery-codes/` requires a verified MFA session and regenerates codes; regeneration deletes all old codes.
- Account enumeration: MFA views return generic errors and require an authenticated active staff session before enrollment or verification. Non-staff users receive 403.

## Superuser and break-glass policy (AUD-05)

- Superuser is not a capability bypass. All custom admin permission checks (`_cap`, audit, jobs, core, identity admin) now require the ordinary role capability even for `is_superuser=True`.
- A superuser without a role cannot mutate catalog/platform/audit data through admin capability checks. Break-glass administration requires assigning the audited `owner` role through the identity role service.
- The Django admin shell remains available to active staff accounts, but all sensitive model actions still need capabilities, and production admin access always requires MFA.
- Sensitive operations continue to write audit events through owning services.

## Operator actions and unknown payments

- Unknown payment attempts remain visibly `unknown`; no automatic mechanism invents provider evidence.
- `payments.services.resolve_attempt` requires a non-empty `evidence_ref` and `payments.reconcile`.
- `resolved_captured` additionally requires the elevated `payments.provider.manage` capability. `resolved_refunded` stays unavailable while ODD-03/ODD-04 are open.
- Actor, reason, evidence reference, timestamp, correlation and outcome are recorded in audit and reconciliation issue rows. Ambiguous cases stay blocked.

## Test evidence

- `tests/test_mfa.py`: encryption/redaction, correct/incorrect/expired/replayed TOTP, recovery single-use/regeneration, throttling, forged request/session persistence/logout, direct admin URL, non-staff denial, production-like customer routes.
- `tests/test_mfa_boundary.py`: unenrolled owner, production block when enforcement is disabled, E003 removal when enforced, production admin block/development usability.
- `tests/test_a5_hardening.py`: superuser without role denied capability, operations dashboard capability and safe output, production/staging fail-closed settings, Celery task policy.
- Full regression: 198 passed (0 failed, 0 skipped, 0 errors).

## Remaining access-control decisions

No additional paid MFA/SMS provider is selected. Step-up re-authentication for every individual sensitive admin action is not implemented beyond MFA session verification; the approved private-ledger Step 1 re-auth decision (ODD-27) remains tracked for that module.


## Browser acceptance evidence (A5, 2026-12-18)

`tools/mfa_browser_check.mjs` ran against an isolated database with `AIP_MFA_ENFORCED=true` and a local-only Fernet key. Result: passed, 18 workflow steps, 8 admin viewport checks (320/390/768/1440), no failures. Artifact: `docs/reports/artifacts/a5-acceptance/mfa-browser/results-mfa.json`.

Verified in a real browser: staff login redirects unenrolled owner to setup; direct `/admin/` redirected; invalid TOTP rejected (400); valid TOTP confirms enrollment and shows 10 recovery codes; owner reaches `/admin/` and `/operations/status/` (200, indicators present, no secret or recovery code exposed); new login requires verify and direct protected admin URL does not bypass; expired and replayed TOTP rejected; valid next-window TOTP verifies; recovery code accepted once and duplicate rejected; regeneration issues 10 new codes and invalidates old ones; unenrolled editor blocked from protected admin and gets 403 on dashboard; customer routes work while MFA setup/admin/operations return 403/redirect; anonymous dashboard 403; `/readyz` exposes safe indicators only; logout invalidates session. Secrets and recovery codes were never written to artifacts or logs.
