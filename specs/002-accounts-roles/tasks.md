# Spec 002 tasks

Approved and in progress. Write acceptance tests before implementing each behavior. Requirement IDs belong in commit messages.

| Task | Requirement IDs | Files/area | Verification | Status |
| --- | --- | --- | --- | --- |
| TASK-002-01: Declare access policy and walk every URL | REQ-002-01, 12 | URL policy helper, route decorators, URL-walk tests | Every resolved callback has public marker or protected check; anonymous protected requests denied | Complete; verify passed |
| TASK-002-02: Add global roles, pages, memberships, and permission table | REQ-002-02, 03, 04 | accounts models, role data, `can()`, tests | Exact platform matrix and page isolation; practice default; immutable unique slug | Complete; verify passed |
| TASK-002-03: Add invitation lifecycle and Admin Users actions | REQ-002-05, 10 | Invitation service/model/forms/views/templates/tests/settings | Console default/configurable backend; hashed single-use 7-day tokens; copyable Admin link | Complete; verify passed |
| TASK-002-04: Add TOTP, recovery, create_admin, and reset_2fa | REQ-002-02, 06 | Security service/models/management commands/views/tests | Required enrollment policy, encrypted secret, hashed one-use codes, audited reset | Complete; verify passed |
| TASK-002-05: Add lockout, session controls, and immutable audit log | REQ-002-07, 08 | Auth/session services, audit model/service/admin/views/tests | Lockout timing, deactivation invalidation, redaction, append-only application controls | Complete; verify passed |
| TASK-002-06: Deliver shell, Home, Users, Audit log, My account, and Django admin path | REQ-002-09, 10, 11 | URLs, templates, static assets, admin config/tests | Role-scoped UI and superuser-only `/django-admin/` | Complete; verify passed |
| TASK-002-07: Preserve data and verify WSL/Linux workflow | REQ-002-13 | Migration/verification scripts and status record | Existing suite, checks, migration check, verify.sh, scratch migration proof, row counts | Complete; verify passed |
