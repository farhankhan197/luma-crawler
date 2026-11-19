"""
tests/conftest.py
-----------------
Shared pytest fixtures.
"""
import json
import os
import sqlite3
from pathlib import Path

import pytest

# Safety guard: Refuse to open production db.sqlite3 in test environment
_LIVE_DB_PATH = (Path(__file__).resolve().parent.parent / "db.sqlite3").resolve()
_ORIG_SQLITE3_CONNECT = sqlite3.connect


def _guarded_sqlite3_connect(*args, **kwargs):
    target = ""
    if args:
        target = str(args[0])
    elif "database" in kwargs:
        target = str(kwargs["database"])

    if target and target != ":memory:" and not target.startswith("file:memorydb"):
        try:
            target_path = Path(target).resolve()
            if target_path == _LIVE_DB_PATH:
                raise RuntimeError(
                    f"SAFETY GUARD ACTIVATED: Connection to production database '{_LIVE_DB_PATH}' "
                    "is strictly forbidden in test executions!"
                )
        except (ValueError, OSError):
            pass
    return _ORIG_SQLITE3_CONNECT(*args, **kwargs)


sqlite3.connect = _guarded_sqlite3_connect

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def discover_data():
    """Load the discover page __NEXT_DATA__ fixture."""
    path = FIXTURES_DIR / "discover.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    # Minimal synthetic fixture
    return {
        "props": {
            "pageProps": {
                "initialData": {
                    "kind": "discover",
                    "cities": [
                        {"slug": "sf", "api_id": "city-sf", "name": "San Francisco"},
                        {"slug": "nyc", "api_id": "city-nyc", "name": "New York"},
                        {"slug": "london", "api_id": "city-london", "name": "London"},
                    ],
                    "categories": [
                        {"slug": "tech", "api_id": "cat-tech", "name": "Technology"},
                        {"slug": "music", "api_id": "cat-music", "name": "Music"},
                    ],
                    "events": [
                        {"api_id": "evt-001", "slug": "test-event", "url": "https://luma.com/test-event", "name": "Test Event"},
                    ],
                }
            }
        }
    }


@pytest.fixture
def event_data():
    """Load the event page __NEXT_DATA__ fixture."""
    path = FIXTURES_DIR / "event.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "props": {
            "pageProps": {
                "event": {
                    "api_id": "evt-abc123",
                    "slug": "test-ai-summit",
                    "name": "Test AI Summit",
                    "description": "A test AI conference.",
                    "start_at": "2026-11-15T09:00:00Z",
                    "end_at": "2026-11-15T18:00:00Z",
                    "timezone": "America/New_York",
                    "cover_url": "https://images.lumacdn.com/event-covers/test.jpg",
                    "visibility": "public",
                    "location_type": "offline",
                    "geo": {"latitude": 40.7128, "longitude": -74.0060, "city": "New York", "country": "US"},
                    "place": {"name": "Test Venue", "address": "123 Main St", "city": "New York"},
                    "is_free": False,
                    "ticket_types": [
                        {"name": "General", "price": 50.0, "currency": "USD"},
                        {"name": "VIP", "price": 150.0, "currency": "USD"},
                    ],
                    "capacity": 300,
                    "sold_out": False,
                    "requires_approval": False,
                    "categories": ["technology", "ai"],
                    "tags": ["ai", "ml", "conference"],
                },
                "hosts": [
                    {
                        "api_id": "usr-host1",
                        "username": "alice",
                        "name": "Alice Smith",
                        "avatar_url": "https://images.lumacdn.com/avatars/alice.jpg",
                        "role": "creator",
                    }
                ],
            }
        }
    }


@pytest.fixture
def host_data():
    """Load the host profile __NEXT_DATA__ fixture."""
    path = FIXTURES_DIR / "host.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "props": {
            "pageProps": {
                "user": {
                    "api_id": "usr-host1",
                    "username": "alice",
                    "name": "Alice Smith",
                    "bio": "Event organizer and tech enthusiast.",
                    "avatar_url": "https://images.lumacdn.com/avatars/alice.jpg",
                    "website": "https://alice.example.com",
                    "social_links": [
                        {"type": "twitter", "url": "https://twitter.com/alice"},
                    ],
                },
                "events": [
                    {"api_id": "evt-abc123", "slug": "test-ai-summit", "name": "Test AI Summit"},
                    {"api_id": "evt-xyz789", "slug": "another-event", "name": "Another Event"},
                ],
            }
        }
    }


@pytest.fixture
def calendar_data():
    """Calendar page __NEXT_DATA__ fixture."""
    path = FIXTURES_DIR / "calendar.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "props": {
            "pageProps": {
                "calendar": {
                    "api_id": "cal-org1",
                    "slug": "techorg",
                    "name": "TechOrg Calendar",
                    "description": "Events by TechOrg.",
                    "logo_url": "https://images.lumacdn.com/logos/techorg.jpg",
                },
                "events": [
                    {"api_id": "evt-cal1", "slug": "techorg-event-1", "name": "TechOrg Event 1"},
                ],
            }
        }
    }
