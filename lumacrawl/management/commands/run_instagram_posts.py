"""Plan and publish scheduled Instagram event posts for India."""
import os
import re
import csv
from datetime import time, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from lumacrawl.models import Event, InstagramPost


INDIA_TZ = ZoneInfo("Asia/Kolkata")


class Command(BaseCommand):
    help = "Queue upcoming India Luma events for Instagram and publish posts when due."

    def add_arguments(self, parser):
        parser.add_argument("--plan", action="store_true", help="Plan missing posts (default: on).")
        parser.add_argument("--publish", action="store_true", help="Publish due posts using Meta API.")
        parser.add_argument("--posts-per-day", type=int, default=2)
        parser.add_argument("--start-date", type=str, default="")
        parser.add_argument("--dry-run", action="store_true", help="Do not call Meta API.")
        parser.add_argument(
            "--csv-output", default="exports/instagram_event_results.csv",
            help="Write the India event/post results to this CSV path.",
        )

    def handle(self, *args, **options):
        if options["posts_per_day"] < 1 or options["posts_per_day"] > 2:
            raise CommandError("--posts-per-day must be 1 or 2.")

        plan = options["plan"] or not options["publish"]
        if plan:
            created = self.plan_posts(options["posts_per_day"], options["start_date"])
            self.stdout.write(self.style.SUCCESS(f"Queued {created} new India event posts."))

        queue_count = InstagramPost.objects.filter(status=InstagramPost.STATUS_SCHEDULED).count()
        self.stdout.write(f"Scheduled queue: {queue_count}")
        if options["publish"] and not options["dry_run"]:
            self.publish_due()
        elif options["publish"]:
            self.stdout.write("Dry run: no Instagram API calls made.")

        csv_path = self.export_results(options["csv_output"])
        self.stdout.write(self.style.SUCCESS(f"CSV results written: {csv_path}"))

    def export_results(self, output_path):
        path = Path(output_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        path.parent.mkdir(parents=True, exist_ok=True)

        events = Event.objects.filter(
            country__in=["IN", "India"], is_removed=False,
        ).select_related("calendar").order_by("start_at", "name")
        posts = {
            post.event_id: post
            for post in InstagramPost.objects.filter(event__in=events)
        }
        columns = [
            "event_id", "event_name", "event_start_ist", "event_end_ist", "event_timezone",
            "city", "region", "country", "event_url", "cover_url", "cover_is_jpeg",
            "post_status", "skip_reason", "scheduled_at_ist", "caption",
            "instagram_media_id", "last_error",
        ]
        now = timezone.now()
        with path.open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=columns)
            writer.writeheader()
            for event in events.iterator():
                post = posts.get(event.id)
                cover_is_jpeg = urlparse(event.cover_url).path.lower().endswith((".jpg", ".jpeg"))
                if post:
                    post_status = post.status
                    skip_reason = ""
                elif event.start_at and event.start_at <= now:
                    post_status, skip_reason = "not_scheduled", "event_has_started"
                elif not event.cover_url:
                    post_status, skip_reason = "not_scheduled", "missing_cover"
                elif not cover_is_jpeg:
                    post_status, skip_reason = "not_scheduled", "cover_not_jpeg"
                else:
                    post_status, skip_reason = "not_scheduled", "not_queued"

                writer.writerow({
                    "event_id": event.luma_id,
                    "event_name": event.name,
                    "event_start_ist": event.start_at.astimezone(INDIA_TZ).isoformat() if event.start_at else "",
                    "event_end_ist": event.end_at.astimezone(INDIA_TZ).isoformat() if event.end_at else "",
                    "event_timezone": event.timezone,
                    "city": event.city,
                    "region": event.region,
                    "country": event.country,
                    "event_url": event.url,
                    "cover_url": event.cover_url,
                    "cover_is_jpeg": cover_is_jpeg,
                    "post_status": post_status,
                    "skip_reason": skip_reason,
                    "scheduled_at_ist": post.scheduled_at.astimezone(INDIA_TZ).isoformat() if post else "",
                    "caption": post.caption if post else self.caption_for(event),
                    "instagram_media_id": post.instagram_media_id if post else "",
                    "last_error": post.last_error if post else "",
                })
        return path

    def plan_posts(self, posts_per_day, start_date):
        now = timezone.now()
        if start_date:
            try:
                first_day = timezone.datetime.fromisoformat(start_date).date()
            except ValueError as exc:
                raise CommandError("--start-date must use YYYY-MM-DD format.") from exc
            first_day = max(first_day, timezone.localdate(now, INDIA_TZ))
        else:
            first_day = timezone.localdate(now, INDIA_TZ)

        existing = set(InstagramPost.objects.values_list("event_id", flat=True))
        occupied_slots = set(InstagramPost.objects.exclude(
            status=InstagramPost.STATUS_FAILED,
        ).values_list("scheduled_at", flat=True))
        events = Event.objects.filter(
            country__in=["IN", "India"], is_removed=False,
            start_at__gt=now, cover_url__gt="",
        ).exclude(id__in=existing).order_by("start_at", "id")

        posts_per_day = max(1, posts_per_day)
        next_slot = 0
        created = 0
        unsupported_media = 0
        for event in events.iterator():
            if urlparse(event.cover_url).path.lower().endswith((".jpg", ".jpeg")) is False:
                unsupported_media += 1
                continue
            while True:
                day = first_day + timedelta(days=next_slot // posts_per_day)
                # Spread posts at noon and 6pm India time; one post/day uses 6pm.
                hour = 18 if posts_per_day == 1 else (12 if next_slot % 2 == 0 else 18)
                scheduled = timezone.make_aware(timezone.datetime.combine(day, time(hour, 0)), INDIA_TZ)
                next_slot += 1
                if scheduled > now and scheduled not in occupied_slots:
                    break
            caption = self.caption_for(event)
            InstagramPost.objects.create(event=event, caption=caption, scheduled_at=scheduled)
            occupied_slots.add(scheduled)
            created += 1
        if unsupported_media:
            self.stdout.write(
                f"Skipped {unsupported_media} events whose cover URL is not JPEG (Instagram API requirement)."
            )
        return created

    @staticmethod
    def caption_for(event):
        parts = [event.name.strip() or "Event in India"]
        place = ", ".join(value.strip() for value in (event.city, event.region) if value and value.strip())
        if place:
            parts.append(f"📍 {place}")
        if event.start_at:
            local_start = event.start_at.astimezone(INDIA_TZ)
            parts.append(f"🗓 {local_start:%a, %d %b · %I:%M %p IST}")
        if event.is_free is True:
            parts.append("🎟 Free event")
        elif event.price_min is not None:
            price = f"{event.currency} {event.price_min}".strip()
            parts.append(f"🎟 From {price}")
        if event.url:
            parts.append(f"Details & registration: {event.url}")
        parts.append("Discover more events across India.")
        caption = "\n\n".join(parts)
        return caption[:2200]

    def publish_due(self):
        ig_user_id = os.environ.get("INSTAGRAM_USER_ID", "").strip()
        access_token = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
        api_version = os.environ.get("META_GRAPH_API_VERSION", "v27.0").strip()
        if not ig_user_id or not access_token:
            self.stderr.write(self.style.WARNING(
                "Publishing skipped: configure INSTAGRAM_USER_ID and INSTAGRAM_ACCESS_TOKEN in .env."
            ))
            return
        if not re.fullmatch(r"v\d+\.0", api_version):
            raise CommandError("META_GRAPH_API_VERSION must look like v27.0.")

        due = InstagramPost.objects.select_related("event").filter(
            status=InstagramPost.STATUS_SCHEDULED,
            scheduled_at__lte=timezone.now(),
        ).order_by("scheduled_at")
        for post in due.iterator():
            try:
                self.publish_one(post, ig_user_id, access_token, api_version)
            except (requests.RequestException, CommandError, ValueError) as exc:
                post.status = InstagramPost.STATUS_FAILED
                post.last_error = str(exc)[:4000]
                post.save(update_fields=["status", "last_error", "updated_at"])
                self.stderr.write(self.style.ERROR(f"Failed {post.event.name}: {exc}"))
            else:
                self.stdout.write(self.style.SUCCESS(f"Published: {post.event.name}"))

    @transaction.atomic
    def publish_one(self, post, ig_user_id, access_token, api_version):
        if not post.event.cover_url.lower().split("?")[0].endswith((".jpg", ".jpeg")):
            raise CommandError("Event cover is not a JPEG URL; use an approved JPEG creative before publishing.")
        base = f"https://graph.instagram.com/{api_version}/{ig_user_id}"
        headers = {"Authorization": f"Bearer {access_token}"}
        response = requests.post(
            f"{base}/media",
            data={"image_url": post.event.cover_url, "caption": post.caption},
            headers=headers,
            timeout=40,
        )
        payload = response.json()
        if response.status_code >= 400 or not payload.get("id"):
            raise CommandError(f"Media container error: {payload.get('error', payload)}")
        publish = requests.post(
            f"{base}/media_publish",
            data={"creation_id": payload["id"]},
            headers=headers,
            timeout=40,
        )
        published = publish.json()
        if publish.status_code >= 400 or not published.get("id"):
            raise CommandError(f"Publish error: {published.get('error', published)}")
        post.status = InstagramPost.STATUS_PUBLISHED
        post.instagram_media_id = str(published["id"])
        post.last_error = ""
        post.save(update_fields=["status", "instagram_media_id", "last_error", "updated_at"])
