"""tests/test_recursion.py — Graph traversal with cycles."""
import pytest
from crawler.urls import canonicalise


class TestCanonicalisation:
    """Verifies that canonicalisation prevents cycles in the frontier."""

    def test_cycle_prevention_same_url(self):
        """The same URL in different forms maps to one canonical form."""
        urls = [
            "https://lu.ma/event/xyz",
            "https://luma.com/event/xyz",
            "https://LUMA.COM/event/xyz/",
            "https://luma.com/event/xyz?ref=abc",
        ]
        canonicals = {canonicalise(u) for u in urls}
        assert len(canonicals) == 1


@pytest.mark.django_db
class TestFrontierDedup:
    """Verifies that the frontier prevents duplicate targets."""

    def test_bulk_create_ignores_conflicts(self):
        from lumacrawl.models import CrawlTarget

        url = "https://luma.com/test-dedup-event"
        CrawlTarget.objects.create(url=url, kind="event", status="pending")

        # Bulk create with same URL should not raise
        CrawlTarget.objects.bulk_create(
            [CrawlTarget(url=url, kind="event", status="pending")],
            ignore_conflicts=True,
        )
        assert CrawlTarget.objects.filter(url=url).count() == 1

    def test_multiple_different_urls(self):
        from lumacrawl.models import CrawlTarget

        targets = [
            CrawlTarget(url=f"https://luma.com/event-{i}", kind="event")
            for i in range(5)
        ]
        CrawlTarget.objects.bulk_create(targets, ignore_conflicts=True)
        assert CrawlTarget.objects.filter(url__contains="event-").count() == 5
