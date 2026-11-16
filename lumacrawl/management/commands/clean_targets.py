"""Find and safely merge malformed or duplicate Luma frontier targets."""

from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from crawler.urls import canonicalise
from lumacrawl.models import CrawlTarget


STATUS_PRECEDENCE = {
    CrawlTarget.STATUS_FAILED: 1,
    CrawlTarget.STATUS_IN_PROGRESS: 2,
    CrawlTarget.STATUS_PENDING: 3,
    CrawlTarget.STATUS_DONE: 4,
    CrawlTarget.STATUS_BLOCKED: 5,
}


def _target_groups(targets):
    groups = defaultdict(list)
    malformed = []
    for target in targets:
        canonical = canonicalise(target.url)
        if not canonical:
            continue
        groups[canonical].append(target)
        if target.url != canonical:
            malformed.append((target, canonical))
    return groups, malformed


def _survivor(targets, canonical_url):
    exact = [target for target in targets if target.url == canonical_url]
    if exact:
        return min(exact, key=lambda target: target.pk)
    return max(
        targets,
        key=lambda target: (
            STATUS_PRECEDENCE.get(target.status, 0),
            target.last_crawled_at is not None,
            target.last_crawled_at,
            target.priority,
            -target.pk,
        ),
    )


class Command(BaseCommand):
    help = "List malformed/duplicate CrawlTargets; use --apply to canonicalise and merge them."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true", help="Apply merges (default is read-only dry run)."
        )

    def handle(self, *args, **options):
        targets = list(CrawlTarget.objects.order_by("pk"))
        groups, malformed = _target_groups(targets)
        duplicate_groups = [
            (canonical, rows) for canonical, rows in groups.items() if len(rows) > 1
        ]
        duplicate_rows = sum(len(rows) - 1 for _, rows in duplicate_groups)

        for target, canonical in malformed:
            self.stdout.write(f"Normalize: {target.url} -> {canonical}")
        for canonical, rows in duplicate_groups:
            survivor = _survivor(rows, canonical)
            merged = [row.pk for row in rows if row.pk != survivor.pk]
            self.stdout.write(
                f"Duplicate group: keep #{survivor.pk} {canonical}; merge IDs {merged}"
            )

        if not options["apply"]:
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run: {len(malformed)} noncanonical targets; "
                    f"{len(duplicate_groups)} duplicate groups; "
                    f"{duplicate_rows} duplicate rows would merge. No rows changed."
                )
            )
            return

        normalized = 0
        merged_count = 0
        with transaction.atomic():
            for canonical, planned_rows in groups.items():
                ids = [row.pk for row in planned_rows]
                current = list(
                    CrawlTarget.objects.select_for_update().filter(pk__in=ids).order_by("pk")
                )
                if not current:
                    continue
                keep = _survivor(current, canonical)
                losing_ids = {row.pk for row in current if row.pk != keep.pk}
                if not losing_ids:
                    if keep.url != canonical:
                        keep.url = canonical
                        keep.save(update_fields=["url"])
                        normalized += 1
                    continue

                children = CrawlTarget.objects.filter(discovered_from_id__in=losing_ids)
                children.update(discovered_from_id=keep.pk)

                status = max(
                    (row.status for row in current),
                    key=lambda value: STATUS_PRECEDENCE.get(value, 0),
                )
                latest_status_row = max(
                    current,
                    key=lambda row: (row.last_crawled_at is not None, row.last_crawled_at, -row.pk),
                )
                parents = [
                    row.discovered_from_id for row in current
                    if row.discovered_from_id and row.discovered_from_id not in losing_ids
                ]
                keep.url = canonical
                keep.status = status
                keep.attempts = max(row.attempts for row in current)
                keep.priority = max(row.priority for row in current)
                keep.depth = min(row.depth for row in current)
                keep.luma_id = keep.luma_id or next((row.luma_id for row in current if row.luma_id), "")
                keep.country = "IN" if any(row.country == "IN" for row in current) else (
                    keep.country or next((row.country for row in current if row.country), "")
                )
                keep.last_status_code = latest_status_row.last_status_code
                keep.last_crawled_at = max(
                    (row.last_crawled_at for row in current if row.last_crawled_at), default=None
                )
                keep.recrawl_after = min(
                    (row.recrawl_after for row in current if row.recrawl_after), default=None
                )
                keep.next_attempt_at = min(
                    (row.next_attempt_at for row in current if row.next_attempt_at), default=None
                )
                keep.discovered_from_id = parents[0] if parents else None
                keep.save()
                CrawlTarget.objects.filter(pk__in=losing_ids).delete()
                normalized += int(any(row.url != canonical for row in current))
                merged_count += len(losing_ids)

        self.stdout.write(
            self.style.SUCCESS(
                f"Applied cleanup: normalized {normalized} groups/targets and merged "
                f"{merged_count} duplicate rows."
            )
        )
