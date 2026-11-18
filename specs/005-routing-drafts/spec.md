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
- AC-005-09 accuracy target: 85% among auto-routed events, pending owner
  corrections to `tests/fixtures/routing_sample.csv`.
- Labelled sample: 50 real India events, stratified by category and score band,
  with proposed labels and reasons.
- Image renderer: headless Chromium through Playwright, with bundled Noto Sans
  and Noto Sans Devanagari fonts.

Not in scope: approval, scheduling, publishing, Instagram handles, tagging,
learning from rejections.
