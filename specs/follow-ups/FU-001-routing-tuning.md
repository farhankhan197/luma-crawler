# FU-001 — Routing tuning proposals (separate from Spec 005)

Status: **proposed only, not applied**. Opened 2026-11-18 after Spec 005
acceptance. No scoring, thresholds, weights or mappings have been changed.

## Evidence from the owner-labelled CSVs

Acceptance sample (`tests/fixtures/routing_review_labelled.csv`, 19 auto-routed
Drafts):

| Page | Correct | Wrong | Precision |
|---|---|---|---|
| Tech | 17 | 1 | 17/18 (94.4%) |
| Cooking | 0 | 1 | 0/1 |
| **All** | **17** | **2** | **17/19 (89.5%)** |

Shadow sample (`tests/fixtures/routing_shadow_labelled.csv`, 11 events from the
45-point review band, excluded from precision):

| Page | Correct | Wrong | Precision |
|---|---|---|---|
| Tech | 10 | 0 | 10/10 |
| Cooking | 0 | 1 | 0/1 |
| **All** | **10** | **1** | **10/11 (90.9%)** |

The relevant errors:

- *Chai, Coffee & Startup Stories* — Cooking, score 90. Matched title `coffee`
  +30, title `chai` +30, description `coffee` +15, description `chai` +15. Owner:
  "Startup networking event; 'chai'/'coffee' are just the setting, not food
  content."
- *Private Equity & Finance Dinner: AI in Practice* — Tech, score 60. Matched
  title `ai` +30, description `ai` +15, description `agents` +15. Owner:
  "Primarily a private equity / finance dinner; AI is only the discussion
  topic."
- Same event — Cooking, score 45 in the shadow set. Matched title `dinner` +30,
  description `dinner` +15. Owner: "Would have been wrong on Cooking: finance
  dinner, 'dinner' is not a food event."

## Proposal A — tighten Food & Drink matching

Goal: an event whose only food signal is a beverage or a meal setting must not
reach the routed band.

Evidence: Cooking is 0/2 across both labelled sets. Both misses come from
`chai`/`coffee` (90) and `dinner` (45) being treated as sufficient food intent.
The Chai event used two ambiguous terms, so the rule must cover an
**ambiguous-only set**, not just a literal single keyword.

Options to evaluate (choose one, or combine):

1. Treat `chai`, `coffee`, `dinner` (and similar beverage/setting terms) as
   weak signals that cannot contribute to the routed band unless a stronger
   food-intent term is also present (`cooking`, `food`, `culinary`, `tasting`,
   `recipe`, `brunch`, `baking`, `chef`, etc.).
2. Cap the total contribution of weak food terms below the routed threshold, so
   they can still push an event into review but never auto-route it.
3. Require at least one title keyword from the strong food-intent list before
   routing to Cooking.

Validation before any real drafts: replay both labelled CSVs and confirm the
Chai and dinner rows no longer route to Cooking, while genuine food events
still route. A fresh owner-labelled sample is required before accepting any
option.

## Proposal B — should the Tech/AI threshold drop below 60?

Evidence: all Tech rows at 60 or above are 17/18 correct. The 45-point shadow
sample is 10/10 correct on Tech, which suggests lower-scoring Tech events may
still be usable. However:

- The shadow set is a sample of the 45 band (ordered by start date then database
  ID), not the whole band and not the whole review population.
- No events below 45 were labelled, so recall below 45 is unknown.
- Several 45-point Tech rows are borderline (meetups and summits accepted as
  Tech community), and the one Tech error at 60 was `AI` used as a secondary
  discussion topic, which a lower threshold does not fix and may repeat.

Options to evaluate:

1. Keep 60 globally until a fresh labelled sample covers 30–59 for Tech.
2. Trial a Tech-only threshold of 45, with the routed set reviewed and labelled
   before any drafts are created.
3. Leave thresholds unchanged and rely on manual review for the 30–59 band.

Do not lower the threshold for Food & Drink on current evidence.

## Gate

Both proposals require owner approval. Until then: no tuning, no Draft creation
or deletion, no crawling, no publishing, and no Instagram code or credentials.
