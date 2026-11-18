# Routing sample files

- `routing_sample.csv` — **smoke test only**, not the acceptance sample. It holds
  50 real India events with the agent's proposed labels and is used to check
  that scoring and routing run end to end. Its accuracy figure is not evidence.
- `routing_review.csv` — the **acceptance sample**. It holds the auto-routed
  Draft population (event title, host, page, score and explanation) with blank
  `owner_label` and `reason` columns for the owner to fill in.

Acceptance rule, fixed before the owner-labelled rerun: at least 80% precision
among auto-routed events, measured on at least 30 owner-labelled auto-routed
events. Do not change the threshold after seeing results.
