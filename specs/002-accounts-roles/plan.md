# Spec 002 implementation plan

Status: approved by owner 2026-11-16; implementation in progress.

## Source review

Read in full before implementation: `docs/crawler-spec.md`, `docs/platform-plan.md`, and `docs/spec-driven-plan.md`. The latter remains unchanged. The account and role implementation follows REQ-002-01 through REQ-002-13 in `spec.md`. Platform UI and permission differences are listed in `DEVIATIONS.md`.

## Approved decisions

- Use exactly the platform matrix for Admin, Scraper Operator, Page Manager, Approver, Editor, Viewer. Keep it in one data table read by `can()`.
- Require TOTP on first sign-in for Admin and Page Manager; optional for others. Use recovery codes. The first `create_admin` account enrolls at first login. Supply `reset_2fa` for Admin recovery.
- `InstagramPage` contains only name, immutable unique slug, and status default `practice`; no Instagram identity or credentials until Spec 008.
- Invitation mail uses a configurable Django email backend with console default. Admin Users shows a copyable invite link. Real delivery is Spec 007.
- Mount Django admin at `/django-admin/` for active superusers only.

## Architecture

1. Keep Django's built-in user model. Add an `accounts` app for page records, memberships, invitations, TOTP/recovery state, and audit events. Use global Django Groups named `Admin` and `Scraper Operator`; page roles live on page membership records.
2. Encode platform actions and role grants in one permission table/data structure. `can(user, action, page=None)` is the sole policy source for application views and actions. Express own-page scope explicitly. Test the complete matrix against the platform source.
3. Decorate every view with a protected policy marker/check, or an explicit public marker for the allowed public endpoints. URL-walk tests inspect all resolved leaf callbacks, including included URLconfs and Django admin.
4. Invitation tokens use high-entropy randomness, only a cryptographic digest at rest, 7-day expiry, single-use and revocation. The email backend is a setting, defaults to console, and invitation UI reveals a copyable acceptance URL only to Admin.
5. Use TOTP with encrypted secret storage via an environment-provided Fernet key, not a repository secret. Use hashed, atomically consumed recovery codes. Enforce required enrollment on first login for Admin/Page Manager. `reset_2fa` clears enrollment safely and writes an audit event; first Admin is required to enroll again at next login.
6. Model audit events as append-only through application services and Django admin permissions. Store safe allowlisted metadata only. Audit the required authentication, invitation, membership/role, deactivation, and 2FA actions.
7. Build the responsive shell and only the Spec 002 pages. Keep Home's inbox empty; later workflow data and controls are outside this spec. Apply page ownership filters to Page Manager audit views.
8. Configure lockout after five failed attempts for 15 minutes, configurable idle session expiry, logout/session invalidation, CSRF protection, and secure production cookie settings without breaking local development.

## Acceptance-test-first sequence

1. Add the exhaustive URL policy walk first. It must fail when any route callback lacks either a public marker or protected check. Add explicit policy markers to existing and new routes only after the failing test demonstrates the gap.
2. Write tests for role data and `can()` from the exact platform matrix, including own-page and cross-page cases, slug immutability, and practice default.
3. Write auth/invitation tests: anonymous denial, sign-in/logout, no public registration, 7-day expiry, single use, revocation, token hash, backend setting, and Admin-only copyable URL.
4. Write 2FA tests: required first-login enrollment for Admin/Page Manager, optional other roles, encrypted TOTP storage, one-use hashed recovery codes, reset command and audit record.
5. Write lockout, idle timeout, deactivation/session invalidation, audit redaction and append-only tests.
6. Write role-scoped UI tests for shell, Home, Users, Audit log, My account, and `/django-admin/` superuser restrictions.
7. Run existing and new tests plus `manage.py check`, migration check, secret scan, and `scripts/verify.sh`. Verify fresh-db migration and scratch forward/reverse; inspect active-data counts before/after.

## Database safety

Before any active database migration, create a SQLite online backup and verify integrity, table counts, and checksum. Current pre-implementation backup: `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T101806Z.sqlite3` (SHA-256 `3c35fef37bfeb9a441f248f40b0a38845b6fe50fda11a08c5d5c83d2b8130cfc`). Do not assume this is still the latest valid backup; take and verify a fresh one immediately before the first active migration. Preserve all existing crawler/event/post records. Run migration tests against disposable databases first; never reverse an active DB migration without separate authorization.

## Small commit sequence

Use requirement IDs in every commit message. Commit source/spec alignment first, then: `REQ-002-01,12` route policy and URL walk; `REQ-002-02..04` roles/pages/permissions; `REQ-002-05` invitation; `REQ-002-06` TOTP/recovery; `REQ-002-07,08` sessions/audit; `REQ-002-09..11` UI and admin path; `REQ-002-13` final preservation and portability verification. Keep each commit narrowly scoped and the working tree clean at completion.

## Risks

- Keep the existing Django user model to avoid unsafe auth migration changes.
- Protect the Fernet key outside source control and document recovery/rotation implications.
- SQLite application-level append-only controls do not prevent direct database administrator edits; document the operational trust boundary.
- Enforce page scoping in server-side checks and query filters, not only navigation.
- Any mismatch found during coding is recorded in `DEVIATIONS.md`; stop the affected work instead of inferring behavior.