"""
management command: crawl_stats
Prints summary statistics about the crawl.
"""
from django.core.management.base import BaseCommand
from lumacrawl.models import CrawlTarget, Event, Host, CrawlRun, Proxy


class Command(BaseCommand):
    help = "Print crawl statistics."

    def handle(self, *args, **options):
        self.stdout.write("\n=== CRAWL STATISTICS ===\n")

        # Frontier status breakdown
        self.stdout.write("── Frontier ──────────────────────")
        for status, label in CrawlTarget.STATUS_CHOICES:
            count = CrawlTarget.objects.filter(status=status).count()
            self.stdout.write(f"  {label:15s}: {count:>8,}")
        total = CrawlTarget.objects.count()
        self.stdout.write(f"  {'Total':15s}: {total:>8,}")

        # Events
        self.stdout.write("\n── Events ────────────────────────")
        self.stdout.write(f"  {'Total':15s}: {Event.objects.count():>8,}")
        self.stdout.write(f"  {'Removed':15s}: {Event.objects.filter(is_removed=True).count():>8,}")
        self.stdout.write(f"  {'Free':15s}: {Event.objects.filter(is_free=True).count():>8,}")

        # Hosts
        self.stdout.write("\n── Hosts ─────────────────────────")
        self.stdout.write(f"  {'Total':15s}: {Host.objects.count():>8,}")
        self.stdout.write(f"  {'Excluded':15s}: {Host.objects.filter(excluded=True).count():>8,}")
        self.stdout.write(f"  {'Users':15s}: {Host.objects.filter(kind='user').count():>8,}")
        self.stdout.write(f"  {'Calendars':15s}: {Host.objects.filter(kind='calendar').count():>8,}")

        # Recent runs
        self.stdout.write("\n── Recent Crawl Runs ─────────────")
        for run in CrawlRun.objects.order_by("-started_at")[:5]:
            duration = ""
            if run.finished_at:
                dur = run.finished_at - run.started_at
                duration = f" ({int(dur.total_seconds())}s)"
            self.stdout.write(
                f"  Run #{run.id}: started={run.started_at.strftime('%Y-%m-%d %H:%M')} "
                f"pages={run.stats.get('pages_fetched',0)} "
                f"events_new={run.stats.get('events_new',0)} "
                f"hosts={run.stats.get('hosts_discovered',0)}{duration}"
            )

        # Proxy health
        self.stdout.write("\n── Proxies ───────────────────────")
        self.stdout.write(f"  {'Active':15s}: {Proxy.objects.filter(active=True).count():>8,}")
        self.stdout.write(f"  {'Inactive':15s}: {Proxy.objects.filter(active=False).count():>8,}")

        self.stdout.write("")
