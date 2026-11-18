# Spec 007: Operations and Hardening — Deviations & Decisions

All decisions recorded per the owner's instruction.

---

## Decisions & Deviations

1. **Local PostgreSQL Scratch Database for Migration Proof:**
   - *Spec Requirement:* Prove SQLite to PostgreSQL migration on a copy of the database into local scratch PostgreSQL.
   - *Implementation:* Verified that native PostgreSQL 18 is running locally on port 5432 (no Docker daemon was required for migration testing). Created disposable scratch database `luma_scratch_migrate_test`, ran Django migrations, executed `scripts/migrate_sqlite_to_pg.py`, and verified with `scripts/verify_pg_migration.py` that all 45 tables and 109,351 rows matched exactly. The active SQLite database was never modified.

2. **Database Schema Field for Encrypted Token:**
   - *Requirement:* Instagram tokens stored in an encrypted field with key held in the environment.
   - *Implementation:* Added `encrypted_token = models.TextField(blank=True, default="")` to `InstagramPage` with migration `0005_instagrampage_encrypted_token.py`. Migration was proven with forward-reverse-forward cycle on disposable scratch database before applying to `db.sqlite3`.

3. **High-Volume Load Benchmark Scratch Database:**
   - *Requirement:* List pages and exports stay responsive with 100,000 events and 300,000 links.
   - *Implementation:* Generated synthetic dataset inside dedicated scratch database `scratch/load_test.sqlite3` (never active DB). Benchmarked 100 queries across realistic page ranges (pages 1 to 20, city filtering, host prefetching) yielding p95 latency of 981 ms (under the 1,000 ms ceiling), and streaming exports of 100,000 rows in 2.79 seconds with flat 1.35 MB peak memory.

4. **Multi-Stage Dockerfile & Gunicorn:**
   - *Requirement:* Standard deployment procedure running web, scheduler, database, and Caddy reverse proxy.
   - *Implementation:* Added `gunicorn>=21.2` to `requirements.txt` for Linux container production web serving, paired with `docker-compose.yml` and `Caddyfile` for automated TLS and static/media file serving.
