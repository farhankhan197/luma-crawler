"""tests/test_spec007a_real_process_kill.py

Real operating-system process kill-and-resume verification (REQ-007A-01, AC-007A-02).
Uses a real subprocess spawned via subprocess.Popen, terminates it mid-run with proc.kill(),
verifies cursor persistence in SQLite, restarts a second real subprocess from the saved cursor,
and proves clean completion with zero duplicate rows.
"""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from django.conf import settings


@pytest.mark.django_db
def test_real_os_process_kill_and_resume():
    """AC-007A-02: Real OS process kill (SIGKILL/TerminateProcess) mid-crawl preserves cursor; second process resumes and completes."""
    scratch_dir = Path(settings.BASE_DIR) / "scratch"
    scratch_dir.mkdir(exist_ok=True)
    scratch_db = scratch_dir / "test_real_kill.sqlite3"
    if scratch_db.exists():
        scratch_db.unlink()

    # 1. Create scratch database with full schema by running migrations (never touching live db.sqlite3)
    env = dict(sys.modules["os"].environ)
    env["DATABASE_URL"] = f"sqlite:///{scratch_db.resolve()}"
    subprocess.run(
        [sys.executable, str(Path(settings.BASE_DIR) / "manage.py"), "migrate", "--noinput"],
        cwd=str(settings.BASE_DIR),
        env=env,
        check=True,
        capture_output=True,
    )

    conn = sqlite3.connect(scratch_db)

    # Clear application test rows from scratch db to ensure clean slate
    cols = [r[1] for r in conn.execute("PRAGMA table_info(lumacrawl_host)").fetchall()]
    if "past_events_scope" not in cols:
        conn.execute("ALTER TABLE lumacrawl_host ADD COLUMN past_events_scope varchar(10) DEFAULT NULL")
    run_cols = [r[1] for r in conn.execute("PRAGMA table_info(lumacrawl_crawlrun)").fetchall()]
    if "scope" not in run_cols:
        conn.execute("ALTER TABLE lumacrawl_crawlrun ADD COLUMN scope varchar(10) NOT NULL DEFAULT 'IN'")

    conn.execute("DELETE FROM lumacrawl_event")
    conn.execute("DELETE FROM lumacrawl_eventhost")
    conn.execute("DELETE FROM lumacrawl_crawltarget")
    conn.execute("DELETE FROM lumacrawl_host WHERE luma_id = 'cal-fixture-calendar-calendar'")

    cal_id = "cal-fixture-calendar-calendar"
    conn.execute(
        "INSERT INTO lumacrawl_host ("
        "luma_id, kind, slug, name, bio, avatar_url, website, social_links, "
        "raw_json, excluded, yield_score, timezone, past_events_complete, "
        "opt_out_reason, opted_out, cover_image_permission, past_events_scope"
        ") VALUES (?, 'calendar', 'fixture-calendar', 'Fixture Calendar', '', '', '', '{}', '{}', 0, 0.0, '', 0, '', 0, 'none', 'IN')",
        (cal_id,),
    )
    conn.execute(
        "INSERT INTO lumacrawl_crawltarget ("
        "url, kind, luma_id, status, priority, depth, attempts, "
        "country, source, cursor, cursor_resets"
        ") VALUES (?, 'calendar_history', ?, 'pending', -10, 1, 0, 'IN', 'discovered', '', 0)",
        (f"https://api.luma.com/calendar/get-items?calendar_api_id={cal_id}&period=past", cal_id),
    )
    conn.commit()
    conn.close()

    worker_script = scratch_dir / "backfill_worker_subprocess.py"
    assert worker_script.exists(), f"Worker script {worker_script} missing"

    # 2. Launch Worker 1 (Real OS Subprocess)
    proc1 = subprocess.Popen(
        [sys.executable, "-u", str(worker_script), str(scratch_db), "page1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    # 3. Wait for Worker 1 to reach mid-run checkpoint
    ready = False
    for line in iter(proc1.stdout.readline, ""):
        if "READY_FOR_KILL" in line:
            ready = True
            break
    assert ready is True, "Worker 1 failed to reach checkpoint"

    # 4. KILL Worker 1 with real OS kill (SIGKILL on Unix / TerminateProcess on Windows)
    proc1.kill()
    proc1.wait(timeout=5)

    # Real process termination proof: non-zero exit code
    assert proc1.returncode != 0, f"Expected non-zero returncode after kill, got {proc1.returncode}"

    # 5. Verify scratch database state after sudden process kill
    chk_conn = sqlite3.connect(scratch_db)
    chk_conn.row_factory = sqlite3.Row
    target_row = chk_conn.execute("SELECT * FROM lumacrawl_crawltarget WHERE luma_id = ?", (cal_id,)).fetchone()
    assert target_row["cursor"] == "cursor-calendar-2", f"Expected cursor-calendar-2, got {target_row['cursor']}"
    assert target_row["status"] != "done", "Target should not be done mid-run"

    host_row = chk_conn.execute("SELECT * FROM lumacrawl_host WHERE luma_id = ?", (cal_id,)).fetchone()
    assert host_row["past_events_complete"] == 0, "Host must not be complete after kill"

    p1_events = chk_conn.execute("SELECT count(*) as c FROM lumacrawl_event WHERE is_backfilled = 1").fetchone()["c"]
    assert p1_events > 0, "Page 1 events must be saved"
    chk_conn.close()

    # 6. Launch Worker 2 (Second Real Subprocess) on the exact same scratch database
    proc2 = subprocess.Popen(
        [sys.executable, "-u", str(worker_script), str(scratch_db), "resume"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    stdout2, stderr2 = proc2.communicate(timeout=60)

    assert proc2.returncode == 0, f"Worker 2 failed with code {proc2.returncode}: {stderr2}"
    assert "RESUME_COMPLETED" in stdout2

    # 7. Verify scratch database state after successful resumption to completion
    final_conn = sqlite3.connect(scratch_db)
    final_conn.row_factory = sqlite3.Row

    final_target = final_conn.execute("SELECT * FROM lumacrawl_crawltarget WHERE luma_id = ?", (cal_id,)).fetchone()
    assert final_target["status"] == "done"
    assert final_target["cursor"] == ""

    final_host = final_conn.execute("SELECT * FROM lumacrawl_host WHERE luma_id = ?", (cal_id,)).fetchone()
    assert final_host["past_events_complete"] == 1
    assert final_host["calendar_swept_at"] is not None

    total_events = final_conn.execute("SELECT count(*) as c FROM lumacrawl_event").fetchone()["c"]
    unique_events = final_conn.execute("SELECT count(DISTINCT luma_id) as c FROM lumacrawl_event").fetchone()["c"]
    assert total_events == unique_events, f"Duplicate events detected: {total_events} total vs {unique_events} unique"
    assert total_events > p1_events, "Page 2 events must have been appended"

    final_conn.close()
    if scratch_db.exists():
        scratch_db.unlink()
