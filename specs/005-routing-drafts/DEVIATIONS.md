# Spec 005 deviations

- The launch set attaches both the exact Luma category alias and its launch
  alias: Tech uses `tech` and `ai`; Food & Drink uses `food-and-drink` and
  `cooking`, because the owner described the cooking page.
- Other category slugs are seeded from the known Luma discover set. The owner
  can edit names, keywords and hashtags on the Categories page; no crawl was
  made to refresh them.
- AC-005-09 is not accepted. `routing_sample.csv` is a smoke test only; its
  4/5 result on proposed labels is not evidence. The acceptance rule, revised
  by the owner on 2026-11-18 and fixed before labelling, is at least 80%
  precision among the 19 owner-labelled auto-routed Drafts (at least 16 of 19,
  reported as a count such as 17/19). The acceptance sample is
  `tests/fixtures/routing_review.csv`; the shadow set in
  `tests/fixtures/routing_shadow.csv` is a sample of the 45-point review band
  (ordered by start date then database ID) and is excluded from the figure.
- Default routing weights and thresholds were tuned for the collected data,
  which currently has no Luma categories or tags: title 30, description 15,
  tag 10, Luma category 40, host history 20; routed at 60 and review at 30.
  The owner can change all of these on the Routing rules/Categories screens.
- Recurring series are recognised only through Luma's explicit
  `recurrence_id`. No current event carries one, so the "first occurrence only"
  default behaves as one post per event until Luma supplies series ids.
- A matching enabled RoutingRule forces the event into the routed band for that
  rule's page; the score and rule name are kept in the decision reason.
- Template previews show the rendered caption text, not a browser render, so
  opening the Templates page is fast and makes no network call. The full image
  is rendered only when a draft is created.
- The Needs review page creates a draft immediately when a user assigns a page,
  using the page's active templates; the draft still starts in Draft state.
