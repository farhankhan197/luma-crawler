"""
management command: purge_host <slug>
Like exclude_host but also deletes all events by this host.
"""
from django.core.management.base import BaseCommand, CommandError
from lumacrawl.models import Host, Event, EventHost, CrawlTarget
from crawler.urls import canonicalise


class Command(BaseCommand):
    help = "Remove a host, their profile, and all their events."

    def add_arguments(self, parser):
        parser.add_argument("slug", type=str)

    def handle(self, *args, **options):
        slug = options["slug"]
        try:
            host = Host.objects.get(slug=slug)
        except Host.DoesNotExist:
            raise CommandError(f"No host with slug '{slug}'")

        # Find events where this host is the creator
        event_ids = EventHost.objects.filter(
            host=host, role__in=["creator", "host"]
        ).values_list("event_id", flat=True)
        event_count = Event.objects.filter(id__in=event_ids).delete()[0]

        # Clear profile + block
        host.clear_profile()
        host_url = canonicalise(f"https://luma.com/user/{slug}")
        CrawlTarget.objects.filter(url=host_url).update(status=CrawlTarget.STATUS_BLOCKED)

        self.stdout.write(self.style.SUCCESS(
            f"Host '{slug}' purged: profile cleared, {event_count} events deleted, re-collection blocked."
        ))
