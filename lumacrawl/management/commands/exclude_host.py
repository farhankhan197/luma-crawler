"""
management command: exclude_host <slug>
Clears a host's profile data, marks them opted out, and blocks re-collection.
"""
from django.core.management.base import BaseCommand, CommandError

from crawler.urls import canonicalise
from lumacrawl.models import CrawlTarget, Host


class Command(BaseCommand):
    help = "Remove a host profile, mark the opt-out, and block re-collection."

    def add_arguments(self, parser):
        parser.add_argument("slug", type=str)
        parser.add_argument(
            "--reason", default="", help="Optional reason stored on the host record.",
        )

    def handle(self, *args, **options):
        slug = options["slug"]
        try:
            host = Host.objects.get(slug=slug)
        except Host.DoesNotExist:
            raise CommandError(f"No host with slug '{slug}'")

        host.clear_profile(reason=options.get("reason", ""))

        urls = {canonicalise(f"https://luma.com/user/{slug}")}
        if host.kind == Host.KIND_CALENDAR:
            urls.add(canonicalise(f"https://luma.com/{slug}"))
            urls.add(canonicalise(f"https://luma.com/calendar/{host.luma_id}"))
        if host.personal_calendar_id:
            calendar = host.personal_calendar
            if calendar.slug:
                urls.add(canonicalise(f"https://luma.com/{calendar.slug}"))
            urls.add(canonicalise(f"https://luma.com/calendar/{calendar.luma_id}"))

        CrawlTarget.objects.filter(url__in=urls).update(status=CrawlTarget.STATUS_BLOCKED)

        self.stdout.write(self.style.SUCCESS(
            f"Host '{slug}' excluded: profile cleared, opted out, re-collection blocked."
        ))
