"""Tests for Spec 007A: Optional country/region filter for snowball following."""

import pytest
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import Host


@pytest.mark.django_db
def test_snowball_filter_default_allows_all():
    """When no snowball filter is set under ALL scope, relations are enqueued for all countries."""
    spider = LumaSpider(max_depth=5, scope="ALL")
    
    in_event = {
        "luma_id": "evt-in-1",
        "country": "IN",
        "hosts": [{"luma_id": "usr-in-host", "slug": "in-host"}],
        "calendar": {"api_id": "cal-in", "slug": "in-cal"},
    }
    us_event = {
        "luma_id": "evt-us-1",
        "country": "US",
        "hosts": [{"luma_id": "usr-us-host", "slug": "us-host"}],
        "calendar": {"api_id": "cal-us", "slug": "us-cal"},
    }

    in_items = list(spider._enqueue_event_relations(in_event, "https://luma.com/in-event", depth=1))
    assert len(in_items) >= 2  # profile + calendar

    us_items = list(spider._enqueue_event_relations(us_event, "https://luma.com/us-event", depth=1))
    assert len(us_items) >= 2  # profile + calendar


@pytest.mark.django_db
def test_snowball_filter_by_country():
    """snowball_country filters relation following to matching countries only."""
    spider = LumaSpider(max_depth=5, snowball_country="IN")

    in_event = {
        "luma_id": "evt-in-2",
        "country": "IN",
        "hosts": [{"luma_id": "usr-in-host-2", "slug": "in-host-2"}],
        "calendar": {"api_id": "cal-in-2", "slug": "in-cal-2"},
    }
    india_alias_event = {
        "luma_id": "evt-in-alias",
        "country": "India",
        "hosts": [{"luma_id": "usr-alias-host", "slug": "alias-host"}],
    }
    us_event = {
        "luma_id": "evt-us-2",
        "country": "US",
        "hosts": [{"luma_id": "usr-us-host-2", "slug": "us-host-2"}],
        "calendar": {"api_id": "cal-us-2", "slug": "us-cal-2"},
    }
    ca_event = {
        "luma_id": "evt-ca-2",
        "country": "CA",
        "hosts": [{"luma_id": "usr-ca-host", "slug": "ca-host"}],
    }

    # IN and India should yield relations
    assert len(list(spider._enqueue_event_relations(in_event, "https://luma.com/in-2", depth=1))) >= 2
    assert len(list(spider._enqueue_event_relations(india_alias_event, "https://luma.com/alias", depth=1))) >= 1

    # US and CA should be skipped completely
    assert list(spider._enqueue_event_relations(us_event, "https://luma.com/us-2", depth=1)) == []
    assert list(spider._enqueue_event_relations(ca_event, "https://luma.com/ca-2", depth=1)) == []


@pytest.mark.django_db
def test_snowball_filter_by_region():
    """snowball_region filters relation following to matching region/city only."""
    spider = LumaSpider(max_depth=5, snowball_region="Karnataka")

    blr_event = {
        "luma_id": "evt-blr",
        "country": "IN",
        "region": "Karnataka",
        "city": "Bengaluru",
        "hosts": [{"luma_id": "usr-blr-host", "slug": "blr-host"}],
    }
    mum_event = {
        "luma_id": "evt-mum",
        "country": "IN",
        "region": "Maharashtra",
        "city": "Mumbai",
        "hosts": [{"luma_id": "usr-mum-host", "slug": "mum-host"}],
    }

    assert len(list(spider._enqueue_event_relations(blr_event, "https://luma.com/blr", depth=1))) >= 1
    assert list(spider._enqueue_event_relations(mum_event, "https://luma.com/mum", depth=1)) == []
