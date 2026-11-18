# Spec 005 status

Status: implementation complete and rolled out on 2026-11-18. Acceptance is
with the owner; the accuracy figure is pending owner labels.

## What is in place

- Category, PageCategory, RoutingConfig, RoutingRule, RoutingDecision,
  Template, SettingsVersion, Post and BlocklistKeyword models, plus Event flags
  (`never_promote`, `spotlight`, `review_dismissed`) and Host
  `cover_image_permission`.
- Seeded 28 Luma category slugs. Launch mapping: Tech carries `tech` and `ai`;
  Food & Drink carries `cooking` and `food-and-drink`.
- Two Practice-mode pages: **Tech Events (placeholder)** and **Cooking Events
  (placeholder)**, each with neutral image and caption templates. No host cover
  image is used anywhere.
- Pure, explainable scoring in `crawler/routing.py`; eligibility, bands, page
  cap, recurring policy and draft creation in `lumacrawl/routing_service.py`.
- `route_events` with `--dry-run`; creates Draft Posts only and is idempotent.
- Rendering: 1080x1350 JPEG through Playwright with bundled Noto Sans and Noto
  Sans Devanagari. Captions stay within 2,200 characters, always carry a host
  credit and a Luma link, and contain no `@` handles.
- Pages: Categories, Needs review, Routing rules, Templates, and Blocklists and
  opt-outs. Five new actions in the `can()` table with role tests and audit
  entries.

## Rollout record

- Fresh online backup outside the repo before the remaining migration:
  `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261118T043806Z_pre_spec005_0015.sqlite3`
  SHA-256 `199f762b050ed56b3ed93d760f6845aa4365cf81bfb877b7231b83b33be6e571`,
  integrity `ok`, 75,712 targets, 3,683 hosts, 3,825 events.
- Disposable copy proof: forward 0015, reverse to 0014, forward again. Row
  counts unchanged and all tables intact.
- Active database migrated through `lumacrawl.0015` and seeded; seed is
  idempotent.
- Dry run: 1,666 future events, 2 pages, routed 19, review 44, skipped 3,269,
  no decisions and no posts written.
- Real run: 19 draft Posts created (18 Tech, 1 Cooking), 0 errors. Rerun created
  0 extra drafts. All drafts have a 1080x1350 JPEG, a caption within 2,200
  characters with credit and Luma link, alt text, and no cover-image leakage.
- No crawling and no publishing occurred. The 53 legacy `InstagramPost` rows
  were not touched.

## Accuracy

`tests/fixtures/routing_sample.csv` holds 50 real India events with the agent's
proposed labels. The accuracy test reports **4/5 = 80%** among auto-routed
events. This is **pending owner labels** and is not marked as passed.

## Owner decisions still open

- Review/correct the labels in `tests/fixtures/routing_sample.csv`.
- Supply branding (logo, colours, fonts) for the two placeholder pages; the
  neutral templates can be edited on the Templates page.
- Supply Instagram handles and credentials only in a later spec.
