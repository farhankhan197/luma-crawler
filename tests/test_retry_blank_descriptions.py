"""AC-001-06: bounded retries stop on a block and only apply verified pages."""

from io import StringIO
from unittest.mock import Mock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from scrapy import Request
from scrapy.http import HtmlResponse

from lumacrawl.management.commands.retry_blank_descriptions import (
    Command,
    _DescriptionRetrySpider,
)
from lumacrawl.models import Event


@pytest.mark.django_db
def test_retry_command_rejects_more_than_seven_pages():
    with pytest.raises(CommandError, match="between 1 and 7"):
        call_command("retry_blank_descriptions", limit=8, dry_run=True)


@pytest.mark.django_db
def test_retry_dry_run_lists_only_blank_india_events_without_fetching():
    event = Event.objects.create(
        luma_id="evt-retry-preview", country="IN", slug="retry-preview", description_status="blank"
    )
    Event.objects.create(
        luma_id="evt-retry-other", country="US", slug="retry-other", description_status="blank"
    )
    output = StringIO()

    with patch.object(Command, "_crawl_urls") as crawl:
        call_command("retry_blank_descriptions", dry_run=True, stdout=output)

    crawl.assert_not_called()
    assert event.luma_id in output.getvalue()
    assert "evt-retry-other" not in output.getvalue()


def test_spider_closes_immediately_on_http_403_or_429():
    for status in (403, 429):
        spider = _DescriptionRetrySpider()
        engine = Mock()
        spider._set_crawler(Mock(engine=engine))
        request = Request("https://luma.com/example", meta={"event_id": "evt-example"})
        response = HtmlResponse(request.url, status=status, request=request)

        list(spider.parse(response) or [])

        assert spider.blocked_status == status
        engine.close_spider.assert_called_once_with(spider, reason=f"blocked_http_{status}")


@pytest.mark.django_db
def test_verified_description_updates_only_when_apply_is_explicit():
    event = Event.objects.create(
        luma_id="evt-retry-apply", country="IN", slug="retry-apply", description_status="blank"
    )
    results = ([{
        "event_id": event.luma_id,
        "url": "https://luma.com/retry-apply",
        "status_code": 200,
        "description": "Complete verified description",
        "description_status": "present",
        "error": "",
    }], None)

    with patch.object(Command, "_crawl_urls", return_value=results):
        call_command("retry_blank_descriptions", limit=1, apply=True)

    event.refresh_from_db()
    assert event.description == "Complete verified description"
    assert event.description_status == Event.DESCRIPTION_PRESENT


@pytest.mark.django_db
def test_blocked_retry_never_applies_partial_results():
    event = Event.objects.create(
        luma_id="evt-retry-blocked", country="IN", slug="retry-blocked", description_status="blank"
    )
    partial = ([{
        "event_id": event.luma_id,
        "url": "https://luma.com/retry-blocked",
        "status_code": 200,
        "description": "Partial success before a block",
        "description_status": "present",
        "error": "",
    }], 403)

    with (
        patch.object(Command, "_crawl_urls", return_value=partial),
        pytest.raises(CommandError, match="403"),
    ):
        call_command("retry_blank_descriptions", limit=1, apply=True)

    event.refresh_from_db()
    assert event.description == ""
    assert event.description_status == Event.DESCRIPTION_BLANK
