"""Tests for Spec 007A: Profile whitelisting, PII minimization, and raw_json clearance (REQ-007A-09, AC-007A-08)."""

import pytest
from crawler.items import HostItem
from crawler.parsers.host import parse_host, parse_calendar
from crawler.pipelines import HostPipeline
from lumacrawl.models import Host


@pytest.fixture
def sample_user_next_data():
    return {
        "props": {
            "pageProps": {
                "initialData": {
                    "user": {
                        "api_id": "usr-test-whitelist-123",
                        "username": "sarah_organizer",
                        "name": "Sarah Connor",
                        "first_name": "Sarah",
                        "last_name": "Connor",
                        "bio_short": "Community organizer in Bangalore building tech events.",
                        "avatar_url": "https://images.lumacdn.com/avatars/usr-test-123.jpg",
                        "website": "https://sarahconnor.tech",
                        "timezone": "Asia/Kolkata",
                        "is_verified": True,
                        "instagram_handle": "sarah_tech",
                        "twitter_handle": "sarah_tweets",
                        "linkedin_handle": "sarah-connor-tech",
                        "youtube_handle": "SarahTechTalks",
                        "tiktok_handle": "sarah_tiktok",
                    },
                    "joined_at": "2023-05-10T12:00:00Z",
                    "event_hosted_count": 42,
                    "event_attended_count": 128,
                    "event_together_count": 15,
                    "secret_internal_notes": "sensitive admin note",
                }
            }
        }
    }


def test_parse_host_enforces_profile_whitelist(sample_user_next_data):
    """AC-007A-08: Parsers extract strictly whitelisted public fields, drop other socials, and set raw_json = {}."""
    parsed = parse_host(sample_user_next_data)

    # 1. Whitelisted fields are correctly preserved
    assert parsed["luma_id"] == "usr-test-whitelist-123"
    assert parsed["kind"] == "user"
    assert parsed["slug"] == "sarah_organizer"
    assert parsed["name"] == "Sarah Connor"
    assert parsed["bio"] == "Community organizer in Bangalore building tech events."
    assert parsed["avatar_url"] == "https://images.lumacdn.com/avatars/usr-test-123.jpg"
    assert parsed["website"] == "https://sarahconnor.tech"
    assert parsed["timezone"] == "Asia/Kolkata"
    assert parsed["is_verified"] is True

    # 2. Instagram handle is retained in social_links for Spec 005/008 post attribution
    assert "instagram" in parsed["social_links"]
    assert "sarah_tech" in parsed["social_links"]["instagram"]

    # 3. Dropped social platforms (minimizing PII footprint)
    assert "twitter" not in parsed["social_links"]
    assert "linkedin" not in parsed["social_links"]
    assert "youtube" not in parsed["social_links"]
    assert "tiktok" not in parsed["social_links"]

    # 4. Dropped metadata fields
    assert parsed["joined_at"] is None
    assert parsed["event_attended_count"] is None
    assert parsed["event_together_count"] is None

    # 5. raw_json is strictly wiped to empty dict for user profiles
    assert parsed["raw_json"] == {}


@pytest.mark.django_db
def test_host_pipeline_persists_whitelisted_fields_only(sample_user_next_data):
    """Pipeline persists user host with raw_json = {} and whitelisted socials only."""
    parsed = parse_host(sample_user_next_data)
    item = HostItem(**parsed)

    pipeline = HostPipeline()
    pipeline.process_item(item, None)

    host = Host.objects.get(luma_id="usr-test-whitelist-123")
    assert host.name == "Sarah Connor"
    assert host.slug == "sarah_organizer"
    assert host.website == "https://sarahconnor.tech"
    assert host.raw_json == {}
    assert list(host.social_links.keys()) == ["instagram"]
    assert host.joined_at is None
    assert host.event_attended_count is None
    assert host.event_together_count is None
