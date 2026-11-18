# Spec 005 deviations

- The launch set attaches both the exact Luma category alias and its launch
  alias: Tech uses `tech` and `ai`; Food & Drink uses `food-and-drink` and
  `cooking`, because the owner described the cooking page.
- Other category slugs are seeded from the known Luma discover set. The owner
  can edit names, keywords and hashtags on the Categories page; no crawl was
  made to refresh them.
- AC-005-09 passed at **17/19 (89.5%)** on the owner-confirmed labels. The rule
  was fixed before labelling: at least 80% precision among the 19 auto-routed
  Drafts (at least 16/19). `routing_sample.csv` remains a smoke test only; its
  4/5 result is not evidence. Labels were drafted with Claude's help from
  titles, hosts and explanations, then reviewed and confirmed by the owner. The
  shadow set (`routing_shadow_labelled.csv`, 10/11) is evidence for threshold
  and recall only and is excluded from precision.
- Spec 005 defines the Post rejection fields but no Post review/reject screen;
  approval and rejection belong to Spec 006. The owner-requested rejection of
  the two wrong Drafts was applied directly to `Post.state` /
  `Post.reject_reason`, with `post.rejected` audit entries, rather than through
  a UI flow.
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
