# Spec 002 tasks

Tasks are proposed and will be split into implementation-sized steps after the owner approves `plan.md` and resolves its open decisions.

| Task | Requirement IDs | Files/area | Verification | Status |
| --- | --- | --- | --- | --- |
| TASK-002-01: Approve roles, page identity, 2FA policy, and missing source docs | REQ-002-01 to 09 | `spec.md`, `plan.md` | Owner review recorded | Waiting for owner |
| TASK-002-02: Add isolated auth/session behavior and invitation-only account creation | REQ-002-01, 02, 06 | Auth views, invitation model/service, templates, tests | Django client tests; invitation edge cases; no raw token persistence | Blocked on TASK-002-01 |
| TASK-002-03: Add global and page-scoped authorization | REQ-002-03 | Role/membership models, permission helpers, views, tests | Full allow/deny matrix across page scope | Blocked on TASK-002-01 |
| TASK-002-04: Add TOTP enrollment and one-use recovery | REQ-002-04 | Security models/services/forms, dependency, tests | TOTP and recovery lifecycle tests; secret storage/redaction assertions | Blocked on TASK-002-01 |
| TASK-002-05: Add append-only audit service and views | REQ-002-05 | Audit model/service/admin/views, tests | Audited success/denial; redaction and immutable application access tests | Blocked on TASK-002-01 |
| TASK-002-06: Deliver responsive account UI shell | REQ-002-06, 07 | Base templates, navigation, account templates/static assets | Authenticated/anonymous access and template accessibility smoke tests | Blocked on TASK-002-01 |
| TASK-002-07: Verify migrations, security suite, and rollback on scratch | REQ-002-08, 09 | Tests, migrations, docs | Full verify; fresh DB migrate; scratch forward/reverse and row-preservation proof | Blocked on implementation |
