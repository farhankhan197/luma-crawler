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

## Accuracy (not accepted)

Acceptance rule revised by the owner on 2026-11-18, fixed before labelling: at
least **80% precision among the 19 owner-labelled auto-routed Drafts**, i.e. at
least **16 of 19 correct**. Report the result as a **count out of 19** (for
example `17/19`), with the percentage in brackets. The earlier 30-event
requirement is withdrawn. The threshold must not be changed after seeing
results.

The 19 real Drafts are the auto-routed population. They are exported for owner
labelling to `tests/fixtures/routing_review.csv`, with blank `owner_label` and
`reason` columns. No accuracy figure is recorded as passed, and the earlier 4/5
result on proposed labels is **not evidence**.

`tests/fixtures/routing_sample.csv` is a **smoke test only**, not the acceptance
sample. The shadow set in `tests/fixtures/routing_shadow.csv` is a sample of
the 45-point review band (all 11 score 45, ordered by start date then database
ID, not "the top" of the band). It is **excluded from the precision figure** and
no Drafts were created for it. See
`tests/fixtures/README-routing-samples.md`.

No routing settings were tuned and no Drafts were deleted.

## Owner decisions still open

- Label the 19 rows in `tests/fixtures/routing_review.csv`.
- Supply branding for the two placeholder pages; see
  `specs/005-routing-drafts/BRANDING-TODO.md`.
- Supply Instagram handles and credentials only in a later spec.
