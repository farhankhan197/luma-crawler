"""Acceptance tests for run lifecycle, process launch, and scheduler control."""

from datetime import timedelta
import os
from unittest.mock import Mock, patch

import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from scrapy.exceptions import IgnoreRequest

from accounts.models import AuditLog, InstagramPage, PageMembership
from lumacrawl.models import CrawlControl, CrawlRun, CrawlTarget, RunProfile
from lumacrawl.run_control import (
    check_dead_run_processes,
    process_launch_options,
    process_identity_token,
    process_is_alive,
    resume_run,
    start_run,
    pause_run,
    stop_run,
)


class RunLifecycleTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="run-admin", email="admin@site.test", password="pw")
        self.admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.profile = RunProfile.objects.get(slug="quick_refresh")

    def test_four_run_profiles_are_available_as_data(self):
        """AC-003-03: the four supported crawl profiles are seeded in the database."""
        self.assertEqual(
            set(RunProfile.objects.values_list("slug", flat=True)),
            {"full_sweep", "quick_refresh", "host_catch_up", "manual_queue"},
        )
        self.assertEqual(RunProfile.objects.get(slug="quick_refresh").options["only"], "event_pages")
        self.assertEqual(RunProfile.objects.get(slug="manual_queue").options["only"], "manual_queue")

    def test_linux_run_uses_new_session(self):
        """AC-003-02: Linux and WSL run processes detach with a new session."""
        self.assertEqual(process_launch_options("linux"), {"start_new_session": True})
        self.assertEqual(process_launch_options("darwin"), {"start_new_session": True})

    def test_windows_run_uses_detached_creation_flags(self):
        """AC-003-02: Windows uses detached process creation flags."""
        import subprocess

        options = process_launch_options("win32")
        self.assertEqual(
            options["creationflags"],
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200),
        )

    def test_process_identity_distinguishes_pid_reuse(self):
        """AC-003-03: PID checks include an OS process-start identity."""
        identity = process_identity_token(os.getpid())
        self.assertTrue(identity)
        self.assertTrue(process_is_alive(os.getpid(), identity))
        self.assertFalse(process_is_alive(os.getpid(), "different-process-start"))

    @patch("lumacrawl.run_control.subprocess.Popen")
    @patch("lumacrawl.run_control.sys.platform", "win32")
    def test_start_launches_crawl_and_audits_owner(self, popen):
        """AC-003-04: Start creates a separate process and records the actor."""
        popen.return_value = Mock(pid=7421)
        run = start_run(actor=self.admin, profile_slug=self.profile.slug)
        self.assertEqual(run.status, CrawlRun.STATUS_QUEUED)
        self.assertEqual(run.active_slot, 1)
        self.assertEqual(run.started_by, self.admin)
        self.assertEqual(run.process_id, 7421)
        self.assertEqual(popen.call_args.kwargs["creationflags"], process_launch_options("win32")["creationflags"])
        self.assertEqual(AuditLog.objects.get(action="crawler.run_started").actor, self.admin)

    @patch("lumacrawl.run_control.subprocess.Popen", side_effect=OSError("mock spawn failure"))
    def test_failed_process_launch_releases_database_slot(self, popen):
        """AC-003-04: a failed detached launch releases the active-run slot."""
        with self.assertRaises(ValidationError):
            start_run(actor=self.admin, profile_slug=self.profile.slug)
        self.assertFalse(CrawlRun.objects.filter(active_slot=1).exists())
        self.assertEqual(CrawlRun.objects.get().status, CrawlRun.STATUS_FAILED)

    @patch("lumacrawl.management.commands.crawl_luma.subprocess.run")
    def test_crawl_command_attaches_to_the_existing_platform_run(self, run_process):
        """AC-003-04: the detached command attaches to its run instead of creating a second."""
        run_process.return_value = Mock(returncode=0)
        run = CrawlRun.objects.create(
            profile=self.profile,
            started_by=self.admin,
            status=CrawlRun.STATUS_QUEUED,
            active_slot=1,
            heartbeat_at=timezone.now(),
        )
        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
        call_command(
            "crawl_luma",
            crawl_run_id=run.pk,
            max_depth=10,
            max_pages=0,
            city="",
            only="event_pages",
            dry_run=False,
        )
        run.refresh_from_db()
        self.assertEqual(CrawlRun.objects.count(), 1)
        self.assertEqual(run.status, CrawlRun.STATUS_COMPLETED)
        self.assertIsNone(run.active_slot)

    @patch("lumacrawl.run_control.subprocess.Popen")
    def test_pause_resume_stop_are_audited_and_release_only_at_exit(self, popen):
        """AC-003-01, 05: controls update state and keep the active slot until exit."""
        popen.return_value = Mock(pid=7422)
        run = start_run(actor=self.admin, profile_slug=self.profile.slug)
        pause_run(run_id=run.pk, actor=self.admin, reason="Owner requested pause")
        run.refresh_from_db()
        self.assertEqual(run.status, CrawlRun.STATUS_PAUSED)
        self.assertEqual(run.active_slot, 1)
        control = CrawlControl.objects.get(pk=1)
        self.assertEqual(control.state, CrawlControl.STATE_PAUSED)
        self.assertEqual(control.pause_reason, "Owner requested pause")

        resume_run(run_id=run.pk, actor=self.admin)
        run.refresh_from_db()
        self.assertEqual(run.status, CrawlRun.STATUS_RUNNING)
        self.assertEqual(CrawlControl.objects.get(pk=1).state, CrawlControl.STATE_RUNNING)

        stop_run(run_id=run.pk, actor=self.admin)
        run.refresh_from_db()
        self.assertEqual(run.status, CrawlRun.STATUS_RUNNING)
        self.assertEqual(run.active_slot, 1)
        self.assertEqual(CrawlControl.objects.get(pk=1).state, CrawlControl.STATE_STOPPED)
        self.assertTrue(AuditLog.objects.filter(action="crawler.run_paused").exists())
        self.assertTrue(AuditLog.objects.filter(action="crawler.run_resumed").exists())
        self.assertTrue(AuditLog.objects.filter(action="crawler.run_stop_requested").exists())

    @patch("lumacrawl.management.commands.crawl_luma.subprocess.run")
    def test_crawl_luma_start_recovers_interrupted_run_and_orphaned_targets(self, run_process):
        """AC-003: Plain crawl_luma start automatically recovers an interrupted run and resets orphaned targets."""
        run_process.return_value = Mock(returncode=0)

        # 1. Setup a stale/interrupted run with dead PID and expired heartbeat
        now = timezone.now()
        stale_run = CrawlRun.objects.create(
            profile=self.profile,
            started_by=self.admin,
            status=CrawlRun.STATUS_RUNNING,
            active_slot=1,
            process_id=9999999,
            process_identity="fake-dead-token",
            heartbeat_at=now - timedelta(hours=1),
            started_at=now - timedelta(hours=1),
        )
        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)

        # 2. Setup orphaned in-progress targets
        t1 = CrawlTarget.objects.create(
            url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-rec1&period=past",
            kind=CrawlTarget.KIND_CALENDAR_HISTORY,
            status=CrawlTarget.STATUS_IN_PROGRESS,
        )
        t2 = CrawlTarget.objects.create(
            url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-rec2&period=past",
            kind=CrawlTarget.KIND_CALENDAR_HISTORY,
            status=CrawlTarget.STATUS_IN_PROGRESS,
        )

        # 3. Call plain crawl_luma start (no scripts, default management command invocation)
        call_command(
            "crawl_luma",
            max_depth=10,
            max_pages=0,
            city="",
            only="calendars",
            dry_run=False,
        )

        # 4. Verify stale run was marked stopped and slot released
        stale_run.refresh_from_db()
        self.assertEqual(stale_run.status, CrawlRun.STATUS_STOPPED)
        self.assertIsNone(stale_run.active_slot)
        self.assertIsNotNone(stale_run.finished_at)
        self.assertTrue(any("Run recovered automatically on restart" in evt for evt in (stale_run.events or [])))

        # 5. Verify orphaned in-progress targets were reset to pending
        t1.refresh_from_db()
        t2.refresh_from_db()
        self.assertEqual(t1.status, CrawlTarget.STATUS_PENDING)
        self.assertEqual(t2.status, CrawlTarget.STATUS_PENDING)
        self.assertEqual(CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS).count(), 0)

        # 6. Verify fresh run was created, attached, and finished cleanly
        fresh_run = CrawlRun.objects.exclude(pk=stale_run.pk).get()
        self.assertEqual(fresh_run.status, CrawlRun.STATUS_COMPLETED)
        self.assertIsNone(fresh_run.active_slot)

    def test_scheduler_marks_dead_stale_run_failed(self):
        """AC-003-03: a dead process is failed once its heartbeat exceeds two minutes."""
        now = timezone.now()
        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
        run = CrawlRun.objects.create(
            status=CrawlRun.STATUS_RUNNING,
            active_slot=1,
            process_id=999999,
            heartbeat_at=now - timedelta(seconds=121),
        )
        with patch("lumacrawl.run_control.process_is_alive", return_value=False):
            failed = check_dead_run_processes(now=now)
        run.refresh_from_db()
        self.assertEqual(failed, [run.pk])
        self.assertEqual(run.status, CrawlRun.STATUS_FAILED)
        self.assertIsNone(run.active_slot)
        self.assertTrue(AuditLog.objects.filter(action="crawler.run_failed").exists())

    def test_scheduler_preserves_live_process_even_with_old_heartbeat(self):
        """AC-003-03: an old heartbeat does not fail a process that is still alive."""
        now = timezone.now()
        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
        run = CrawlRun.objects.create(
            status=CrawlRun.STATUS_RUNNING,
            active_slot=1,
            process_id=7423,
            heartbeat_at=now - timedelta(minutes=3),
        )
        with patch("lumacrawl.run_control.process_is_alive", return_value=True):
            self.assertEqual(check_dead_run_processes(now=now), [])
        run.refresh_from_db()
        self.assertEqual(run.status, CrawlRun.STATUS_RUNNING)

    def test_scheduler_writes_its_own_heartbeat(self):
        """AC-003-03: run_scheduler refreshes the Health heartbeat on every tick."""
        call_command("run_scheduler", once=True, interval=1)
        self.assertIsNotNone(CrawlControl.objects.get(pk=1).scheduler_heartbeat_at)


