"""Process and state coordination for scraper runs."""

from __future__ import annotations

import errno
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from accounts.permissions import can
from accounts.services import audit
from lumacrawl.models import CrawlControl, CrawlRun, RunProfile


class RunAlreadyActive(ValidationError):
    """Raised when the database already has an active crawler process."""


def _python_executable() -> str:
    """Return console python.exe when invoked from pythonw.exe so child Scrapy processes have valid stdio."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.exists():
            return str(candidate)
    return sys.executable


def process_launch_options(platform_name: str | None = None) -> dict:
    platform_name = platform_name or sys.platform
    if platform_name.startswith("win"):
        detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        return {"creationflags": detached | new_group}
    return {"start_new_session": True}


def process_identity_token(pid: int | None) -> str:
    if not pid:
        return ""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class FileTime(ctypes.Structure):
            _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(FileTime),
            ctypes.POINTER(FileTime),
            ctypes.POINTER(FileTime),
            ctypes.POINTER(FileTime),
        ]
        kernel32.GetProcessTimes.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ""
        creation = FileTime()
        exit_time = FileTime()
        kernel = FileTime()
        user = FileTime()
        try:
            if not kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_time),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                return ""
            return str((creation.high << 32) | creation.low)
        finally:
            kernel32.CloseHandle(handle)

    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.exists():
        try:
            contents = stat_path.read_text(encoding="ascii")
            fields_after_command = contents[contents.rfind(")") + 2 :].split()
            return fields_after_command[19]
        except (OSError, IndexError):
            return ""
    return ""


def process_is_alive(pid: int | None, expected_identity: str = "") -> bool:
    if not pid:
        return False

    try:
        import psutil

        if not psutil.pid_exists(pid):
            return False
        try:
            proc = psutil.Process(pid)
            if not proc.is_running() or proc.status() == getattr(psutil, "STATUS_ZOMBIE", "zombie"):
                return False
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False
        if expected_identity:
            current_identity = process_identity_token(pid)
            return current_identity == expected_identity
        return True
    except ImportError:
        pass

    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            # 259 is STILL_ACTIVE
            if exit_code.value != 259:
                return False
        finally:
            kernel32.CloseHandle(handle)
        if expected_identity:
            current_identity = process_identity_token(pid)
            return current_identity == expected_identity
        return True

    try:
        os.kill(pid, 0)
        alive = True
    except PermissionError:
        alive = True
    except ProcessLookupError:
        return False
    except OSError as exc:
        alive = exc.errno != errno.ESRCH
    if not alive:
        return False
    if expected_identity:
        current_identity = process_identity_token(pid)
        return current_identity == expected_identity
    return True


def _append_event(run: CrawlRun, message: str) -> None:
    events = list(run.events or [])
    events.append(f"{timezone.localtime().strftime('%Y-%m-%d %H:%M:%S %Z')}: {message}")
    run.events = events[-100:]
    run.heartbeat_at = timezone.now()
    run.save(update_fields=["events", "heartbeat_at"])


def _control() -> CrawlControl:
    return CrawlControl.get_solo()


def _require_run_permission(actor) -> None:
    if actor is not None and not can(actor, "run_scraper"):
        raise PermissionDenied


def start_run(*, actor, profile_slug: str) -> CrawlRun:
    _require_run_permission(actor)
    profile = RunProfile.objects.get(slug=profile_slug, enabled=True)
    now = timezone.now()
    control = _control()
    try:
        with transaction.atomic():
            if CrawlRun.objects.filter(active_slot=1).exists():
                raise RunAlreadyActive("A crawl is already active. Wait for it to finish or stop it first.")
            from django.conf import settings
            default_scope = getattr(settings, "CRAWLER_SCOPE", "IN")
            run = CrawlRun.objects.create(
                profile=profile,
                started_by=actor,
                status=CrawlRun.STATUS_QUEUED,
                scope=default_scope,
                active_slot=1,
                heartbeat_at=now,
                stats={"pages_fetched": 0, "events_new": 0, "events_changed": 0, "hosts_discovered": 0, "blocks_hit": 0},
                events=[],
            )
            control.state = CrawlControl.STATE_RUNNING
            control.pause_reason = ""
            control.save(update_fields=["state", "pause_reason", "updated_at"])
            _append_event(run, f"{profile.name} run queued.")
            audit("crawler.run_started", actor=actor, target=run, metadata={"profile": profile.slug})
    except IntegrityError as exc:
        raise RunAlreadyActive("A crawl is already active. Wait for it to finish or stop it first.") from exc
    except OperationalError as exc:
        if CrawlRun.objects.filter(active_slot=1).exists():
            raise RunAlreadyActive("A crawl is already active. Wait for it to finish or stop it first.") from exc
        raise

    options = profile.options or {}
    command = [
        _python_executable(),
        str(Path(settings.BASE_DIR) / "manage.py"),
        "crawl_luma",
        "--crawl-run-id",
        str(run.pk),
    ]
    for option in ("max_depth", "max_pages", "city", "only", "dry_run", "request_budget", "delay", "scope", "online_event_rule"):
        if option in options:
            if option == "dry_run":
                if options[option]:
                    command.append("--dry-run")
            else:
                command.extend([f"--{option.replace('_', '-')}", str(options[option])])
    environment = os.environ.copy()
    environment["SCRAPY_SETTINGS_MODULE"] = "crawler.settings"
    environment["PYTHONUNBUFFERED"] = "1"

    log_dir = Path(settings.BASE_DIR) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / f"crawl_run_{run.pk}.log", "a", encoding="utf-8")
    try:
        process = subprocess.Popen(
            command,
            cwd=str(settings.BASE_DIR),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            close_fds=True,
            **process_launch_options(),
        )
    except OSError as exc:
        finish_run(run_id=run.pk, status=CrawlRun.STATUS_FAILED, message="The crawler process could not start.")
        raise ValidationError("The crawler process could not be started.") from exc
    finally:
        log_file.close()

    CrawlRun.objects.filter(pk=run.pk, active_slot=1).update(
        process_id=process.pid,
        process_started_at=timezone.now(),
        process_identity=process_identity_token(process.pid),
        heartbeat_at=timezone.now(),
    )
    return CrawlRun.objects.get(pk=run.pk)


def pause_run(*, run_id: int, actor, reason: str = "Paused by an operator.") -> CrawlRun:
    _require_run_permission(actor)
    with transaction.atomic():
        run = CrawlRun.objects.select_for_update().get(pk=run_id, active_slot=1)
        control = _control()
        run.status = CrawlRun.STATUS_PAUSED
        _append_event(run, reason)
        run.save(update_fields=["status", "events", "heartbeat_at"])
        control.state = CrawlControl.STATE_PAUSED
        control.pause_reason = reason[:500]
        control.save(update_fields=["state", "pause_reason", "updated_at"])
        audit("crawler.run_paused", actor=actor, target=run, metadata={"reason": reason[:120]})
    return run


def resume_run(*, run_id: int, actor) -> CrawlRun:
    _require_run_permission(actor)
    with transaction.atomic():
        run = CrawlRun.objects.select_for_update().get(pk=run_id, active_slot=1, status=CrawlRun.STATUS_PAUSED)
        control = _control()
        run.status = CrawlRun.STATUS_RUNNING
        _append_event(run, "Run resumed.")
        run.save(update_fields=["status", "events", "heartbeat_at"])
        control.state = CrawlControl.STATE_RUNNING
        control.pause_reason = ""
        control.save(update_fields=["state", "pause_reason", "updated_at"])
        audit("crawler.run_resumed", actor=actor, target=run)
    return run


def pause_for_block(*, run_id: int | None, reason: str) -> None:
    control = _control()
    control.state = CrawlControl.STATE_PAUSED
    control.pause_reason = reason[:500]
    control.save(update_fields=["state", "pause_reason", "updated_at"])

    run = None
    if run_id is not None:
        run = CrawlRun.objects.filter(pk=run_id, active_slot=1).first()
        if run:
            run.status = CrawlRun.STATUS_PAUSED
            _append_event(run, f"Crawl paused after a block signal: {reason}")
            run.save(update_fields=["status", "events", "heartbeat_at"])
            audit("crawler.run_paused", target=run, metadata={"reason": reason[:120], "source": "block_signal"})

    from django.contrib.auth.models import User

    recipients = list(
        User.objects.filter(groups__name="Admin", is_active=True)
        .exclude(email="")
        .values_list("email", flat=True)
        .distinct()
    )
    if recipients:
        send_mail(
            subject="Luma crawl paused after a block response",
            message=f"The Luma crawler paused after {reason}. Review the run before resuming.",
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"),
            recipient_list=recipients,
            fail_silently=True,
        )


def increment_block_count(run_id: int | None) -> None:
    if not run_id:
        return
    run = CrawlRun.objects.filter(pk=run_id, active_slot=1).first()
    if run:
        run.stats = {**(run.stats or {}), "blocks_hit": (run.stats or {}).get("blocks_hit", 0) + 1}
        run.heartbeat_at = timezone.now()
        run.save(update_fields=["stats", "heartbeat_at"])


def stop_run(*, run_id: int, actor) -> CrawlRun:
    _require_run_permission(actor)
    with transaction.atomic():
        run = CrawlRun.objects.select_for_update().get(pk=run_id, active_slot=1)
        control = _control()
        control.state = CrawlControl.STATE_STOPPED
        control.pause_reason = ""
        control.save(update_fields=["state", "pause_reason", "updated_at"])
        _append_event(run, "Stop requested; the crawler will finish in-flight requests first.")
        audit("crawler.run_stop_requested", actor=actor, target=run)
    return run


def finish_run(*, run_id: int, status: str, message: str = "Run finished.") -> CrawlRun:
    if status not in {CrawlRun.STATUS_COMPLETED, CrawlRun.STATUS_FAILED, CrawlRun.STATUS_STOPPED}:
        raise ValueError("finish_run requires a terminal status.")
    with transaction.atomic():
        run = CrawlRun.objects.select_for_update().get(pk=run_id)
        if run.active_slot == 1:
            run.status = status
            run.active_slot = None
            run.finished_at = timezone.now()
            _append_event(run, message)
            run.save(update_fields=["status", "active_slot", "finished_at", "events", "heartbeat_at"])
        if not CrawlRun.objects.filter(active_slot=1).exists():
            control = _control()
            control.state = CrawlControl.STATE_STOPPED
            control.pause_reason = ""
            control.save(update_fields=["state", "pause_reason", "updated_at"])
    if run.finished_at and not run.report_sent_at:
        send_run_report(run)
    if status == CrawlRun.STATUS_FAILED:
        audit("crawler.run_failed", target=run, metadata={"reason": (message or "")[:120]})
        try:
            from lumacrawl.alerts import KIND_RUN_FAILED, send_alert
            send_alert(
                kind=KIND_RUN_FAILED,
                title=f"Crawl run #{run.pk} failed",
                message=message or "Crawl run failed.",
                metadata={"run_id": run.pk, "profile": run.profile.slug if run.profile else None},
            )
        except Exception:
            pass
    return run


def send_run_report(run: CrawlRun) -> None:
    from django.contrib.auth.models import User

    recipients = list(
        User.objects.filter(groups__name__in=["Admin", "Scraper Operator"], is_active=True)
        .exclude(email="").values_list("email", flat=True).distinct()
    )
    if recipients:
        sent = send_mail(
            subject=f"Luma crawl report: run #{run.pk}",
            message=run.report_text,
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"),
            recipient_list=recipients,
            fail_silently=True,
        )
        if sent:
            CrawlRun.objects.filter(pk=run.pk, report_sent_at__isnull=True).update(report_sent_at=timezone.now())


def update_run_stats(run_id: int, *, pages_fetched=0, events_new=0, events_changed=0, events_cancelled=0, hosts_discovered=0, items_truncated=0, items_dropped=0):
    run = CrawlRun.objects.filter(pk=run_id, active_slot=1).only("stats").first()
    if not run:
        return
    stats = run.stats or {}
    stats.update({
        "pages_fetched": pages_fetched,
        "events_new": events_new,
        "events_changed": events_changed,
        "events_cancelled": events_cancelled,
        "hosts_discovered": hosts_discovered,
        "items_truncated": items_truncated,
        "items_dropped": items_dropped,
    })
    CrawlRun.objects.filter(pk=run_id, active_slot=1).update(
        stats=stats, heartbeat_at=timezone.now()
    )


def check_dead_run_processes(*, now=None, timeout_seconds: int = 110) -> list[int]:
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=timeout_seconds)
    failed_ids = []
    for candidate in CrawlRun.objects.filter(active_slot=1).only(
        "id", "status", "process_id", "process_identity", "heartbeat_at", "started_at"
    ):
        heartbeat = candidate.heartbeat_at or candidate.started_at
        if heartbeat > cutoff or process_is_alive(candidate.process_id, candidate.process_identity):
            continue
        with transaction.atomic():
            run = CrawlRun.objects.select_for_update().get(pk=candidate.pk)
            if run.active_slot != 1 or (run.heartbeat_at or run.started_at) > cutoff:
                continue
            run.status = CrawlRun.STATUS_FAILED
            run.active_slot = None
            run.finished_at = now
            _append_event(run, "Run failed because its process stopped responding.")
            run.save(update_fields=["status", "active_slot", "finished_at", "events", "heartbeat_at"])
            if not CrawlRun.objects.filter(active_slot=1).exists():
                control = _control()
                control.state = CrawlControl.STATE_STOPPED
                control.pause_reason = ""
                control.save(update_fields=["state", "pause_reason", "updated_at"])
            audit("crawler.run_failed", target=run, metadata={"reason": "process_heartbeat_expired"})
            send_run_report(run)
            failed_ids.append(run.pk)
    return failed_ids


def scheduler_tick(*, now=None) -> list[int]:
    now = now or timezone.now()
    control = _control()
    control.scheduler_heartbeat_at = now
    control.save(update_fields=["scheduler_heartbeat_at", "updated_at"])
    from lumacrawl.models import RequestRateState
    RequestRateState.objects.update_or_create(
        key="scheduler_heartbeat",
        defaults={"next_allowed_at": now},
    )
    failed = check_dead_run_processes(now=now)
    from lumacrawl.scheduling import schedule_due_runs, update_due_times

    update_due_times(after=now)
    return failed + schedule_due_runs(now=now)
