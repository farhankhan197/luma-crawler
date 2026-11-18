"""AC-005-09 sample: routing accuracy is reported, never marked as passed.

The CSV holds 50 real India events with proposed labels written by the agent.
The owner has not reviewed them yet, so the accuracy is always reported as
"pending owner labels". The test still runs on whatever labels the file holds,
so owner corrections change the reported figure without changing the test.
"""
import csv
from collections import Counter
from datetime import datetime
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

from accounts.models import InstagramPage
from lumacrawl.management.commands.seed_categories import CATEGORY_CATALOG
from lumacrawl.models import (
    Category, Event, PageCategory, RoutingConfig, RoutingDecision, Template,
)

CSV_PATH = Path(__file__).parent / "fixtures" / "routing_sample.csv"
PAGE_LABELS = {"tech-events-placeholder": "tech", "cooking-events-placeholder": "cooking"}


def _category(slug):
    entry = next(item for item in CATEGORY_CATALOG if item[0] == slug)
    return Category.objects.create(
        slug=slug, name=entry[1], keywords=entry[2], hashtags=entry[3], weight=1.0, is_launch=True,
    )


def _page(name, slug, category):
    page = InstagramPage.objects.create(
        name=name, slug=slug, status=InstagramPage.STATUS_PRACTICE,
        geography=["IN"], lead_min_days=0, lead_max_days=365,
    )
    PageCategory.objects.create(page=page, category=category)
    Template.objects.create(
        page=page, kind=Template.KIND_IMAGE,
        definition={"html": "<div>{title}</div>", "css": ""},
    )
    Template.objects.create(
        page=page, kind=Template.KIND_CAPTION,
        definition={"body": "{title}\n\nHosted by {host}\n\n{link}", "alt": "Poster for {title}."},
    )
    return page


def _load_rows():
    with CSV_PATH.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.mark.django_db
def test_sample_accuracy_is_reported_as_pending_owner_labels(capsys):
    rows = _load_rows()
    assert len(rows) == 50
    assert {row["proposed_label"] for row in rows} <= {"tech", "cooking", "none"}
    bands = Counter(row["expected_score_band"] for row in rows)
    assert set(bands) == {"routed", "review", "skipped"}

    tech = _category("tech")
    cooking = _category("cooking")
    tech_page = _page("Tech Events (placeholder)", "tech-events-placeholder", tech)
    cooking_page = _page("Cooking Events (placeholder)", "cooking-events-placeholder", cooking)
    RoutingConfig.load()

    for row in rows:
        Event.objects.create(
            luma_id=row["luma_id"],
            name=row["name"],
            description=row["description"],
            city=row["city"],
            country="India",
            start_at=datetime.fromisoformat(row["start_at"]),
            url=f"https://lu.ma/{row['luma_id']}",
            categories=[],
            tags=[],
            is_partial=False,
        )

    output = StringIO()
    call_command("route_events", "--no-images", stdout=output)

    labels = {row["luma_id"]: row["proposed_label"] for row in rows}
    page_label = {tech_page.pk: "tech", cooking_page.pk: "cooking"}
    routed = RoutingDecision.objects.filter(outcome=RoutingDecision.OUTCOME_ROUTED)
    correct = sum(
        1 for decision in routed
        if labels.get(decision.event.luma_id) == page_label.get(decision.page_id)
    )
    total = routed.count()
    accuracy = (correct / total) if total else None

    if total:
        report = (
            f"AC-005-09 sample accuracy: {correct}/{total} = {accuracy:.1%} "
            "on 50 proposed labels (pending owner labels; not marked as passed)."
        )
    else:
        report = (
            "AC-005-09 sample accuracy: no auto-routed events in the sample "
            "(pending owner labels; not marked as passed)."
        )
    print(report)
    assert "pending owner labels" in report
    if total:
        assert 0.0 <= accuracy <= 1.0
    else:
        assert total == 0
