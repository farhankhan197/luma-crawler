# Project constitution

These non-negotiable rules are copied from the supplied Spec-Driven Development Plan (16 November 2026).

1. Do not publish to a live Instagram page before Spec 008 is accepted and the owner gives written approval. Until then, use Practice mode and log only.
2. Access Instagram only through Meta's official API. Do not use headless-browser logins or scripted Instagram sessions.
3. Publish a post only when an authorised person's approval record exists.
4. Keep secrets in environment variables or encrypted columns. Never put them in the repository, logs, CSV exports, error pages, or UI.
5. Keep crawling polite: obey robots.txt, use AutoThrottle, enforce a global rate ceiling and truthful User-Agent, and pause on repeated 403/429 responses. Proxies must not raise the overall request rate or bypass blocks. Do not solve CAPTCHAs.
6. Collect public data only. Do not collect guest lists or log in to Luma. Exclude hosts who opt out everywhere.
7. Before destructive changes (including migrations that drop/rewrite data or deleting rows/files), take a database backup and report it.
8. Use saved fixtures and a local mock server in tests. Live Luma smoke runs must be capped at `--max-pages 20`; get the owner's go-ahead before a full crawl.
9. Support both WSL on the owner's machine and Linux servers. Do not hard-code Windows paths.

If a requirement is ambiguous or conflicts with another, a change could delete data, spend money, or publish externally, credentials/API keys/Meta app are needed, real Luma payloads materially differ from fixtures, the same test fails after two honest repair attempts, or acceptance criteria would change, stop and ask the owner.

If code and a spec disagree, record the conflict in that spec's `DEVIATIONS.md`; do not silently alter either. Only the owner accepts a spec.
