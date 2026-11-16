# Spec 002 implementation plan

Status: proposed; owner review required before implementation.

## Source and scope

This plan uses the supplied Spec-Driven Development Plan dated 2026-11-16. The referenced `docs/crawler-spec.md` and `docs/platform-plan.md` were not present when this plan was written. The requirements in `spec.md` transcribe and make testable the Spec 002 summary: sign-in, invitations, two-factor authentication, global and page roles, audit log, and the UI shell. Before implementation, compare this plan with the missing platform UI plan and record any scope correction for owner approval.

## Proposed technical approach

1. Keep Django's existing `django.contrib.auth` user model. Do not switch `AUTH_USER_MODEL` after the existing auth migrations; extend the built-in user using one-to-one account/security profile records and related role models.
2. Require invitation acceptance for account creation. Generate high-entropy random invitation tokens, store only a keyed digest/hash, use constant-time comparison, enforce expiry/revocation/single use, and never include token values in audit metadata or logs. Use Django's configured email backend; local development may use the console backend.
3. Define a small explicit global role set and page memberships as separate records. Put permission checks in shared server-side helpers and apply them to every view/action. Use Django groups/permissions where that makes authorization easier to inspect, but keep page scope explicit and testable.
4. Add TOTP enrollment and verification with a maintained, reviewed library only after dependency and maintenance checks. Encrypt TOTP secrets at rest with a key derived from an environment-provided secret distinct from `SECRET_KEY`, or use an authenticated encryption library with a documented rotation story. Generate high-entropy recovery codes once, store salted hashes, and consume each atomically.
5. Add an append-only audit model. Record actor (nullable for system events), action, target type/id, UTC timestamp, and allowlisted JSON metadata. Exclude passwords, invitation tokens, TOTP values, recovery codes, session IDs, and access tokens. Restrict mutation/deletion in application permissions and admin; test the service layer and database behavior. Document that SQLite/local administrator access remains an operational trust boundary.
6. Build the shared responsive UI shell with accessible navigation and feedback. Deliver only account/security pages listed in the agreed platform plan: sign-in, invitation acceptance, 2FA setup/challenge, users/invitations, audit log, and my account. Do not build later-spec pages here.
7. Add CSRF-protected forms, secure session/cookie settings for production, login throttling, generic authentication errors, password validators, and security headers. Keep development configuration usable without silently treating it as production-safe.

## Data model and migrations

Proposed additive tables: `UserProfile` (account state and security metadata), `Invitation` (digest, email, assigned global role, inviter, expiry, consumed/revoked timestamps), `GlobalRole` or explicit role choices, `PageMembership` (user, page identifier, role), `TOTPDevice` (encrypted secret and confirmed state), `RecoveryCode` (digest and consumed timestamp), and `AuditLog` (append-only event record). Exact tables and unique constraints should be settled after the owner chooses role definitions, 2FA policy, and page identity source.

Do not modify or delete crawler/Event/Host/InstagramPost records. Migrations must be additive, run on a fresh test DB and a copy of the active DB, and preserve all existing rows. Back up with `scripts/backup_db.sh` before the first active migration. Reverse migrations may remove only Spec 002's newly added tables; first prove reverse on a scratch copy. Do not reverse on the active DB without separate owner authorization.

## Test-first sequence

1. Add isolated Django client tests for anonymous access, login/logout, password changes, CSRF behavior, and session invalidation.
2. Add invitation tests for valid, expired, revoked, reused, wrong-email, and concurrent acceptance; assert only token digests persist.
3. Add role matrix tests for global and page-scoped allow/deny cases on each view and service action.
4. Add TOTP/recovery tests for setup confirmation, valid/invalid challenge, one-time recovery use, hashing/encryption, and secret redaction.
5. Add audit tests for success and denied actions, metadata redaction, ordering, and prohibited edits/deletes.
6. Add template/accessibility smoke tests and responsive shell assertions.
7. Run the full existing suite, Django check, migration check, secret scanner, changed-file Ruff, fresh-database migrations, and migration/reverse proof on scratch.

## Risks and mitigations

- Existing built-in auth migrations make switching to a custom user model hazardous; keep `AUTH_USER_MODEL` unchanged.
- Page identity is not yet modeled by the crawler and Meta connections belong to Spec 008; use an opaque local page record/key only if the owner approves, with no API connection in this spec.
- 2FA enrollment, encryption-key loss, and recovery flows can lock out users; decide policy and document backup/rotation before implementation.
- Email delivery requires provider credentials and may cost money; start with a console backend and do not send external email until configured and approved.
- “Append-only” cannot withstand a database administrator editing SQLite directly; enforce application/admin controls and state this operational limit.
- Authentication mistakes are high impact; use maintained dependencies, minimal custom cryptography, and focused security review.

## Rollback

Before applying a migration to the active database, create and verify a fresh online backup. Test forward and reverse migration on a scratch copy. If rollout fails, stop the app, preserve the current DB, and restore only through the documented restore procedure after verifying the backup. Remove only Spec 002 code/data on scratch during rollback proof. Never delete users, audit history, or active DB tables to resolve an implementation issue without a new explicit owner decision.

## Owner decisions required before implementation

1. Confirm role matrix and whether first-version page-level roles may be keyed to placeholder local pages until Spec 008 connects Meta pages.
2. Choose 2FA rollout: mandatory for all users or mandatory for administrators with staged enforcement.
3. Approve invitation email behavior: console-only in development, with production email deferred until provider configuration is explicitly authorized.
4. Supply/review `docs/platform-plan.md` and `docs/crawler-spec.md`, or confirm this proposed account page list is the complete Spec 002 scope.

No application/model/migration code should be changed until this plan and those decisions are reviewed.
