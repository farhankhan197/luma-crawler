# Spec 003 tasks

Status: complete; all tasks verified (2026-11-17)

| Task | Requirement IDs | Files/area | Verification | Status |
|---|---|---|---|---|
| TASK-003-01: Preserve targets and establish database concurrency foundations | REQ-003-02, 04, 09 | Models, migration, SQLite settings, migration/concurrency tests | Online backup; forward/reverse disposable migration; target count and ambiguity report; DB constraint test; two-process write proof | Complete; verified 2026-11-17 |
| TASK-003-02: Add run lifecycle, portable launch, and run permissions | REQ-003-01–05, 11 | Spider, process service, scheduler watchdog/heartbeat, permission table, run UI | Linux/Windows launch mocks; concurrent start test; pause/stop/block and role-matrix tests | Complete; verified 2026-11-17 |
| TASK-003-03: Add schedules and scope | REQ-003-03, 06, 07 | Schedule/scope models, scheduler, views, audit | Deterministic timezone, Admin/Operator scope permissions, Admin-only rate editing, hard-cap clamp tests | Complete; verified 2026-11-17 |
| TASK-003-04: Add typed URL submission and queue actions | REQ-003-08–10 | Submission model/service, views, audit | Type, bulk, duplicate, mismatch, role and audit tests | Complete; verified 2026-11-17 |
| TASK-003-05: Add run detail polling and reports | REQ-003-13 | Views, HTMX templates, email service | Polling and email recipient tests | Complete; verified 2026-11-17 |
| TASK-003-06: Compare then add proxy import, controls, and management UI last | REQ-003-12 | Proxy parser/middleware/views | Difference list; CSV/filter/default-off/rate-ceiling mock tests | Complete; verified 2026-11-17 |
| TASK-003-07: Verify and document | all | `scripts/verify.sh`, STATUS.md, DEVIATIONS.md | Full project verification and scratch migration/restore proof | Complete; verified 2026-11-17 |
