import pytest
from scrapy.http import Request, Response
from scrapy.spidermiddlewares.httperror import HttpError
from twisted.python.failure import Failure

from crawler.pipelines import FrontierPipeline, HostPipeline
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import CrawlTarget, Host


@pytest.mark.django_db
def test_401_marks_host_and_target_restricted_and_stops_retrying():
    host = Host.objects.create(luma_id="cal-401test", kind=Host.KIND_CALENDAR, name="Private Cal")
    target = CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-401test&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-401test",
        status=CrawlTarget.STATUS_IN_PROGRESS,
    )
    spider = LumaSpider()
    req = Request(
        url=target.url,
        meta={
            "target_id": target.pk,
            "target_url": target.url,
            "sweep_route": "calendar",
            "sweep_host_luma_id": "cal-401test",
            "sweep_period": "past",
        },
    )
    resp = Response(url=target.url, status=401, request=req)
    failure = Failure(HttpError(resp, "Ignoring non-200 response"))
    failure.request = req

    spider.errback(failure)

    host.refresh_from_db()
    target.refresh_from_db()
    assert host.is_restricted is True
    assert target.status == CrawlTarget.STATUS_RESTRICTED
    assert target.last_status_code == 401
    assert target.next_attempt_at is None


@pytest.mark.django_db
def test_member_only_host_marked_restricted_in_pipeline():
    HostPipeline._save_host({
        "luma_id": "cal-memberonly",
        "kind": "calendar",
        "name": "Member Only",
        "raw_json": {"access_level": "member-only"},
    })
    host = Host.objects.get(luma_id="cal-memberonly")
    assert host.is_restricted is True


@pytest.mark.django_db
def test_completed_host_and_restricted_host_skipped_without_request():
    Host.objects.create(luma_id="cal-done", kind=Host.KIND_CALENDAR, past_events_complete=True)
    Host.objects.create(luma_id="cal-restr", kind=Host.KIND_CALENDAR, is_restricted=True)
    Host.objects.create(luma_id="cal-todo", kind=Host.KIND_CALENDAR, past_events_complete=False)

    CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-done&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-done",
        status=CrawlTarget.STATUS_PENDING,
    )
    CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-restr&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-restr",
        status=CrawlTarget.STATUS_PENDING,
    )
    CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-todo&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-todo",
        status=CrawlTarget.STATUS_PENDING,
    )

    spider = LumaSpider(only="calendars", dry_run="true")
    requests = list(spider._claim_and_yield_batch())
    assert requests == []
    assert CrawlTarget.objects.get(luma_id="cal-done").status == CrawlTarget.STATUS_PENDING
    assert CrawlTarget.objects.get(luma_id="cal-restr").status == CrawlTarget.STATUS_PENDING
    assert CrawlTarget.objects.get(luma_id="cal-todo").status == CrawlTarget.STATUS_DONE


@pytest.mark.django_db
def test_frontier_pipeline_deduplicates_by_kind_and_luma_id():
    FrontierPipeline._save_target({
        "url": "https://api.luma.com/calendar/get-items?calendar_api_id=cal-dup1&period=past&pagination_limit=20",
        "kind": CrawlTarget.KIND_CALENDAR_HISTORY,
        "luma_id": "cal-dup1",
    })
    FrontierPipeline._save_target({
        "url": "https://api.luma.com/calendar/get-items?calendar_api_id=cal-dup1&pagination_limit=50&period=past",
        "kind": CrawlTarget.KIND_CALENDAR_HISTORY,
        "luma_id": "cal-dup1",
    })
    assert CrawlTarget.objects.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY, luma_id="cal-dup1").count() == 1
