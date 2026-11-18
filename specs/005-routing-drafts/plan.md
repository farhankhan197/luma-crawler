# Spec 005 plan

1. Models and migration: Category, PageCategory, RoutingRule, RoutingDecision,
   Template, SettingsVersion, Post, BlocklistKeyword; Event flags
   (`never_promote`, `spotlight`, `review_dismissed`); Host
   `cover_image_permission`; InstagramPage routing settings.
2. Seed command: all known Luma category slugs, launch mapping for Tech/AI and
   Food & Drink/cooking, placeholder pages, neutral templates, RoutingConfig.
3. Pure scoring module with editable weights and thresholds and an explanation.
4. `route_events` eligibility, decision bands, page cap, recurring policy,
   dry run, decisions, drafts.
5. Caption, alt-text and image rendering with bundled fonts and original
   graphics only.
6. Permissions and pages: Categories, Needs review, Routing rules, Templates,
   Blocklists and opt-outs, with audit entries.
7. Labelled sample generator and accuracy test.
8. Backup, migrate, seed, dry run, real routing (drafts only), report.
