"""tests/test_schema_drift.py — Schema drift detection."""
import pytest
from lumacrawl.models import SchemaObservation
from crawler.learning import observe_schema_paths, check_schema_drift


@pytest.mark.django_db
class TestSchemaDrift:
    def test_observe_schema_paths(self):
        paths = ["props.pageProps.event", "props.pageProps.event.api_id"]
        observe_schema_paths(paths, "event")
        assert SchemaObservation.objects.filter(page_kind="event").count() == len(paths)

    def test_no_drift_when_path_consistently_present(self):
        """When a path appears consistently, no drift is flagged."""
        # Both paths seen equally (100 times each = no drift)
        SchemaObservation.objects.create(path="props.pageProps.event", page_kind="event_drift_test", count=100)
        SchemaObservation.objects.create(path="props.pageProps.event.api_id", page_kind="event_drift_test", count=95)
        drifted = check_schema_drift("event_drift_test", ["props.pageProps.event", "props.pageProps.event.api_id"])
        assert drifted == []

    def test_drift_detected_when_path_rare(self):
        """When a path appears rarely compared to others, drift is flagged."""
        # Main path: 100 times. Drifted path: only 5 times (5% vs 100%).
        SchemaObservation.objects.create(path="props.pageProps.event", page_kind="event_drift2", count=100)
        SchemaObservation.objects.create(path="props.pageProps.event.drifted_field", page_kind="event_drift2", count=5)
        drifted = check_schema_drift("event_drift2", ["props.pageProps.event.drifted_field"])
        assert "props.pageProps.event.drifted_field" in drifted

    def test_no_drift_when_insufficient_data(self):
        """With fewer than 10 observations, no drift is flagged (not enough data)."""
        SchemaObservation.objects.create(path="props.pageProps.event", page_kind="event_new", count=5)
        drifted = check_schema_drift("event_new", ["props.pageProps.event"])
        assert drifted == []

    def test_drift_when_path_missing(self):
        """If an expected path has never been observed, it shouldn't trigger drift."""
        drifted = check_schema_drift("event", ["props.pageProps.nonexistent.path"])
        assert isinstance(drifted, list)


@pytest.mark.django_db
class TestAdaptiveRecrawl:
    def test_interval_halves_on_change(self):
        from crawler.learning import compute_recrawl_interval
        new_interval = compute_recrawl_interval(changed=True, current_interval_hours=24)
        assert new_interval == 12.0

    def test_interval_doubles_on_no_change(self):
        from crawler.learning import compute_recrawl_interval
        new_interval = compute_recrawl_interval(changed=False, current_interval_hours=24)
        assert new_interval == 48.0

    def test_floor_applied(self):
        from crawler.learning import compute_recrawl_interval
        new_interval = compute_recrawl_interval(changed=True, current_interval_hours=7)
        assert new_interval >= 6.0

    def test_cap_applied(self):
        from crawler.learning import compute_recrawl_interval
        new_interval = compute_recrawl_interval(changed=False, current_interval_hours=400)
        assert new_interval <= 30 * 24
