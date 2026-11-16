# Spec 002 deviations from the platform plan

Reviewed against `docs/platform-plan.md` sections “Roles and permissions” and “UI plan” (Shell, Home, Users, Audit log, My account), and `docs/crawler-spec.md`.

## Roles and permissions

- No permission-matrix differences. The approved Spec contains the exact capability table, and implementation uses the six platform roles and grants as written, stored in one table that `can()` reads (REQ-002-04).
- Platform Admin remains a platform group and is not Django superuser. Django's separate built-in admin is moved to `/django-admin/` and limited to active superusers.
- Page Manager's ability to invite within owned pages remains represented in the permission data. The Spec 002 Users interface is Admin-only; a page-scoped Team/invitation UI is deferred to the later workflow that owns it.
- The page model is deliberately narrower than a full connected Instagram page: name, immutable unique slug, practice-default status only. This follows the approved decision to defer Instagram identity, usernames, and credentials to Spec 008.

## UI plan

- Shell: deliver permitted navigation, page switcher, user menu, practice/live badge, breadcrumbs, accessible feedback, and mobile layout. Global search and the functional notification bell depend on later data/notification workflows; do not show nonfunctional controls in this phase. Emergency stop depends on scraper/publishing controls and is deferred.
- Home: deliver the platform's “Needs your attention” area in its empty state. Counts, traffic lights, next scraper run, and upcoming posts require later workflow data and are deferred.
- Users: deliver Admin-only listing, invitation, deactivation, and 2FA reset as planned. Invitations use the approved configurable console email backend and a copyable link. Page Manager team management is deferred as described above.
- Audit log: deliver Admin global access and Page Manager access limited to their own pages, as planned.
- My account: deliver password, 2FA, and active-session management. Notification preferences depend on the later notification workflow and are deferred.
- Navigation includes only pages delivered in this and prior specs; later platform sections appear when their owning specs are implemented.

## Status

These are explicit phase boundaries and approved decisions, not unresolved questions. If implementation discovers another mismatch with the source documents, stop and add it here before proceeding with that behavior.