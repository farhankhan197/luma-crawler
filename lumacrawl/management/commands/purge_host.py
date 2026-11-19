"""lumacrawl/management/commands/purge_host.py

Purge a host profile and handle event deletion vs preservation (REQ-007A-09, AC-007A-07):
1. Tombstones the host: retains strictly Host.luma_id, clears all other fields, sets excluded=True, opted_out=True.
2. Removes all EventHost links for the purged host.
3. Deletes an event ONLY IF it has no attached calendar and no remaining co-hosts.
4. Preserves calendar-attached and co-hosted events, and completely scrubs the purged host's
   luma_id, username, and name from event.raw_json and all associated EventSnapshot.raw_json copies.
5. Marks all related CrawlTarget entries as STATUS_BLOCKED.
"""
import json
import logging
from django.core.management.base import BaseCommand, CommandError
from django.db import models, transaction
from django.utils import timezone

from crawler.urls import canonicalise
from lumacrawl.models import CrawlTarget, Event, EventHost, EventSnapshot, Host

logger = logging.getLogger(__name__)


def scrub_payload(payload, luma_id: str, username: str, name: str):
    """Remove all occurrences of luma_id, username, and name from a JSON payload."""
    if not payload:
        return {}

    def _clean(obj):
        if isinstance(obj, dict):
            cleaned = {}
            for k, v in obj.items():
                if isinstance(v, str) and (v == luma_id or (username and v == username) or (name and v == name)):
                    cleaned[k] = ""
                elif isinstance(v, (dict, list)):
                    cleaned[k] = _clean(v)
                else:
                    cleaned[k] = v
            if "hosts" in cleaned and isinstance(cleaned["hosts"], list):
                cleaned["hosts"] = [
                    h for h in cleaned["hosts"]
                    if not (isinstance(h, dict) and (
                        h.get("api_id") == luma_id or
                        h.get("luma_id") == luma_id or
                        h.get("user_id") == luma_id or
                        (username and h.get("username") == username) or
                        (name and h.get("name") == name)
                    ))
                ]
            if cleaned.get("user_api_id") == luma_id:
                cleaned["user_api_id"] = ""
            return cleaned
        elif isinstance(obj, list):
            cleaned_list = []
            for item in obj:
                if isinstance(item, str) and (item == luma_id or (username and item == username) or (name and item == name)):
                    continue
                if isinstance(item, (dict, list)):
                    cleaned_list.append(_clean(item))
                else:
                    cleaned_list.append(item)
            return cleaned_list
        elif isinstance(obj, str):
            s = obj
            if luma_id and luma_id in s:
                s = s.replace(luma_id, "")
            if username and len(username) > 2 and username in s:
                s = s.replace(username, "")
            if name and len(name) > 2 and name in s:
                s = s.replace(name, "")
            return s
        return obj

    cleaned = _clean(payload)

    # Secondary string-level scrub verification to ensure 0 occurrences
    raw_str = json.dumps(cleaned)
    changed = False
    if luma_id and luma_id in raw_str:
        raw_str = raw_str.replace(luma_id, "")
        changed = True
    if username and len(username) > 2 and username in raw_str:
        raw_str = raw_str.replace(username, "")
        changed = True
    if name and len(name) > 2 and name in raw_str:
        raw_str = raw_str.replace(name, "")
        changed = True
    if changed:
        try:
            cleaned = json.loads(raw_str)
        except Exception:
            pass
    return cleaned


class Command(BaseCommand):
    help = "Tombstone a host, scrub raw JSON from preserved events/snapshots, and delete orphaned events."

    def add_arguments(self, parser):
        parser.add_argument("identifier", type=str, help="Host slug or luma_id")

    def handle(self, *args, **options):
        identifier = options["identifier"]
        host = Host.objects.filter(
            models.Q(slug=identifier) | models.Q(luma_id=identifier)
        ).first()

        if not host:
            raise CommandError(f"No host found with slug or luma_id '{identifier}'")

        purged_luma_id = host.luma_id
        purged_username = host.slug
        purged_name = host.name
        now = timezone.now()

        with transaction.atomic():
            # 1. Collect all linked events before deleting links
            linked_event_ids = list(
                EventHost.objects.filter(host=host).values_list("event_id", flat=True)
            )

            # 2. Delete EventHost links for this host
            deleted_links = EventHost.objects.filter(host=host).delete()[0]

            # 3. Process each linked event: delete if orphaned, preserve & scrub if calendar or co-hosted
            deleted_events_count = 0
            scrubbed_events_count = 0
            scrubbed_snapshots_count = 0

            for event_id in linked_event_ids:
                event = Event.objects.filter(pk=event_id).first()
                if not event:
                    continue

                is_calendar_attached = (event.calendar is not None) or event.event_hosts.filter(host__kind=Host.KIND_CALENDAR).exists()
                has_remaining_hosts = event.event_hosts.exists()

                if not is_calendar_attached and not has_remaining_hosts:
                    # Orphaned event: no calendar and no remaining hosts -> DELETE
                    event.delete()
                    deleted_events_count += 1
                else:
                    # Event is preserved: scrub event.raw_json and EventSnapshot.raw_json
                    if event.raw_json:
                        event.raw_json = scrub_payload(event.raw_json, purged_luma_id, purged_username, purged_name)
                        event.save(update_fields=["raw_json"])
                        scrubbed_events_count += 1

                    for snapshot in EventSnapshot.objects.filter(event=event):
                        if snapshot.raw_json:
                            snapshot.raw_json = scrub_payload(snapshot.raw_json, purged_luma_id, purged_username, purged_name)
                            snapshot.save(update_fields=["raw_json"])
                            scrubbed_snapshots_count += 1

            # 4. Tombstone the host: keep strictly luma_id, wipe all other fields
            host.name = ""
            host.slug = ""
            host.bio = ""
            host.avatar_url = ""
            host.website = ""
            host.social_links = {}
            host.timezone = ""
            host.is_verified = None
            host.joined_at = None
            host.event_hosted_count = None
            host.event_attended_count = None
            host.event_together_count = None
            host.raw_json = {}
            host.personal_calendar = None
            host.cover_image_permission = Host.COVER_PERMISSION_NONE
            host.first_seen_at = None
            host.last_crawled_at = None
            host.profile_swept_at = None
            host.calendar_swept_at = None
            host.past_events_complete = False
            host.yield_score = 0.0

            host.excluded = True
            host.opted_out = True
            host.opted_out_at = now
            host.opt_out_reason = f"Purged by purge_host at {now.isoformat()}"
            host.save()

            # 5. Block related CrawlTargets so crawler never visits or re-collects
            q_targets = models.Q(luma_id=purged_luma_id) | models.Q(url__contains=purged_luma_id)
            if purged_username:
                q_targets |= models.Q(url__contains=purged_username)
            blocked_targets_count = CrawlTarget.objects.filter(q_targets).update(
                status=CrawlTarget.STATUS_BLOCKED,
                next_attempt_at=None,
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Host '{purged_luma_id}' tombstoned: "
                f"{deleted_events_count} orphaned events deleted, "
                f"{scrubbed_events_count} events scrubbed, "
                f"{scrubbed_snapshots_count} snapshots scrubbed, "
                f"{deleted_links} host links removed, "
                f"{blocked_targets_count} crawl targets blocked."
            )
        )
