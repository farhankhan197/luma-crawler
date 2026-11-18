# Routing sample files

- `routing_sample.csv` — **smoke test only**, not the acceptance sample. It holds
  50 real India events with the agent's proposed labels and is used to check
  that scoring and routing run end to end. Its accuracy figure is not evidence.
- `routing_review.csv` — the **acceptance sample**. It holds the auto-routed
  Draft population (event title, host, page, score and explanation) with blank
  `owner_label` and `reason` columns for the owner to fill in.
- `routing_shadow.csv` — a **separate shadow set** of 11 events from the
  45-point review band (all 11 scored 45). Within that band they were ordered
  by earliest start date, then database ID, so this is a **sample of the 45
  band, not "the top" of the review band**. It exists for qualitative context
  only and is excluded from the precision calculation. No Drafts were created
  for it.

- `routing_review_labelled.csv` — the owner's completed labels for the
  acceptance sample. Result: 17/19 correct (89.5%). The labels were drafted
  with Claude's help from titles, hosts and explanations, then reviewed and
  confirmed by the owner.
- `routing_shadow_labelled.csv` — the owner's completed labels for the shadow
  set. Result: 10/11 correct (90.9%). It is evidence for threshold and recall
  only and is **not pooled** into the precision figure.

Acceptance rule, revised by the owner on 2026-11-18 and fixed before labelling:
at least 80% precision among the 19 owner-labelled auto-routed Drafts, i.e. at
least 16 of 19 correct. Report the result as a **count out of 19** (for example
`17/19`, with the percentage in brackets). Do not change the threshold after
seeing results.

After acceptance the two wrong Drafts (Cooking: *Chai, Coffee & Startup
Stories*; Tech: *Private Equity & Finance Dinner: AI in Practice*) were marked
`rejected` with the owner's reasons and audit entries. They were not deleted.
