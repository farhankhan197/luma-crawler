"""Spec 005 routing service and command (REQ-005-03, 04, 12; AC-005-02/03)."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from lumacrawl import routing_service
from lumacrawl.models import (
    BlocklistKeyword, Category, Event, Host, PageCategory, Post,
    RoutingConfig, Template,
)
from accounts.models import InstagramPage
from lumacrawl.routing_service import (
    REASON_BLOCKLISTED, REASON_DISMISSED, REASON_HOST_OPTED_OUT, REASON_INCOMPLETE,
    REASON_NEVER_PROMOTE, REASON_NO_START, REASON_OUTSIDE_GEOGRAPHY, REASON_PAST,
    REASON_REMOVED, REASON_TOO_FAR, REASON_TOO_SOON, build_page_decisions,
    check_event_eligibility, check_page_eligibility,
)


def make_config(**overrides):
    config = RoutingConfig.load()
    for key, value in overrides.items():
        setattr(config, key, value)
    config.save()
    return config


def make_category(slug="tech", name="Tech", weight=2.0):
    return Category.objects.create(
        slug=slug, name=name, weight=weight,
        keywords=["ai", "robot", "startup"], hashtags=["#TechEvents"],
    )


def make_page(name, categories, slug=None, **kwargs):
    defaults = dict(
        status=InstagramPage.STATUS_PRACTICE, geography=["IN"],
        lead_min_days=0, lead_max_days=365,
    )
    defaults.update(kwargs)
    page = InstagramPage.objects.create(name=name, slug=slug or name.lower().replace(" ", "-"), **defaults)
    for category in categories:
        PageCategory.objects.create(page=page, category=category)
    Template.objects.create(
        page=page, kind=Template.KIND_IMAGE,
        definition={"html": "<div class='poster'>{title}</div>", "css": ".poster{color:#fff;}"},
    )
    Template.objects.create(
        page=page, kind=Template.KIND_CAPTION,
        definition={
            "body": "{title}\n\n{date} · {time}\n{city}{venue_line}\n\nHosted by {host}\n\n{link}\n\n{hashtags}",
            "hashtags": ["#Test"],
            "alt": "Poster for {title}.",
        },
    )
    return page


def make_event(luma_id="evt-1", **kwargs):
    defaults = dict(
        name="AI startup night", url=f"https://lu.ma/{luma_id}",
        start_at=timezone.now() + timezone.timedelta(days=5),
        country="IN", city="Bengaluru", description="Robot demos",
        categories=["tech"], tags=["ai"], is_partial=False,
    )
    defaults.update(kwargs)
    defaults["url"] = defaults.get("url") or f"https://lu.ma/{luma_id}"
    return Event.objects.create(luma_id=luma_id, **defaults)


def decision_for(event, page, config=None):
    config = config or RoutingConfig.load()
    return build_page_decisions(event, [page], config, timezone.now())[0]


@pytest.mark.django_db
class TestEligibility:
    def test_past_event(self):
        event = make_event(start_at=timezone.now() - timezone.timedelta(hours=1))
        assert check_event_eligibility(event)[0] == REASON_PAST

    def test_missing_start(self):
        event = make_event(start_at=None)
        assert check_event_eligibility(event)[0] == REASON_NO_START

    def test_incomplete(self):
        event = make_event(is_partial=True)
        assert check_event_eligibility(event)[0] == REASON_INCOMPLETE

    def test_removed(self):
        event = make_event(is_removed=True)
        assert check_event_eligibility(event)[0] == REASON_REMOVED

    def test_never_promote(self):
        event = make_event(never_promote=True)
        assert check_event_eligibility(event)[0] == REASON_NEVER_PROMOTE

    def test_dismissed(self):
        event = make_event(review_dismissed=True)
        assert check_event_eligibility(event)[0] == REASON_DISMISSED

    def test_host_opted_out(self):
        host = Host.objects.create(luma_id="host-1", name="Hidden", opted_out=True)
        event = make_event()
        event.event_hosts.create(host=host)
        assert check_event_eligibility(event)[0] == REASON_HOST_OPTED_OUT

    def test_too_far_ahead(self):
        category = make_category()
        page = make_page("Tech Events", [category])
        event = make_event(start_at=timezone.now() + timezone.timedelta(days=400))
        assert check_page_eligibility(event, page, RoutingConfig.load())[0] == REASON_TOO_FAR

    def test_too_soon(self):
        category = make_category()
        page = make_page("Tech Events", [category], lead_min_days=7)
        event = make_event(start_at=timezone.now() + timezone.timedelta(days=2))
        assert check_page_eligibility(event, page, RoutingConfig.load())[0] == REASON_TOO_SOON

    def test_outside_geography(self):
        category = make_category()
        page = make_page("Tech Events", [category])
        event = make_event(country="US")
        assert check_page_eligibility(event, page, RoutingConfig.load())[0] == REASON_OUTSIDE_GEOGRAPHY

    def test_unknown_country_is_outside(self):
        category = make_category()
        page = make_page("Tech Events", [category])
        event = make_event(country="")
        assert check_page_eligibility(event, page, RoutingConfig.load())[0] == REASON_OUTSIDE_GEOGRAPHY

    def test_india_alias_is_accepted(self):
        category = make_category()
        page = make_page("Tech Events", [category])
        event = make_event(country="India")
        assert check_page_eligibility(event, page, RoutingConfig.load()) is None

    def test_blocklist(self):
        category = make_category()
        page = make_page("Tech Events", [category])
        BlocklistKeyword.objects.create(keyword="crypto giveaway")
        event = make_event(name="AI crypto giveaway night")
        code, detail = check_page_eligibility(
            event, page, RoutingConfig.load(), blocklist=["crypto giveaway"]
        )
        assert code == REASON_BLOCKLISTED
        assert "crypto giveaway" in detail


@pytest.mark.django_db
class TestDecisionBands:
    def test_routed_middle_and_low(self):
        category = make_category(weight=1.0)
        page = make_page("Tech Events", [category])
        config = make_config(threshold_routed=70, threshold_review=40)

        high = make_event("evt-high", categories=["tech"], name="AI startup night")
        assert decision_for(high, page, config)["outcome"] == "routed"

        middle = make_event("evt-mid", categories=["tech"], name="Quiet meetup", tags=[], description="")
        middle_result = decision_for(middle, page, config)
        assert middle_result["score"] == 40
        assert middle_result["outcome"] == "review"

        low = make_event("evt-low", categories=[], name="Quiet meetup", tags=[], description="")
        low_result = decision_for(low, page, config)
        assert low_result["outcome"] == "skipped"
        assert low_result["code"] == routing_service.REASON_NO_SIGNAL

    def test_every_candidate_has_explanation(self):
        category = make_category()
        page = make_page("Tech Events", [category])
        event = make_event()
        result = decision_for(event, page)
        assert result["reason"]
        assert "Tech:" in result["reason"]

    def test_enabled_rule_routes_a_low_scoring_event(self):
        from lumacrawl.models import RoutingRule

        category = make_category(weight=1.0)
        page = make_page("Tech Events", [category])
        event = make_event("evt-rule", categories=[], name="Founders dinner", tags=[], description="")
        config = make_config()
        assert decision_for(event, page, config)["outcome"] == "skipped"
        RoutingRule.objects.create(
            page=page, name="Founders", conditions={"text_any": ["founders"]}, enabled=True,
        )
        result = decision_for(event, page, config)
        assert result["outcome"] == "routed"
        assert "Founders" in result["reason"]

    def test_disabled_rule_does_not_route(self):
        from lumacrawl.models import RoutingRule

        category = make_category(weight=1.0)
        page = make_page("Tech Events", [category])
        event = make_event("evt-rule-off", categories=[], name="Founders dinner", tags=[], description="")
        RoutingRule.objects.create(
            page=page, name="Founders", conditions={"text_any": ["founders"]}, enabled=False,
        )
        assert decision_for(event, page)["outcome"] == "skipped"


@pytest.mark.django_db
class TestRouteEventsCommand:
    def _run(self, *args):
        out = StringIO()
        call_command("route_events", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_prints_every_decision_and_writes_nothing(self):
        make_config()
        category = make_category()
        make_page("Tech Events", [category])
        make_event()
        output = self._run("--dry-run")
        assert "Dry run" in output
        assert "[routed]" in output
        assert "Tech:" in output
        assert Post.objects.count() == 0
        from lumacrawl.models import RoutingDecision
        assert RoutingDecision.objects.count() == 0

    def test_real_run_creates_one_draft_with_image_caption_and_alt(self, monkeypatch):
        make_config()
        category = make_category()
        page = make_page("Tech Events", [category])
        event = make_event()
        calls = {}

        def fake_assets(event, page, image_template, caption_template, category=None):
            calls["image_template"] = image_template
            return {
                "caption": "Caption text",
                "alt_text": "Alt text",
                "image_path": "x.jpg",
                "image_url": "/media/drafts/x.jpg",
            }

        monkeypatch.setattr(
            "lumacrawl.rendering.render_draft_assets",
            fake_assets,
        )
        self._run()
        post = Post.objects.get(event=event, page=page)
        assert post.state == Post.STATE_DRAFT
        assert post.image_url == "/media/drafts/x.jpg"
        assert post.caption == "Caption text"
        assert post.alt_text == "Alt text"
        assert calls["image_template"] is not None

    def test_three_matching_pages_yield_two_drafts_and_no_duplicates(self, monkeypatch):
        make_config(max_pages_per_event=2)
        category = make_category()
        pages = [make_page(f"Tech {index}", [category]) for index in range(3)]
        event = make_event()
        monkeypatch.setattr(
            "lumacrawl.rendering.render_draft_assets",
            lambda *args, **kwargs: {"caption": "c", "alt_text": "a", "image_url": "i.jpg"},
        )
        self._run()
        assert Post.objects.filter(event=event).count() == 2
        assert {post.page_id for post in Post.objects.filter(event=event)} <= {p.pk for p in pages}
        self._run()
        assert Post.objects.filter(event=event).count() == 2

    def test_recurring_first_occurrence_only(self, monkeypatch):
        make_config(recurring_policy="first")
        category = make_category()
        page = make_page("Tech Events", [category])
        first = make_event(
            "evt-first", start_at=timezone.now() + timezone.timedelta(days=3),
            raw_json={"event": {"recurrence_id": "rec-1"}},
        )
        second = make_event(
            "evt-second", start_at=timezone.now() + timezone.timedelta(days=10),
            raw_json={"event": {"recurrence_id": "rec-1"}},
        )
        monkeypatch.setattr(
            "lumacrawl.rendering.render_draft_assets",
            lambda *args, **kwargs: {"caption": "c", "alt_text": "a", "image_url": "i.jpg"},
        )
        self._run()
        assert Post.objects.filter(event=first, page=page).exists()
        assert not Post.objects.filter(event=second, page=page).exists()

    def test_review_event_gets_decision_but_no_draft(self):
        make_config(threshold_routed=90, threshold_review=30)
        category = make_category(weight=1.0)
        page = make_page("Tech Events", [category])
        event = make_event("evt-review", categories=["tech"], name="Quiet", tags=[], description="")
        output = self._run()
        assert "[review]" in output
        assert not Post.objects.filter(event=event, page=page).exists()
        from lumacrawl.models import RoutingDecision
        assert RoutingDecision.objects.filter(event=event, page=page, outcome="review").exists()
