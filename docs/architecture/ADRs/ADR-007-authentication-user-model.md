# ADR-007 — Authentication and user model strategy

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

Purchases require registration. The system has customers, staff with layered roles, and one owner with access to the private ledger. Authentication options include email/password, phone OTP, and possibly social login. SMS provider is open (ODD-05).

## Decision

- Use a **custom user model** in `identity` from the first migration: `User` with email as the login identifier (`USERNAME_FIELD = "email"`), optional phone number, `is_staff`, and account status. Create it in Mission A1 before any other model, because Django cannot change the user model easily later.
- Customers authenticate with email and password. Phone number is a profile field. Phone OTP login may be added later behind the `NotificationChannel` interface once ODD-05 is decided. No SMS provider is assumed now.
- Roles: use Django's groups/permissions plus an explicit `Role` model owned by `identity` (Owner, Administrator, Inventory Manager, Order Manager, Content Editor, Accountant, Support). Permission checks use a small capability map (`can(actor, "inventory.adjust")`) backed by roles and object scopes.
- **Owner** is a single flagged account (or a named group with one member) with access to all modules plus the private ledger. Private ledger access requires an additional `OwnerPrivateLedgerAccess` permission and a re-authentication (password confirmation) step.
- **Administrative MFA** is mandatory for staff and owner accounts. Use TOTP (time-based one-time code) with recovery codes. Enforced by middleware for admin routes (`/admin/` and `/dashboard/`). A staff account without MFA cannot access back-office routes.
- Sessions: database-backed sessions, `HttpOnly`, `Secure`, `SameSite=Lax`, idle timeout and absolute timeout. Session invalidation on password change. Login attempt throttling per account and per IP with backoff.
- Passwords validated by Django validators plus an initial minimum length of 12 characters for staff. Password reset via time-limited signed token sent by email.
- Guest browsing uses anonymous sessions. Guest AI allowance is tracked server-side in `assistant` tied to a signed guest token plus abuse controls (see architecture, AI section), not only browser storage.
- Account isolation: every customer-owned query filters by `request.user`; object access helpers enforce ownership in `customers`, `orders`, `aquariums`, `assistant`.

## Alternatives considered

1. **Default Django `User` with username.** Rejected: email-first and phone readiness are needed; custom user from the start avoids painful migration.
2. **Phone OTP only.** Deferred until ODD-05; architecture supports it.
3. **Third-party auth service.** Rejected for cost and dependency; standard Django auth is sufficient.
4. **allauth or similar package.** Not ruled out for later; not required for the core design.

## Advantages

- Clear single user model and role model.
- MFA protects the most sensitive back-office paths.
- Private ledger needs a second factor gate beyond role.

## Disadvantages

- Custom user model must be created before other migrations.
- TOTP adds setup friction for staff.

## Consequences

- Mission A1 must create the `identity` app and user model first.
- Audit events for login success/failure, MFA changes, role changes, and password changes are written to `audit`.

## Security implications

- Admin MFA, session hardening, throttling, and re-authentication for the private ledger reduce account takeover risk.
- Password hashing uses Django's current default (PBKDF2 in Django; check current default at implementation). Argon2 can be enabled if the hashing library is added.

## Performance implications

- Session reads hit the database per request; acceptable at this scale. Can move to cached sessions later.

## Operational implications

- Recovery codes and owner MFA reset procedure are documented and stored securely outside the repository.

## Migration implications

- Phone-OTP login adds fields and flows later without breaking email login.

## Conditions that justify revisiting

- ODD-05 chooses phone OTP as primary.
- Social login is requested.
- Multiple owners or delegated ledger access are requested (not supported by design).
