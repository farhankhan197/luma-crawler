# Spec 004 tasks

Status: complete; all tasks verified 2026-11-17 (owner acceptance pending)

| Task | Requirement IDs | Files/area | Verification | Status |
|---|---|---|---|---|
| TASK-004-01: Capture live payloads, sanitize fixtures, document field paths and paging | REQ-004-01 | `docs/luma_payloads.md`, `tests/fixtures/live/` | Robots recorded; no 403/429; every Event field mapped or marked absent; both route paging contracts written down | Complete; verified 2026-11-17 |
| TASK-004-02: JSON-shape classifier with fixture tests | REQ-004-02 | `crawler/parsers/classifier.py`, `crawler/urls.py`, `tests/test_spec004_classifier.py` | Five fixtures classify correctly; event fixture submitted as calendar detected as mismatch | Complete; verified 2026-11-17 |
| TASK-004-03: Calendar and profile sweeps with paging and event upsert | REQ-004-03, 04, 08 | `crawler/parsers/host.py`, `crawler/parsers/sweep.py`, `crawler/spiders/luma.py`, `crawler/pipelines.py`, migration, tests | Mock route sweep; both routes merge once; list records partial | Complete; verified 2026-11-17 |
| TASK-004-04: `enqueue_host_sweeps` dry run and idempotent `--apply` | REQ-004-05 | `lumacrawl/management/commands/enqueue_host_sweeps.py`, `tests/test_spec004_enqueue.py` | Dry run changes nothing; apply creates once, second run no-op | Complete; verified 2026-11-17 |
| TASK-004-05: Host completion fields, retry-before-recrawl | REQ-004-06 | Model, migration, spider, `tests/test_spec004_sweeps.py` | Forced last-page error leaves flag false and queues retry; clean retry sets true | Complete; verified 2026-11-17 |
| TASK-004-06: Provenance, host roles, co-host enqueue inside scope | REQ-004-07 | Model, parser, pipeline, spider, tests | `discovered_via` correct; every listed host linked with role; co-hosts sweepable | Complete; verified 2026-11-17 |
| TASK-004-07: Partial list records and detail queueing | REQ-004-09 | Pipeline, spider, model, tests | Partial flagged; detail target queued; flag clears | Complete; verified 2026-11-17 |
| TASK-004-08: Opt-out fields and `exclude_host` | REQ-004-10 | Model, command, pipelines, tests | Excluded host profile stays empty on next crawl | Complete; verified 2026-11-17 |
| TASK-004-09: Confirm content hash and change-only snapshots | REQ-004-11 | `crawler/pipelines.py`, tests | Title change creates one snapshot; no change creates none | Complete; verified 2026-11-17 |
| TASK-004-10: Events, Event detail, Hosts, Host detail pages | REQ-004-12 | `accounts/data_views.py`, URLs, templates, exports, `tests/test_spec004_pages.py` | Filters/search work; CSV/Excel stream; Re-sweep role-gated | Complete; verified 2026-11-17 |
| TASK-004-11: Data quality page and fix actions | REQ-004-13 | `accounts/quality_views.py`, template, `tests/test_spec004_quality.py` | Seeded problems counted; each fix runs its command | Complete; verified 2026-11-17 |
| TASK-004-12: Backup, migrate, enqueue, verify, report | all | STATUS.md, DEVIATIONS.md | Full verification; disposable migration proof; dry run then apply | Complete; verified 2026-11-17 |
