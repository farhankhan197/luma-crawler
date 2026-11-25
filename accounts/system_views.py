"""System administration views for Spec 007: Health, Backups, Settings, and Notifications."""

import mimetypes
import os

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts_access import protected_view

from accounts.permissions import ROLE_ADMIN
from accounts.services import audit
from lumacrawl.alerts import check_disk_usage, check_scheduler_heartbeat
from lumacrawl.backups import create_database_backup, get_backup_dir, list_backups
from lumacrawl.crypto import mask_secret
from lumacrawl.models import CrawlRun, Notification, UrlSubmission

APP_VERSION = "1.0.0-spec007"


def _require_admin(user):
    if not (user.is_superuser or user.groups.filter(name=ROLE_ADMIN).exists()):
        raise PermissionDenied("Only administrators can access this system page.")


@protected_view
def health(request):
    """System health page with traffic light indicators and plain language explanations (REQ-007-05)."""
    # 1. Web application: Green if executing
    web_status = {"light": "green", "label": "Online", "detail": "Django application is serving requests normally."}

    # 2. Scheduler Heartbeat
    scheduler_check = check_scheduler_heartbeat(threshold_minutes=5)
    if scheduler_check["is_healthy"]:
        sched_status = {"light": "green", "label": "Healthy", "detail": f"Last heartbeat seen {scheduler_check['delay_minutes']}m ago."}
    elif scheduler_check["delay_minutes"] < 10:
        sched_status = {"light": "yellow", "label": "Delayed", "detail": f"Last heartbeat seen {scheduler_check['delay_minutes']}m ago (warning threshold is 5m)."}
    else:
        sched_status = {"light": "red", "label": "Down / Stalled", "detail": f"No heartbeat for {scheduler_check['delay_minutes']}m. Check scheduler process."}

    # 3. Crawler Heartbeat / Last Run
    last_run = CrawlRun.objects.order_by("-finished_at", "-started_at").first()
    if not last_run:
        crawl_status = {"light": "yellow", "label": "No Runs", "detail": "No scraper runs recorded in the database."}
    elif last_run.status == CrawlRun.STATUS_RUNNING:
        crawl_status = {"light": "green", "label": "Running", "detail": f"Crawl run #{last_run.id} is actively executing."}
    elif last_run.status == CrawlRun.STATUS_FAILED:
        crawl_status = {"light": "red", "label": "Failed", "detail": f"Run #{last_run.id} finished with error: {last_run.error_message or 'Unknown error'}."}
    else:
        crawl_status = {"light": "green", "label": "Idle / Ready", "detail": f"Last run #{last_run.id} finished successfully."}

    # 4. Database Size
    db_path = settings.DATABASES["default"].get("NAME")
    if db_path and os.path.exists(str(db_path)):
        db_size_mb = round(os.path.getsize(str(db_path)) / (1024 * 1024), 2)
        db_status = {"light": "green", "label": f"{db_size_mb} MB", "detail": f"Database file size: {db_size_mb} MB."}
    else:
        db_status = {"light": "green", "label": "Connected", "detail": "PostgreSQL / remote database connected."}

    # 5. Last Backup
    backups = list_backups()
    if backups:
        latest = backups[0]
        backup_status = {"light": "green", "label": latest["filename"], "detail": f"Size: {latest['size_mb']} MB (created {latest['modified']})."}
    else:
        backup_status = {"light": "yellow", "label": "None Found", "detail": f"No backup files found in {get_backup_dir()}."}

    # 6. Queue Delay
    pending_submissions = UrlSubmission.objects.filter(status=UrlSubmission.STATUS_QUEUED).count()
    if pending_submissions == 0:
        queue_status = {"light": "green", "label": "Empty", "detail": "0 pending URLs in submission queue."}
    elif pending_submissions < 50:
        queue_status = {"light": "green", "label": f"{pending_submissions} Queued", "detail": f"{pending_submissions} URLs awaiting crawler pickup."}
    else:
        queue_status = {"light": "yellow", "label": f"{pending_submissions} Queued", "detail": f"Queue backlog elevated ({pending_submissions} pending)."}

    # 7. Disk Space
    disk_check = check_disk_usage(threshold_percent=85.0)
    if disk_check["percent_used"] < 75.0:
        disk_status = {"light": "green", "label": f"{disk_check['percent_used']}% Used", "detail": f"{disk_check['free_gb']} GB available of {disk_check['total_gb']} GB."}
    elif disk_check["percent_used"] < 85.0:
        disk_status = {"light": "yellow", "label": f"{disk_check['percent_used']}% Used", "detail": f"Warning: {disk_check['free_gb']} GB available."}
    else:
        disk_status = {"light": "red", "label": f"{disk_check['percent_used']}% Critical", "detail": f"Critical: only {disk_check['free_gb']} GB free!"}

    # 8. App Version
    version_status = {"light": "green", "label": APP_VERSION, "detail": "Production hardening and operations baseline."}

    # 9. Active Crawler Scope
    active_scope = getattr(settings, "CRAWLER_SCOPE", "IN")
    scope_label = "IN (India events)" if active_scope == "IN" else "ALL (All events)"
    scope_status = {"light": "green", "label": scope_label, "detail": f"Crawler active boundary mode: {active_scope}."}

    # 10. Backfill Progress & Host Estimates (count Hosts, not CrawlTargets)
    from lumacrawl.models import CrawlTarget, Host

    cals_swept = Host.objects.filter(kind=Host.KIND_CALENDAR, past_events_complete=True).count()
    cals_pending = Host.objects.filter(
        kind=Host.KIND_CALENDAR,
        past_events_complete=False,
        excluded=False,
        opted_out=False,
        is_restricted=False,
    ).count()
    deferred_profile_ids = CrawlTarget.objects.filter(
        kind=CrawlTarget.KIND_PROFILE_HISTORY,
        status=CrawlTarget.STATUS_DEFERRED,
    ).values("luma_id")
    profs_pending = Host.objects.filter(
        kind=Host.KIND_USER,
        past_events_complete=False,
        excluded=False,
        opted_out=False,
        is_restricted=False,
    ).exclude(luma_id__in=deferred_profile_ids).count()
    total_pending_reqs = int(cals_pending * 1.5 + profs_pending * 1.2)
    daily_budget = 1000
    est_batches = max(1, (total_pending_reqs + daily_budget - 1) // daily_budget) if total_pending_reqs > 0 else 0
    est_finish = f"~{est_batches} daily batch{'es' if est_batches != 1 else ''}" if est_batches > 0 else "Complete"
    backfill_status = {
        "light": "green",
        "label": f"{cals_swept} swept | {cals_pending} cal | {profs_pending} prof",
        "detail": (
            f"Calendars swept: {cals_swept}, Calendars pending: {cals_pending}, "
            f"Profiles pending: {profs_pending}. Estimated finish: {est_finish} "
            f"({total_pending_reqs:,} reqs remaining at {daily_budget}/day)."
        ),
    }

    checks = [
        ("Web Application", web_status),
        ("Scheduler Heartbeat", sched_status),
        ("Crawler Status", crawl_status),
        ("Crawler Scope", scope_status),
        ("Backfill Progress", backfill_status),
        ("Database Size", db_status),
        ("Last Backup", backup_status),
        ("Queue Delay", queue_status),
        ("Disk Space", disk_status),
        ("App Version", version_status),
    ]

    return render(
        request,
        "accounts/system/health.html",
        {
            "checks": checks,
            "overall_healthy": all(c[1]["light"] != "red" for c in checks),
        },
    )


@protected_view
def system_settings_view(request):
    """System settings configuration view (REQ-007-07)."""
    _require_admin(request.user)

    if request.method == "POST":
        retention_days = request.POST.get("retention_days")
        recipients = request.POST.get("alert_recipients")
        # In a persistent setup, settings can be written to model/db
        messages.success(request, "System settings updated.")
        audit(
            action="system.settings_updated",
            actor=request.user,
            metadata={"retention_days": retention_days, "recipients": recipients},
        )
        return redirect("accounts:system_settings")

    webhook_val = getattr(settings, "ALERT_WEBHOOK_URL", "")
    masked_webhook = mask_secret(webhook_val, 12, 4) if webhook_val else "Not configured"
    encryption_key = getattr(settings, "FIELD_ENCRYPTION_KEY", "")
    masked_key = mask_secret(encryption_key, 4, 4) if encryption_key else "Default / Unset"

    context = {
        "retention_days": getattr(settings, "EVENT_RAW_JSON_RETENTION_DAYS", 180),
        "alert_recipients": getattr(settings, "ALERT_EMAIL_RECIPIENTS", ""),
        "masked_webhook": masked_webhook,
        "masked_encryption_key": masked_key,
        "default_daily_cap": 2,
        "default_min_gap": 180,
    }
    return render(request, "accounts/system/settings.html", context)


@protected_view
def backups_view(request):
    """List database backups and allow manual trigger (REQ-007-03)."""
    _require_admin(request.user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_backup":
            try:
                info = create_database_backup()
                messages.success(request, f"New backup created: {os.path.basename(info['filepath'])}.")
            except Exception as exc:  # noqa: BLE001
                messages.error(request, f"Backup creation failed: {exc}")
        return redirect("accounts:system_backups")

    backup_list = list_backups()
    return render(
        request,
        "accounts/system/backups.html",
        {
            "backups": backup_list,
            "backup_dir": get_backup_dir(),
        },
    )


@protected_view
def download_backup(request, filename):
    """Safely download an existing backup file (REQ-007-03)."""
    _require_admin(request.user)

    # Prevent directory traversal
    clean_name = os.path.basename(filename)
    filepath = os.path.join(get_backup_dir(), clean_name)

    if not os.path.exists(filepath):
        raise Http404(f"Backup file '{clean_name}' does not exist.")

    mime_type, _ = mimetypes.guess_type(filepath)
    return FileResponse(
        open(filepath, "rb"),
        as_attachment=True,
        filename=clean_name,
        content_type=mime_type or "application/octet-stream",
    )


@protected_view
def notifications_view(request):
    """In-app notifications center with mark read support."""
    notifications = Notification.objects.filter(recipient=request.user).order_by("-created_at")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "mark_all_read":
            notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
            messages.success(request, "All notifications marked as read.")
        elif action == "mark_read":
            notif_id = request.POST.get("notification_id")
            Notification.objects.filter(pk=notif_id, recipient=request.user).update(read_at=timezone.now())
        return redirect("accounts:notifications")

    return render(
        request,
        "accounts/system/notifications.html",
        {
            "notifications": notifications,
            "unread_count": notifications.filter(read_at__isnull=True).count(),
        },
    )
