# Spec 002: Accounts, roles, and audit log

Status: approved plan; implementation in progress
Depends on: 001-baseline-safety
Sources: `docs/spec-driven-plan.md` (unchanged), `docs/crawler-spec.md`, `docs/platform-plan.md`

## Goal

Provide secure, invitation-only accounts, page-scoped permissions, auditable security actions, and the shared account UI foundation without connecting to Instagram.

## Requirements

- REQ-002-01 Protect every application route by default. Only sign-in, invitation acceptance, static assets, and explicitly approved future public routes may be public. Every URL callback must declare and enforce a protected or public access policy.
- REQ-002-02 Use Django's built-in user and global groups `Admin` and `Scraper Operator`. Provide `create_admin`; its first Admin must enroll in 2FA at first login. Do not make the platform Admin group equivalent to Django superuser.
- REQ-002-03 Provide a minimal `InstagramPage` with name, unique immutable slug, and status defaulting to `practice`. Provide `PageMembership` roles `Page Manager`, `Approver`, `Editor`, and `Viewer`. Do not add Instagram IDs, usernames, tokens, or connection fields; those belong to Spec 008.
- REQ-002-04 Implement one permission data table and a centralized `can(user, action, page=None)` that reads it. Its global and page permissions must match the Roles and permissions matrix in `docs/platform-plan.md` exactly. Page-scoped permissions must be restricted to the user's membership in that page.
- REQ-002-05 Admins can invite users. Invitations expire after seven days, are single-use, and store only a token hash. Configure the email backend in settings, default it to Django's console backend, and show Admins a copyable invitation link on Users. Do not enable public sign-up.
- REQ-002-06 Use TOTP with recovery codes. Enrollment is required from first sign-in for Admin and Page Manager, optional for other roles. Store the TOTP secret encrypted and recovery codes hashed; each recovery code works once. Provide `reset_2fa` for a locked-out Admin, with an audit record.
- REQ-002-07 Lock sign-in for 15 minutes after five failed attempts. Make idle session duration configurable. Deactivation invalidates the user's active sessions.
- REQ-002-08 Maintain an append-only audit log for sign-ins and failed sign-ins, invitations, role and membership changes, deactivation, and 2FA resets. Record actor, action, target, timestamp, and safe metadata; exclude credentials, tokens, OTPs, recovery codes, and session identifiers. Normal application/admin access cannot edit or delete entries.
- REQ-002-09 Provide a responsive authenticated shell with permitted navigation, page switcher (Admin can select All pages), user menu, practice/live badge, breadcrumbs, accessible feedback, and phone layout. Home shows an empty “Needs your attention” inbox. Search, notifications, and emergency stop are included only when their later workflows are delivered; see `DEVIATIONS.md`.
- REQ-002-10 Deliver `/admin/users/` for Admin user listing, invitation, deactivation, and 2FA reset; `/admin/audit/` for Admin global and Page Manager own-page audit; `/account/` for own password, 2FA, and active sessions. Admin-only user management must remain enforced server-side.
- REQ-002-11 Mount Django's built-in admin at `/django-admin/`, accessible only to active Django superusers. Audit records and credential/security fields are read-only there. Platform Admin group alone is not sufficient.
- REQ-002-12 Add an automated URL-walk acceptance test that fails for every URL whose view lacks either an explicit public marker or a protected permission check. Cover function views, class-based views, included URLconfs, and Django admin.
- REQ-002-13 Preserve existing crawler/event/post data and WSL/Linux support. Add no code, credentials, dependency, or network path that reaches Instagram, Meta, or publishing.

### REQ-002-04 permission data table

Capabilities are rows; grants below reproduce `docs/platform-plan.md` exactly. “Own pages” means the relevant action is limited to pages where the user has the page role indicated by that row.

| Capability | Admin | Scraper Operator | Page Manager | Approver | Editor | Viewer |
| --- | --- | --- | --- | --- | --- | --- |
| Manage users, roles and invitations | Yes | No | Invite to own pages | No | No | No |
| Connect or reconnect an Instagram account | Yes | No | Own pages | No | No | No |
| Run, pause and schedule the scraper | Yes | Yes | No | No | No | No |
| Submit missed URLs | Yes | Yes | Yes | No | No | No |
| Browse events and hosts | Yes | Yes | Yes | Yes | Yes | Yes |
| Edit routing rules, templates, schedule and caps | Yes | No | Own pages | No | No | No |
| Create and edit drafts | Yes | No | Own pages | Own pages | Own pages | No |
| Approve or reject posts | Yes | No | Own pages | Own pages | No | No |
| Post now, move or cancel scheduled posts | Yes | No | Own pages | Own pages | No | No |
| Mark a host as opted out | Yes | Yes | Own pages | No | No | No |
| View analytics | Yes | Yes | Own pages | Own pages | Own pages | Own pages |
| View the audit log | Yes | No | Own pages | No | No | No |
| Proxies, system settings, backups | Yes | No | No | No | No | No |
## Acceptance criteria

- AC-002-01 / REQ-002-01, 11, 12: Every resolved route has an explicit access policy; protected pages deny anonymous and unauthorized clients. Django admin is only at `/django-admin/` and requires active superuser status.
- AC-002-02 / REQ-002-02, 03, 04: `create_admin` provisions the initial Admin; the six named roles and every permission match the platform matrix; page actions cannot escape membership scope; slugs are unique and immutable.
- AC-002-03 / REQ-002-05: Admin invitations use a configurable console-default backend, seven-day single-use links, and hashed persisted tokens. Admin Users displays a copyable link; no public account creation exists.
- AC-002-04 / REQ-002-06: Admin and Page Manager must enroll TOTP at first login; others may opt in. TOTP is encrypted at rest, recovery codes are hashed and single-use, and `reset_2fa` is audited.
- AC-002-05 / REQ-002-07, 08: Five failed attempts cause a 15-minute lock; session idle timeout is configurable; sensitive events create safe audit entries that application/admin interfaces cannot alter or delete; deactivation invalidates sessions.
- AC-002-06 / REQ-002-09, 10: Shell, Home, Users, Audit log, and My account are responsive, accessible, and enforce the platform's role/page scope.
- AC-002-07 / REQ-002-13: Existing crawler tests and data remain intact; no Instagram/Meta connectivity or publishing is introduced; the supported verification path works in WSL and Linux.

## Out of scope

Instagram connection/identity, credentials, API calls, scraping actions, publishing, post workflows, production email delivery, and platform pages assigned to later specs. Differences and phase boundaries are recorded in `DEVIATIONS.md`.

## Migration and test rules

Write acceptance tests first, including the URL-walk test. Before any migration against the active SQLite database, use SQLite's online backup API and verify the backup; record its path. Prove migrations on fresh and scratch databases and preserve all existing rows. Keep `AUTH_USER_MODEL` unchanged. Never reverse active-database migrations without separate authorization.

## Open questions

None. If implementation uncovers a source mismatch or unclear rule, stop and record it in `DEVIATIONS.md` rather than guessing.