class SpiderControlTests(TestCase):
    def test_paused_control_prevents_target_claims(self):
        """AC-003-01: the spider checks persisted control before claiming targets."""
        run = CrawlRun.objects.create(status=CrawlRun.STATUS_PAUSED, active_slot=1)
        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_PAUSED)
        target = CrawlTarget.objects.create(url="https://luma.com/pending-event", kind=CrawlTarget.KIND_EVENT)

        from crawler.spiders.luma import LumaSpider

        spider = LumaSpider(crawl_run_id=run.pk)
        self.assertEqual(list(spider._claim_and_yield_batch()), [])
        target.refresh_from_db()
        self.assertEqual(target.status, CrawlTarget.STATUS_PENDING)


@pytest.mark.django_db
def test_scraper_run_routes_require_operator_permission(client):
    """AC-003-04: run pages are protected by the centralized permission table."""
    viewer = User.objects.create_user(username="run-viewer", password="pw")
    page = InstagramPage.objects.create(name="Viewer page", slug="viewer-page")
    PageMembership.objects.create(user=viewer, page=page, role="Viewer")
    client.force_login(viewer)
    response = client.get("/scraper/runs/")
    assert response.status_code == 403


@pytest.mark.django_db
def test_scraper_operator_can_open_runs_page(client):
    """AC-003-04: a Scraper Operator can open the run UI."""
    operator = User.objects.create_user(username="scraper-operator", password="pw")
    operator.groups.add(Group.objects.get_or_create(name="Scraper Operator")[0])
    client.force_login(operator)
    response = client.get("/scraper/runs/")
    assert response.status_code == 200
    assert b"Start a crawl" in response.content


class BlockPauseTests(TestCase):
    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_repeated_block_persists_pause_and_emails_admin(self):
        """AC-003-09: repeated 429 pauses the run, stores a reason, and alerts Admin."""
        admin = User.objects.create_user(username="block-admin", email="admin@site.test", password="pw")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)
        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
        target = CrawlTarget.objects.create(url="https://luma.com/blocked", kind=CrawlTarget.KIND_EVENT)
        crawler = Mock()
        from crawler.middlewares import BlockDetectorMiddleware

        middleware = BlockDetectorMiddleware(crawler)
        request = Mock(url=target.url, meta={})
        response = Mock(status=429, body=b"", url=target.url)
        with patch("crawler.middlewares.time.sleep"):
            for _ in range(3):
                with self.assertRaises(IgnoreRequest):
                    middleware.process_response(request, response, Mock(crawl_run_id=run.pk))

        run.refresh_from_db()
        control = CrawlControl.objects.get(pk=1)
        self.assertEqual(run.status, CrawlRun.STATUS_PAUSED)
        self.assertEqual(control.state, CrawlControl.STATE_PAUSED)
        self.assertTrue(control.pause_reason)
        self.assertEqual(mail.outbox[0].to, [admin.email])
