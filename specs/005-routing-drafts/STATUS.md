# Spec 005 status

Status: implementation complete, rolled out and **accepted by the owner** on
2026-11-18 at 17/19 (89.5%). The acceptance carries the caveat that the single
Cooking Draft was one of the two wrong rows. The two wrong Drafts were rejected,
not deleted; the other 17 remain Drafts.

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

Acceptance rule revised by the owner on 2026-11-18, fixed before labelling: at
least **80% precision among the 19 owner-labelled auto-routed Drafts**, i.e. at
least **16 of 19 correct**. The earlier 30-event requirement is withdrawn.

**Result: PASSED — 17/19 correct (89.5%)** on `routing_review_labelled.csv`.
Spec 005 was accepted on this result, with the caveat that the only Cooking
Draft was wrong.

Verification notes:

- The owner's labels are in `tests/fixtures/routing_review_labelled.csv`; the
  original `routing_review.csv` remains the blank template.
- Label provenance: the labels were drafted with Claude's help from titles,
  hosts and score explanations, then reviewed and confirmed by the owner. The
  result is therefore assisted labelling, not independent labelling.
- Wrong rows (2):
  - *Chai, Coffee & Startup Stories* (Cooking, 90): "Startup networking event;
    'chai'/'coffee' are just the setting, not food content."
  - *Private Equity & Finance Dinner: AI in Practice* (Tech, 60): "Primarily a
    private equity / finance dinner; AI is only the discussion topic."
- Borderline rows: 5, all labelled correct with the owner's notes kept. The bar
  allows at most 3 wrong; with 2 wrong now, two more would fail it (15/19).
- Shadow set: `routing_shadow_labelled.csv` is **10/11 (90.9%)**, with one wrong
  row (*Private Equity & Finance Dinner: AI in Practice*, Cooking, 45). It is
  evidence for threshold and recall only and is **not pooled** into precision.
- `tests/fixtures/routing_sample.csv` remains a **smoke test only**.
- No routing settings were tuned and no Drafts were created or deleted.

## After acceptance

- The two wrong Drafts were rejected: *Chai, Coffee & Startup Stories* (Cooking)
  and *Private Equity & Finance Dinner: AI in Practice* (Tech). Both now hold
  state `rejected` with the owner's reason in `reject_reason`; audit entries
  `post.rejected` record the reason and the labelling file. Nothing was deleted.
  The other 17 Drafts are unchanged and still in `draft`.
- Spec 005 has no Post review/reject screen; that is Spec 006. The rejections
  were therefore applied at the data layer using the Post rejection fields and
  the audit log, not through a UI. Spec 006 notes now require its reject screen
  to use the same `state` / `reject_reason` / `post.rejected` audit path.
- Post-rejection dry run: 1,661 events, routed 19, review 44, skipped 3,259,
  drafts 0. Both rejected page/event pairs still route in the dry-run output,
  but a real draft call returns `None` for each because a Post already exists;
  no new Draft would be created. Post count stays at 19 (17 draft, 2 rejected).
- Follow-up proposals are in `specs/follow-ups/FU-001-routing-tuning.md`
  (separate from Spec 005): tighten Food & Drink matching, and evaluate a
  Tech/AI threshold below 60. Both are **proposed only and not applied**.

## Owner decisions still open

- Review the proposals in `specs/follow-ups/FU-001-routing-tuning.md`; no tuning
  or Draft action will happen before approval.
- Supply branding for the two placeholder pages; see
  `specs/005-routing-drafts/BRANDING-TODO.md`.
- Supply Instagram handles and credentials only in a later spec.
