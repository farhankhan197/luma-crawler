"""Spec 004 classifier tests using the sanitized live fixtures."""
import json
from pathlib import Path

import pytest

from crawler.parsers.classifier import (
    PAGE_KIND_CALENDAR,
    PAGE_KIND_CATEGORY,
    PAGE_KIND_CITY,
    PAGE_KIND_EVENT,
    PAGE_KIND_HOST,
    PAGE_KIND_UNKNOWN,
    classify,
    is_target_mismatch,
    target_kind,
)
from crawler.urls import classify_page

LIVE = Path(__file__).parent / "fixtures" / "live"


def load(name: str) -> dict:
    return json.loads((LIVE / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("event", PAGE_KIND_EVENT),
        ("calendar", PAGE_KIND_CALENDAR),
        ("profile", PAGE_KIND_HOST),
        ("city", PAGE_KIND_CITY),
        ("category", PAGE_KIND_CATEGORY),
    ],
)
def test_live_fixtures_classify_by_shape(fixture, expected):
    assert classify(load(fixture)) == expected
    # The URL-facing helper must agree with the classifier.
    assert classify_page(load(fixture)) == expected


def test_event_fixture_submitted_as_calendar_is_a_mismatch():
    page_kind = classify(load("event"))
    assert is_target_mismatch("host_calendar", page_kind) is True
    assert is_target_mismatch("event", page_kind) is False


def test_category_submitted_as_event_is_a_mismatch():
    assert is_target_mismatch("event", classify(load("category"))) is True


def test_profile_maps_to_host_profile_target():
    assert target_kind(classify(load("profile"))) == "host_profile"
    assert target_kind(classify(load("calendar"))) == "host_calendar"


def test_empty_and_malformed_payloads_are_unknown():
    assert classify({}) == PAGE_KIND_UNKNOWN
    assert classify(None) == PAGE_KIND_UNKNOWN
    assert classify({"props": {"pageProps": {}}}) == PAGE_KIND_UNKNOWN
    assert is_target_mismatch("event", PAGE_KIND_UNKNOWN) is False
