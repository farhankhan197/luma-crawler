"""tests/test_spec007a_scope_setting.py

Tests for:
1. Country normalization (e.g. 'India', 'bharat', 'IN' -> 'IN').
2. Scope configuration setting and re-sweep triggering when scope is widened.
"""
import pytest
from unittest.mock import Mock

from crawler.urls import normalize_country
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import Host


def test_normalize_country_aliases():
    assert normalize_country("India") == "IN"
    assert normalize_country("india") == "IN"
    assert normalize_country("IN") == "IN"
    assert normalize_country("in") == "IN"
    assert normalize_country("Bharat") == "IN"
    assert normalize_country("भारत") == "IN"
    assert normalize_country("United States") == "US"
    assert normalize_country("usa") == "US"
    assert normalize_country("Singapore") == "SG"
    assert normalize_country("") == ""
    assert normalize_country(None) == ""


@pytest.mark.django_db
def test_host_scope_widening_triggers_resweep():
    # Host previously completed under India-only scope ("IN")
    host = Host.objects.create(
        luma_id="usr-scope-test",
        kind=Host.KIND_USER,
        past_events_complete=True,
        past_events_scope="IN",
    )

    # Spider with India-only scope: host is recognized as complete
    spider_in = LumaSpider(scope="IN")
    assert spider_in._is_host_complete_for_scope(host) is True

    # Spider widened to global ("ALL"): host is recognized as INCOMPLETE -> triggers re-sweep!
    spider_all = LumaSpider(scope="ALL")
    assert spider_all._is_host_complete_for_scope(host) is False

    # After host completes under ALL:
    host.past_events_scope = "ALL"
    host.save()
    assert spider_all._is_host_complete_for_scope(host) is True
    assert spider_in._is_host_complete_for_scope(host) is True
