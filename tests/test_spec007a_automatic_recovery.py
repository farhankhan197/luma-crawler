"""tests/test_spec007a_automatic_recovery.py

Tests automatic crash recovery on crawl_luma plain restart (REQ-007A-02).
Asserts that when a previous crawler process died abruptly:
1. The stale active_slot lock on the dead CrawlRun is cleared.
2. In-progress CrawlTarget records are reset to pending with cursors preserved.
3. A plain restart of crawl_luma starts successfully without manual intervention.
4. When an active crawler process is actually alive, crawl_luma refuses to start.
"""
import os
import pytest
from django.core.management import CommandError
from django.utils import timezone

from lumacrawl.management.commands.crawl_luma import Command
from lumacrawl.models import CrawlControl, CrawlRun, CrawlTarget, RunProfile
from lumacrawl.run_control import process_identity_token


@pytest.mark.django_db
def test_crawl_luma_auto_recovers_dead_process_run_and_in_progress_targets():
    RunProfile.objects.get_or_create(
        slug="quick_refresh",
        defaults={"name": "Quick Refresh", "enabled": True},
    )
    control = CrawlControl.get_solo()
    control.state = CrawlControl.STATE_STOPPED
    control.save()

    # Create stale run with a guaranteed dead PID (e.g. 99999999)
    stale_run = CrawlRun.objects.create(
        status=CrawlRun.STATUS_RUNNING,
        active_slot=1,
        process_id=99999999,
        process_identity="dead_token",
        heartbeat_at=timezone.now(),
        events=["Started before crash."],
    )

    # Create target left in-progress at crash time
    target = CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-test&period=past&pagination_limit=20",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-test",
        status=CrawlTarget.STATUS_IN_PROGRESS,
        cursor="eyJzdiI6InRlc3RfY3Vyc29yIn0",
        cursor_resets=0,
        depth=0,
    )

    cmd = Command()
    # Plain restart without passing crawl_run_id
    new_run = cmd._get_or_create_run({"crawl_run_id": None})

    # Assert stale run was released
    stale_run.refresh_from_db()
    assert stale_run.active_slot is None
    assert stale_run.status == CrawlRun.STATUS_STOPPED
    assert any("recovered automatically" in e for e in stale_run.events)

    # Assert in-progress target was reset to pending with cursor preserved
    target.refresh_from_db()
    assert target.status == CrawlTarget.STATUS_PENDING
    assert target.cursor == "eyJzdiI6InRlc3RfY3Vyc29yIn0"
    assert target.cursor_resets == 0

    # Assert new run is active
    assert new_run.pk != stale_run.pk
    assert new_run.active_slot == 1
    assert new_run.status == CrawlRun.STATUS_RUNNING


@pytest.mark.django_db
def test_crawl_luma_refuses_when_active_process_is_alive():
    RunProfile.objects.get_or_create(
        slug="quick_refresh",
        defaults={"name": "Quick Refresh", "enabled": True},
    )
    my_pid = os.getpid()
    my_identity = process_identity_token(my_pid)

    live_run = CrawlRun.objects.create(
        status=CrawlRun.STATUS_RUNNING,
        active_slot=1,
        process_id=my_pid,
        process_identity=my_identity,
        heartbeat_at=timezone.now(),
        events=["Actively running."],
    )

    cmd = Command()
    with pytest.raises(CommandError) as exc_info:
        cmd._get_or_create_run({"crawl_run_id": None})

    assert "A crawl is already active" in str(exc_info.value)
    assert f"PID {my_pid}" in str(exc_info.value)

    # Clean up
    live_run.active_slot = None
    live_run.status = CrawlRun.STATUS_STOPPED
    live_run.save()
