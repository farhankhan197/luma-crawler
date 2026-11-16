# Spec 002 status

Status: accepted by owner (2026-11-16), following implementation verification and the owner's direction to move on.

The owner-approved `spec.md` and `plan.md` were checked against the full `docs/platform-plan.md` role matrix and UI sections. Differences and phase boundaries are in `DEVIATIONS.md`. `docs/spec-driven-plan.md` remains unchanged. No unresolved implementation questions remain.

## Delivered

- Protected/public route declarations and a URL-walk acceptance test; Django admin moved to `/django-admin/` and limited to active superusers. User/group credential management and page-membership edits are not exposed through Django admin; AuditLog is view-only.
- Global `Admin` and `Scraper Operator` groups; minimal practice-default `InstagramPage`; unique immutable slug; page memberships; exact single-table platform permission matrix read by `can()`.
- Seven-day single-use invitation links with digest-only token storage, revocation, configurable console-default email backend, and Admin copy link; Page Manager invitations are checked against own-page membership in the service layer.
- Required first-sign-in TOTP for Admin and Page Manager, optional TOTP for other users, encrypted secrets, hashed one-use recovery codes, `create_admin`, `reset_2fa`, lockout after five failed attempts for 15 minutes, configurable idle session expiry, and session invalidation on deactivation/password/2FA reset.
- Append-only audit service/model and Admin/Page Manager scoped, filterable audit page; responsive shell, Home empty inbox, Admin Users, and My account.
- No Instagram/Meta connections, credentials, integrations, or publishing code were added.

## Database safety and migration evidence

Fresh SQLite online backup immediately before the active migration:

```text
C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T163806Z.sqlite3
SHA-256: 3c35fef37bfeb9a441f248f40b0a38845b6fe50fda11a08c5d5c83d2b8130cfc
SQLite integrity_check: ok; 19 tables verified
```

The active migration applied `accounts.0001_initial` and `accounts.0002_auditlog_invitation_securityprofile_recoverycode`. A scratch copy was migrated first. Both scratch and active databases retained 53 `InstagramPost`, 2,358 `Event`, and 2,765 `Host` rows. Active SQLite integrity is `ok`; it now has six `accounts_*` tables and both Spec 002 migrations applied. `scripts/test_restore.sh` passed against the pre-migration backup (19 tables; integrity check `ok`).

`ACCOUNT_FERNET_KEY` was generated into the ignored local `.env` and was not printed or committed. The key must be backed up with deployment secrets; see `docs/account-security.md`.

## Verification

```text
WSL: PYTHON_BIN=<isolated Python 3.12> RUFF_BIN=<isolated Ruff> bash scripts/verify.sh
System check: no issues
makemigrations --check --dry-run: no changes detected
pytest: 119 passed
Secret check: passed
Ruff: all checks passed
Scratch migration: passed; 53 posts, 2,358 events, 2,765 hosts preserved
Backup restore: passed; 19 tables; integrity_check=ok
```

Isolated test environment: `C:\Users\farha\.venvs\luma-crawler-spec002` (Django 5.2.19, Python 3.12.6). pytest reports the existing pytest-asyncio warning that the default fixture loop scope is unset; all tests pass.

## Commits

- `fa8f248` — `REQ-001-accepted REQ-002-approved: align source and account specs`
- `52f3c09` — `REQ-002-02,03,04,08,11: add roles pages and audit models`
- `cd1207f` — `REQ-002-01,05,06,07,09,10,12: implement account security and UI`
