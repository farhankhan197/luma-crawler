"""Queue public Luma profiles linked to events located in India."""
from django.core.management.base import BaseCommand
from django.db.models import Q
import dateutil.parser

from crawler.urls import canonicalise, host_url
from crawler.parsers.social import extract_social_links
from lumacrawl.models import CrawlTarget, Event, EventHost, Host


class Command(BaseCommand):
    help = "Queue public host profiles linked to India events for crawling."

    def handle(self, *args, **options):
        india_events = Event.objects.filter(
            Q(country__iexact="IN") | Q(country__iexact="India") |
            Q(country__iexact="Bharat") | Q(country="भारत")
        )
        queued = skipped = 0
        links = (EventHost.objects.filter(event__in=india_events, host__excluded=False)
                 .select_related("host", "event").order_by("host_id", "event_id"))
        seen_hosts = set()

        for link in links.iterator():
            host = link.host
            if host.pk in seen_hosts:
                continue
            seen_hosts.add(host.pk)

            # Recover public profile fields already embedded in event payloads.
            # Host-page recrawls below will fill in the complete profile.
            raw = host.raw_json if isinstance(host.raw_json, dict) else {}
            profile = raw.get("user") if isinstance(raw.get("user"), dict) else raw
            social_links = {**(host.social_links or {}), **extract_social_links(profile)}
            profile_updates = {}
            if social_links != (host.social_links or {}):
                profile_updates["social_links"] = social_links
            if not host.bio and profile.get("bio_short"):
                profile_updates["bio"] = profile["bio_short"]
            if not host.website and (profile.get("website") or profile.get("website_url")):
                profile_updates["website"] = profile.get("website") or profile.get("website_url")
            if not host.timezone and profile.get("timezone"):
                profile_updates["timezone"] = profile["timezone"]
            if host.is_verified is None and profile.get("is_verified") is not None:
                profile_updates["is_verified"] = profile["is_verified"]
            for field in ("event_hosted_count", "event_attended_count", "event_together_count"):
                if getattr(host, field) is None and raw.get(field) is not None:
                    try:
                        profile_updates[field] = int(raw[field])
                    except (TypeError, ValueError):
                        pass
            joined_at = raw.get("joined_at")
            if host.joined_at is None and joined_at:
                try:
                    profile_updates["joined_at"] = dateutil.parser.parse(joined_at)
                except (TypeError, ValueError, OverflowError):
                    pass
            if profile_updates:
                Host.objects.filter(pk=host.pk).update(**profile_updates)

            # Luma user pages resolve by username or by the public user API ID.
            identifier = host.slug or host.luma_id
            if not identifier:
                skipped += 1
                continue

            source = CrawlTarget.objects.filter(
                kind=CrawlTarget.KIND_EVENT,
                luma_id=link.event.luma_id,
                country__iexact="IN",
            ).first()
            url = canonicalise(host_url(identifier))
            target, created = CrawlTarget.objects.get_or_create(
                url=url,
                defaults={
                    "kind": CrawlTarget.KIND_HOST_PROFILE,
                    "luma_id": host.luma_id,
                    "country": "IN",
                    "status": CrawlTarget.STATUS_PENDING,
                    "priority": 65,
                    "depth": 1,
                    "discovered_from": source,
                },
            )
            if not created and target.status != CrawlTarget.STATUS_BLOCKED:
                CrawlTarget.objects.filter(pk=target.pk).update(
                    kind=CrawlTarget.KIND_HOST_PROFILE,
                    luma_id=host.luma_id,
                    country="IN",
                    status=CrawlTarget.STATUS_PENDING,
                    attempts=0,
                    next_attempt_at=None,
                    priority=65,
                    discovered_from=source,
                )
            queued += 1

        self.stdout.write(self.style.SUCCESS(
            f"Queued {queued} India-event host profiles; "
            f"skipped {skipped} hosts without a Luma ID."
        ))
