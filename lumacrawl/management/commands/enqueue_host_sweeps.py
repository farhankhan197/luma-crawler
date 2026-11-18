"""Create the host sweep targets for every known host.

Dry run by default; ``--apply`` is idempotent and only creates missing targets.
No network request is made.
"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from crawler.urls import canonicalise, calendar_url, host_url
from lumacrawl.models import CrawlTarget, Host


def _targets_for_host(host):
    """Return (url, kind, luma_id, country) tuples for one host."""
    targets = []
    country = _host_country(host)
    if host.kind == Host.KIND_CALENDAR:
        targets.append(_calendar_target(host, country))
    else:
        if host.slug:
            url = canonicalise(host_url(host.slug))
        else:
            url = canonicalise(f"https://luma.com/user/{host.luma_id}")
        targets.append((url, CrawlTarget.KIND_HOST_PROFILE, host.luma_id, country))
        if host.personal_calendar_id:
            targets.append(_calendar_target(host.personal_calendar, country))
    return [target for target in targets if target[0]]


def _calendar_target(host, country):
    if host.slug:
        url = canonicalise(calendar_url(host.slug))
    else:
        url = canonicalise(f"https://luma.com/calendar/{host.luma_id}")
    return (url, CrawlTarget.KIND_HOST_CALENDAR, host.luma_id, country)


def _host_country(host):
    raw = host.raw_json or {}
    location = raw.get("location") if isinstance(raw, dict) else None
    if isinstance(location, dict):
        code = location.get("country_code") or location.get("country")
        if code:
            return str(code)
    if isinstance(raw, dict):
        for value in (raw.get("country_code"), raw.get("country")):
            if value:
                return str(value)
    if host.event_hosts.filter(
        event__country__in=["IN", "India", "Bharat", "भारत"]
    ).exists():
        return "IN"
    return ""


class Command(BaseCommand):
    help = "Create host_profile/host_calendar sweep targets for every host (dry run by default)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true",
            help="Create the targets. Without this flag the command only reports.",
        )
        parser.add_argument(
            "--limit", type=int, default=0,
            help="Only inspect the first N hosts (for a quick check).",
        )

    def handle(self, *args, **options):
        hosts = Host.objects.filter(excluded=False).order_by("pk")
        if options["limit"]:
            hosts = hosts[: options["limit"]]
        hosts = list(hosts)

        planned = []
        for host in hosts:
            planned.extend(_targets_for_host(host))

        existing_urls = set(
            CrawlTarget.objects.filter(url__in=[item[0] for item in planned])
            .values_list("url", flat=True)
        )
        missing = [item for item in planned if item[0] not in existing_urls]
        counts = Counter(item[1] for item in missing)

        for url, kind, luma_id, country in missing:
            self.stdout.write(f"{kind}: {url} (luma_id={luma_id or '-'}, country={country or '-'})")

        summary = (
            f"{len(hosts)} hosts; {len(planned)} route targets planned; "
            f"{len(missing)} missing ({dict(counts)}); {len(existing_urls)} already present."
        )
        self.stdout.write(summary)

        if not options["apply"]:
            self.stdout.write(
                self.style.WARNING("Dry run: no targets were created. Re-run with --apply to write.")
            )
            return

        created = 0
        with transaction.atomic():
            for url, kind, luma_id, country in missing:
                _, was_created = CrawlTarget.objects.get_or_create(
                    url=url,
                    defaults={
                        "kind": kind,
                        "source": CrawlTarget.SOURCE_DISCOVERED,
                        "luma_id": luma_id,
                        "country": country,
                        "status": CrawlTarget.STATUS_PENDING,
                        "priority": 60 if kind == CrawlTarget.KIND_HOST_PROFILE else 55,
                        "depth": 0,
                    },
                )
                created += int(was_created)
        self.stdout.write(self.style.SUCCESS(f"Created {created} sweep target(s)."))
