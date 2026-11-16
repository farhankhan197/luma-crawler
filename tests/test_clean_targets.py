"""AC-001-05: CrawlTarget URL variants merge safely, with a read-only default."""

from io import StringIO

import pytest
from django.core.management import call_command

from crawler.urls import canonicalise
from lumacrawl.models import CrawlTarget


@pytest.mark.parametrize(
    "url",
    [
        "https://luma.com/abc",
        "https://luma.com/abc/",
        "https://lu.ma/abc/?ref=feed",
        "https://www.luma.com/abc?ref=feed",
        "luma.com/abc/",
        "lu.ma/abc",
        "https:abc",
    ],
)
def test_luma_url_variants_share_a_canonical_value(url):
    assert canonicalise(url) == "https://luma.com/abc"


@pytest.mark.django_db
def test_clean_targets_defaults_to_dry_run_and_preserves_rows():
    canonical = CrawlTarget.objects.create(
        url="https://luma.com/dry-run-target", kind="event", status="done"
    )
    malformed = CrawlTarget.objects.create(
        url="https:dry-run-target", kind="event", status="failed"
    )
    child = CrawlTarget.objects.create(
        url="https://luma.com/dry-run-child", kind="event", discovered_from=malformed
    )

    output = StringIO()
    call_command("clean_targets", stdout=output)

    assert "Dry run" in output.getvalue()
    assert CrawlTarget.objects.filter(pk__in=[canonical.pk, malformed.pk, child.pk]).count() == 3
    child.refresh_from_db()
    assert child.discovered_from_id == malformed.pk


@pytest.mark.django_db
def test_clean_targets_apply_merges_and_repoints_children():
    canonical = CrawlTarget.objects.create(
        url="https://luma.com/merge-target", kind="event", status="done",
        country="IN", attempts=2, priority=3,
    )
    duplicate = CrawlTarget.objects.create(
        url="https:merge-target", kind="event", status="failed",
        attempts=5, priority=9,
    )
    child = CrawlTarget.objects.create(
        url="https://luma.com/merge-child", kind="event", discovered_from=duplicate
    )

    call_command("clean_targets", "--apply", stdout=StringIO())

    assert CrawlTarget.objects.filter(url="https://luma.com/merge-target").count() == 1
    survivor = CrawlTarget.objects.get(url="https://luma.com/merge-target")
    assert survivor.pk == canonical.pk
    assert survivor.status == "done"
    assert survivor.attempts == 5
    assert survivor.priority == 9
    child.refresh_from_db()
    assert child.discovered_from_id == survivor.pk
