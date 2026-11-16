"""AC-001-07: geocoding is opt-in and stops without saving on a provider 403."""

from unittest.mock import Mock, patch

import pytest
from django.core.management import call_command
from django.test import override_settings
from django.core.management.base import CommandError

from lumacrawl.models import Event


@pytest.mark.django_db
@override_settings(GEOCODER_PROVIDER="none")
def test_geocoder_none_makes_no_request_or_write():
    event = Event.objects.create(luma_id="evt-geocode-none", country="IN", lat=19.07, lng=72.87)

    with patch("lumacrawl.management.commands.geocode_india_events.requests.get") as get:
        call_command("geocode_india_events", limit=1)

    get.assert_not_called()
    event.refresh_from_db()
    assert not event.geocoded_at
    assert not event.geocoded_address


@pytest.mark.django_db
@override_settings(GEOCODER_PROVIDER="nominatim", CRAWLER_CONTACT_EMAIL="crawler@example.org")
def test_nominatim_403_stops_without_saving():
    event = Event.objects.create(luma_id="evt-geocode-blocked", country="IN", lat=19.07, lng=72.87)
    response = Mock(status_code=403)

    with (
        patch("lumacrawl.management.commands.geocode_india_events.requests.get", return_value=response) as get,
        pytest.raises(CommandError, match="403"),
    ):
        call_command("geocode_india_events", limit=1, delay=1.1)

    assert get.call_count == 1
    assert "crawler@example.org" in get.call_args.kwargs["headers"]["User-Agent"]
    event.refresh_from_db()
    assert not event.geocoded_at
    assert not event.geocoded_address
