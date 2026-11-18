# Spec 006 status

Status: implementation complete, verified, and **accepted by the owner** on 2026-11-18.

## What is in place

- **InstagramPage Model & Settings (`REQ-006-01`):** Extended `InstagramPage` with `account_type` (defaults to `practice`), `daily_cap`, `min_gap_minutes`, `lead_min_days`, `lead_max_days`, `windows`, `require_two_approvals`, and `require_different_editor`. Configured `ALLOW_LIVE_MODE = False` in `config/settings.py` blocking any switch to live mode before Spec 008.
- **State Machine (`REQ-006-02`, `AC-006-01`):** `lumacrawl/post_state.py` defines explicit states and allowed transitions with guards. Exhaustive parametrized 81-pair matrix test passes all 20 allowed transitions with audit rows and raises `TransitionError` on all 61 disallowed transitions.
- **Approval Service (`REQ-006-03`, `REQ-006-04`, `AC-006-02`):** `lumacrawl/approval_service.py` enforces `can()` permissions, two distinct approvers recorded in `PostApproval` (posts hold in review with in-app notice if approver count drops below 2), different-person-from-editor rule (failing closed when audit history is absent), 6 structured rejection reasons, and edit-resets-approval.
- **Review Queue (`REQ-006-05`):** `/posts/review/` with one-by-one mode, keyboard keys (`A` approve, `R` reject, `E` edit), mobile swipe gesture support, filters (page, city, category, date), bulk approve preview, and 10-minute undo log (`/posts/undo-bulk/<id>/`).
- **Post Detail Screen (`REQ-006-06`):** `/posts/<id>/` with 1:1 and 4:5 phone-frame mobile preview, caption/alt-text/schedule editors, drafted vs live event drift diff table, audit history timeline, reviewer comments thread (`PostComment`), and approval/rejection controls.
- **Rejection Suggestions (`REQ-006-07`, `AC-006-09`):** `lumacrawl/rejection_suggestions.py` detects 5+ similar rejections on a page sharing keywords/reasons, offering one-click rule generation with `SettingsVersion` snapshots and audit logs.
- **Scheduler (`REQ-006-08`, `AC-006-03`):** `lumacrawl/post_scheduler.py` schedules approved posts in free slots within page windows respecting daily cap and minimum gap. Hard constraints (never after event start, never exceed daily cap) strictly enforced. Soft constraints warn and require confirmation, logging `post.scheduled_warning_override`. Re-plans page slots on settings update.
- **Pre-Publish Safety & Drift Detection (`REQ-006-09`, `REQ-006-10`, `AC-006-04`):** `lumacrawl/pre_publish.py` verifies event existence, removal status, host opt-out/exclusion, image reachability, and compares title, date, venue, and status against approval snapshot. Event drift on re-crawl automatically transitions unpublished posts to `held` and notifies approvers.
- **Practice Publisher (`REQ-006-11`, `REQ-006-12`, `AC-006-05`, `AC-006-06`):** `lumacrawl/practice_publisher.py` and `manage.py publish_due_posts` process due scheduled posts, write would-be payloads to `PracticePublishLog`, and set state to `practice_published`. Strictly zero network calls (tested with blocked sockets) and idempotent. Wired into `run_scheduler`.
- **Expiry Job (`REQ-006-13`, `AC-006-11`):** `lumacrawl/expiry.py` and `manage.py expire_posts` automatically transition Draft and In review posts whose event start time has passed to `expired`.
- **Notifications & Digest (`REQ-006-14`):** `lumacrawl/notifications.py` and `manage.py send_daily_digest` send daily digests (09:00 IST) to page approvers, and immediate in-app and email alerts on Held and Failed posts.
- **Emergency Stop (`REQ-006-15`, `AC-006-08`):** `lumacrawl/emergency_stop.py` provides global (Admin) and page-scoped (Page Manager / Admin) halt controls. Leaves posts in `scheduled` state while active; clearing moves any past-due posts to `held` (never published).
- **Legacy Post Import (`REQ-006-16`, `AC-006-10`):** `manage.py import_legacy_posts` imported all 53 legacy `InstagramPost` rows into `Post` with `legacy=True`. Mapped via keywords to pages; 35 imported as `draft`, 18 whose event had started imported as `expired`. None approved. The active 17 Drafts and 2 rejected posts were preserved untouched.
- **Platform Pages (`REQ-006-17`):** Pages (`/pages/`), Page Overview (`/pages/<slug>/`), Review Queue (`/posts/review/`), Post (`/posts/<id>/`), Calendar (`/pages/<slug>/calendar/`, `/calendar/`), All Posts (`/pages/<slug>/posts/`, `/posts/`), Schedule & Limits (`/pages/<slug>/schedule-limits/`), Team (`/pages/<slug>/team/`).

## Rollout & Verification Record

- **Test Suite:** 122 Spec 006 tests passing cleanly; 185 Spec 005 + 006 tests passing.
- **Secret Scan:** Clean (`python scripts/check_secrets.py`).
- **Code Quality:** `ruff check` passes with 0 errors across all Spec 006 files.
- **Integrity Check:** `manage.py check` passing (0 issues); `manage.py makemigrations --check --dry-run` shows no unapplied schema changes.
- **Data Integrity:** Database Post counts: 72 total (17 active drafts, 2 active rejected, 35 legacy drafts, 18 legacy expired).
- **Git Commit:** `365b924` (`REQ-006: complete approval scheduling production cycle`).
