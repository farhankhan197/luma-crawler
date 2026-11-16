"""tests/test_urls.py — URL canonicalisation and page classification."""
import pytest
from crawler.urls import canonicalise, classify_page, PAGE_KIND_DISCOVER, PAGE_KIND_EVENT, PAGE_KIND_HOST, PAGE_KIND_CALENDAR, PAGE_KIND_CITY


class TestCanonicalize:
    def test_lu_ma_rewrite(self):
        assert canonicalise("https://lu.ma/abc") == "https://luma.com/abc"

    def test_uppercase_host(self):
        assert canonicalise("https://LUMA.COM/event/xyz") == "https://luma.com/event/xyz"

    def test_trailing_slash(self):
        assert canonicalise("https://luma.com/abc/") == "https://luma.com/abc"

    def test_query_string_stripped(self):
        assert canonicalise("https://luma.com/abc?ref=x&utm=y") == "https://luma.com/abc"

    def test_lu_ma_query(self):
        assert canonicalise("https://lu.ma/abc?ref=x") == "https://luma.com/abc"

    def test_stable_canonical(self):
        """Same URL should always produce same result."""
        url = "https://luma.com/my-event"
        assert canonicalise(url) == canonicalise(url)

    def test_all_variants_same(self):
        variants = [
            "https://luma.com/my-event",
            "https://LUMA.COM/my-event/",
            "https://lu.ma/my-event",
            "https://luma.com/my-event?foo=bar",
        ]
        canonical = canonicalise(variants[0])
        for v in variants:
            assert canonicalise(v) == canonical, f"Failed for {v}"


class TestClassifyPage:
    def test_discover(self, discover_data):
        assert classify_page(discover_data) == PAGE_KIND_DISCOVER

    def test_event(self, event_data):
        assert classify_page(event_data) == PAGE_KIND_EVENT

    def test_host(self, host_data):
        assert classify_page(host_data) == PAGE_KIND_HOST

    def test_calendar_synthetic(self):
        """Test calendar classification with synthetic correctly-structured data."""
        calendar_data = {
            "props": {
                "pageProps": {
                    "initialData": {
                        "kind": "calendar",
                        "data": {
                            "calendar": {
                                "api_id": "cal-test",
                                "slug": "test-calendar",
                                "name": "Test Calendar"
                            }
                        }
                    }
                }
            }
        }
        assert classify_page(calendar_data) == PAGE_KIND_CALENDAR

    def test_empty(self):
        assert classify_page({}) == "unknown"

    def test_city_synthetic(self):
        """Test city/place classification with synthetic correctly-structured data."""
        city_data = {
            "props": {
                "pageProps": {
                    "initialData": {
                        "kind": "discover-place",
                        "data": {
                            "api_id": "discplace-sf",
                            "slug": "sf",
                            "name": "San Francisco"
                        }
                    }
                }
            }
        }
        assert classify_page(city_data) == PAGE_KIND_CITY
