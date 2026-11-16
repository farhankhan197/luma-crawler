"""
management command: exclude_host <slug>
Clears a host's profile data, marks them excluded, blocks re-collection.
"""
from django.core.management.base import BaseCommand, CommandError
from lumacrawl.models import Host, CrawlTarget
from crawler.urls import canonicalise


class Command(BaseCommand):
    help = "Remove a host profile and block re-collection."

    def add_arguments(self, parser):
        parser.add_argument("slug", type=str)

    def handle(self, *args, **options):
        slug = options["slug"]
        try:
            host = Host.objects.get(slug=slug)
        except Host.DoesNotExist:
            raise CommandError(f"No host with slug '{slug}'")

        host.clear_profile()

        # Block the crawl target
        host_url = canonicalise(f"https://luma.com/user/{slug}")
        CrawlTarget.objects.filter(url=host_url).update(status=CrawlTarget.STATUS_BLOCKED)

        self.stdout.write(self.style.SUCCESS(
            f"Host '{slug}' excluded: profile cleared, re-collection blocked."
        ))
