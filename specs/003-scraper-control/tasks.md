# Spec 003 tasks

Status: not started; plan approval required before implementation

| Task | Requirement IDs | Files/area | Verification | Status |
|---|---|---|---|---|
| TASK-003-01: Lock architecture and protect existing crawl targets | REQ-003-02, 04, 09 | Models, migration, process service | Approval; fresh/scratch migration preserves targets | Planned |
| TASK-003-02: Add run lifecycle and control | REQ-003-01–05, 11 | Spider, process/watchdog commands, run UI | Mock-process lifecycle, pause/stop/block tests | Planned |
| TASK-003-03: Add schedules and scope | REQ-003-03, 06, 07 | Schedule/scope models, scheduler, views | Deterministic timezone and scope tests | Planned |
| TASK-003-04: Add typed URL submission and queue actions | REQ-003-08–10 | Submission model/service, views, audit | Type, bulk, duplicate and role tests | Planned |
| TASK-003-05: Add run detail polling and reports | REQ-003-13 | Views, HTMX templates, email service | Polling and email recipient tests | Planned |
| TASK-003-06: Add proxy import, controls, and management UI last | REQ-003-12 | Proxy parser/middleware/views | CSV/filter/rate-ceiling mock tests | Planned |
| TASK-003-07: Verify and document | all | `scripts/verify.sh`, STATUS.md, DEVIATIONS.md | Full project verification and scratch migration proof | Planned |
