"""Multi-channel alerting service for Spec 007: email and chat webhooks (REQ-007-06)."""

import json
import logging
import shutil
import urllib.request

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.utils import timezone

from accounts.permissions import ROLE_ADMIN

logger = logging.getLogger(__name__)
User = get_user_model()

KIND_RUN_FAILED = "run_failed"
KIND_RUN_PAUSED = "run_paused"
KIND_BACKUP_FAILED = "backup_failed"
KIND_SCHEDULER_HEARTBEAT_MISSING = "scheduler_heartbeat_missing"
KIND_DISK_CRITICAL = "disk_critical"
KIND_POST_FAILED = "post_failed"


def get_alert_recipients():
    """Return list of email addresses configured to receive system alerts."""
    custom = getattr(settings, "ALERT_EMAIL_RECIPIENTS", None)
    if custom:
        if isinstance(custom, str):
            return [e.strip() for e in custom.split(",") if e.strip()]
        return list(custom)
    # Default to platform admins
    return list(
        User.objects.filter(groups__name=ROLE_ADMIN, is_active=True)
        .exclude(email="")
        .values_list("email", flat=True)
    )


def format_webhook_payload(webhook_url: str, title: str, kind: str, message: str, metadata: dict = None) -> dict:
    """Format payload tailored for Discord, Telegram, or Slack/generic webhooks."""
    text_content = f"🚨 *{title}*\n`{kind}`\n{message}"
    metadata = metadata or {}

    # Discord webhook: https://discord.com/api/webhooks/...
    if "discord.com" in webhook_url or "discordapp.com" in webhook_url:
        return {
            "content": text_content,
            "embeds": [
                {
                    "title": title,
                    "description": message,
                    "color": 15158332,  # Red alert
                    "fields": [
                        {"name": "Kind", "value": kind, "inline": True},
                        {"name": "Time", "value": timezone.now().isoformat(), "inline": True},
                    ] + ([{"name": "Metadata", "value": f"```{json.dumps(metadata, indent=2)[:1000]}```"}] if metadata else []),
                }
            ],
        }

    # Telegram Bot API (sendMessage endpoint)
    if "api.telegram.org" in webhook_url:
        chat_id = getattr(settings, "TELEGRAM_CHAT_ID", None) or metadata.get("chat_id", "")
        return {
            "chat_id": chat_id,
            "text": text_content,
            "parse_mode": "Markdown",
        }

    # Default Slack / Generic webhook
    return {
        "text": text_content,
        "content": text_content,  # Dual-compatible
        "kind": kind,
        "title": title,
        "message": message,
        "timestamp": timezone.now().isoformat(),
        "metadata": metadata,
    }


def send_alert(kind: str, title: str, message: str, metadata: dict = None) -> bool:
    """Send an alert to email and optional chat webhook."""
    metadata = metadata or {}
    logger.warning("SYSTEM ALERT [%s] %s: %s", kind, title, message)

    subject = f"[LumaCrawler Alert] {title}"
    body = f"Severity: ALERT\nKind: {kind}\nTime: {timezone.now().isoformat()}\n\n{message}"
    if metadata:
        body += f"\n\nMetadata:\n{json.dumps(metadata, indent=2)}"

    # 1. Send Email
    recipients = get_alert_recipients()
    if recipients:
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "alerts@platform.local"),
                recipient_list=recipients,
                fail_silently=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to deliver alert email: %s", exc)

    # 2. Send Webhook (Slack, Discord, Telegram compatible)
    webhook_url = getattr(settings, "ALERT_WEBHOOK_URL", "") or getattr(settings, "ALERT_WEBHOOK", "")
    if webhook_url:
        payload = format_webhook_payload(webhook_url, title, kind, message, metadata)
        try:
            req = urllib.request.Request(
                webhook_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "LumaCrawler-Alerts/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status >= 400:
                    logger.warning("Alert webhook returned status %s", resp.status)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to post alert to webhook '%s': %s", webhook_url, exc)

    return True


def check_disk_usage(threshold_percent: float = 85.0) -> dict:
    """Check disk usage percentage on server and fire alert if over threshold."""
    target_path = getattr(settings, "BASE_DIR", ".")
    total, used, free = shutil.disk_usage(target_path)
    percent_used = (used / total) * 100.0

    result = {
        "total_gb": round(total / (1024**3), 2),
        "used_gb": round(used / (1024**3), 2),
        "free_gb": round(free / (1024**3), 2),
        "percent_used": round(percent_used, 1),
        "is_critical": percent_used >= threshold_percent,
    }

    if result["is_critical"]:
        send_alert(
            kind=KIND_DISK_CRITICAL,
            title=f"Disk Usage Critical: {result['percent_used']}%",
            message=f"Server disk space usage is at {result['percent_used']}% (exceeds {threshold_percent}% limit). Free: {result['free_gb']} GB.",
            metadata=result,
        )

    return result


def check_scheduler_heartbeat(threshold_minutes: int = 5) -> dict:
    """Check if scheduler heartbeat is older than threshold and alert if missing."""
    from lumacrawl.models import RequestRateState

    rate_state = RequestRateState.objects.filter(key="scheduler_heartbeat").first()
    now = timezone.now()

    if not rate_state or not rate_state.next_allowed_at:
        is_missing = True
        delay_seconds = 999999
        last_seen = None
    else:
        last_seen = rate_state.next_allowed_at
        delay_seconds = (now - last_seen).total_seconds()
        is_missing = delay_seconds > (threshold_minutes * 60)

    result = {
        "is_healthy": not is_missing,
        "last_heartbeat": last_seen.isoformat() if last_seen else None,
        "delay_minutes": round(delay_seconds / 60, 1),
    }

    if is_missing:
        send_alert(
            kind=KIND_SCHEDULER_HEARTBEAT_MISSING,
            title="Scheduler Heartbeat Missing",
            message=f"The background scheduler process heartbeat has not been seen for {result['delay_minutes']} minutes (limit: {threshold_minutes}m).",
            metadata=result,
        )

    return result
