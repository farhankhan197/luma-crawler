# Spec 005 — Categories, routing and drafts

Goal: after each crawl, every eligible event is matched to the right Instagram
pages and a ready-to-review draft (image, caption, alt text) exists for each
match, with every decision explained.

Source: `docs/spec-driven-plan.md` (Spec 005). Requirements REQ-005-01 to
REQ-005-12; acceptance criteria AC-005-01 to AC-005-09.

Owner decisions already supplied:

- Launch categories: Tech (including AI) and Food & Drink (the "cooking"
  page). Seed the other Luma category slugs too; attach only these to pages.
- Placeholder pages in Practice mode: "Tech Events (placeholder)" and
  "Cooking Events (placeholder)", neutral templates.
- AC-005-09 acceptance rule (revised by the owner on 2026-11-18): at least 80%
  precision among the 19 owner-labelled auto-routed Drafts, i.e. at least 16 of
  19 correct. The 30-event requirement was withdrawn. The threshold is fixed
  before labelling and must not be changed after seeing results.
- `tests/fixtures/routing_sample.csv` is a smoke test only, not the acceptance
  sample.
- The owner labels the 19 rows in `tests/fixtures/routing_review.csv`. A
  separate shadow set of 11 events from the 45-point review band is for
  qualitative context only and is excluded from the precision calculation; it
  was ordered by start date then database ID, so it is a sample of the band, not
  "the top" of it.
- Image renderer: headless Chromium through Playwright, with bundled Noto Sans
  and Noto Sans Devanagari fonts.

Not in scope: approval, scheduling, publishing, Instagram handles, tagging,
learning from rejections.
