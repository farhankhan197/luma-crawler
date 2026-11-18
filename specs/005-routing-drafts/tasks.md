# Spec 005 tasks

Status: in progress (started 2026-11-17)

| Task | Requirement IDs | Files/area | Verification | Status |
|---|---|---|---|---|
| TASK-005-01: Category, PageCategory, routing-and-post models, flags, seed command | REQ-005-01, 04, 09, 10 | `lumacrawl/models.py`, `accounts/models.py`, migration, seed command | Seed is idempotent; launch mapping correct; no host cover reference | Complete; verified 2026-11-18 |
| TASK-005-02: Pure scoring with editable settings and explanation | REQ-005-02 | `crawler/routing.py`, `lumacrawl/models.py`, tests | Table of example events scores exactly; explanation lists signals | Complete; 14 tests |
| TASK-005-03: `route_events` eligibility, bands, decisions, dry run | REQ-005-03, 12 | command, service, tests | Each eligibility reason has a test; dry run writes nothing | Complete; every reason tested |
| TASK-005-04: Page cap, single draft per page/event, recurring policy | REQ-005-04 | service, tests | Three matching pages yield two drafts; second run none | Complete |
| TASK-005-05: Routing rule form, Test, versioning and Revert | REQ-005-05 | models, views, forms, tests | Test shows count/20 samples without writes; revert restores | Complete; rules also force routing |
| TASK-005-06: Needs review page actions | REQ-005-06 | views, templates, tests | Review events can be assigned a category/page or dismissed | Complete |
| TASK-005-07: Image renderer and fonts | REQ-005-07, 09 | `lumacrawl/rendering.py`, `assets/fonts/`, tests | 1080x1350 JPEG under 8 MB; Hindi+English sample committed | Complete; sample at `tests/fixtures/rendering_sample.jpg` |
| TASK-005-08: Caption and alt-text renderer | REQ-005-08 | rendering, tests | 2,200 limit, credit, Luma pointer, hashtags, no @ handles | Complete |
| TASK-005-09: Draft creation with image, caption, alt text | REQ-005-10 | service, tests | Rendered event creates one Draft post with all fields | Complete |
| TASK-005-10: Pages, permissions, audit | REQ-005-11 | views, templates, permissions, tests | Role matrix and audit tests pass | Complete; 5 pages and 5 actions |
| TASK-005-11: Labelled sample and accuracy report | AC-005-09 | `tests/fixtures/routing_sample.csv`, tests | Test runs on file labels; report accuracy; mark pending owner labels | Complete; 4/5 (80%) on proposed labels, pending owner |
| TASK-005-12: Backup, migrate, seed, dry run, real drafts, report | all | STATUS.md, DEVIATIONS.md | Backup, forward/reverse proof, dry run then real routing | Complete; backup, proof, 19 drafts, rerun added none |
