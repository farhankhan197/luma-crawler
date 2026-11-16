"""tests/test_politeness.py — Confirm polite settings are configured."""
import pytest


def test_robotstxt_obeyed():
    """ROBOTSTXT_OBEY must be True."""
    import os
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    # Read Scrapy settings directly
    from crawler import settings as scrapy_settings
    assert getattr(scrapy_settings, "ROBOTSTXT_OBEY", False) is True


def test_autothrottle_enabled():
    from crawler import settings as scrapy_settings
    assert getattr(scrapy_settings, "AUTOTHROTTLE_ENABLED", False) is True


def test_concurrent_requests_per_domain():
    from crawler import settings as scrapy_settings
    assert getattr(scrapy_settings, "CONCURRENT_REQUESTS_PER_DOMAIN", 999) <= 2


def test_start_delay_at_least_1_5():
    from crawler import settings as scrapy_settings
    assert getattr(scrapy_settings, "AUTOTHROTTLE_START_DELAY", 0) >= 1.5


def test_user_agent_has_contact():
    from crawler import settings as scrapy_settings
    ua = getattr(scrapy_settings, "USER_AGENT", "")
    assert "LumaResearchCrawler" in ua
    assert "mailto:" in ua
