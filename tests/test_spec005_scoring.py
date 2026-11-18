"""Spec 005 pure scoring (REQ-005-02, AC-005-01)."""
from types import SimpleNamespace

import pytest

from crawler.routing import CategoryView, decision_band, event_facts, score_category


def config(**overrides):
    values = dict(
        weight_luma_category=40,
        weight_title_keyword=20,
        weight_description_keyword=10,
        weight_tag=10,
        weight_host_history=20,
        threshold_routed=70,
        threshold_review=40,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def category(slug="tech", name="Tech", keywords=("ai", "robot", "startup"), weight=1.0):
    return CategoryView(slug=slug, name=name, keywords=keywords, weight=weight)


def facts(title="", description="", categories=(), tags=()):
    return {
        "title": title,
        "description": description,
        "categories": list(categories),
        "tags": list(tags),
    }


@pytest.mark.parametrize(
    "given,expected,expected_signal",
    [
        (facts(title="A meetup", categories=["tech"]), 40, "Luma category"),
        (facts(title="AI meetup"), 20, "title keyword 'ai'"),
        (facts(title="AI and robot night"), 40, "title keyword"),
        (facts(title="AI robot startup night"), 40, "title keyword"),
        (facts(description="A robot and startup demo"), 20, "description keyword"),
        (facts(tags=["ai", "robot", "startup"]), 20, "tag"),
        (facts(title="AI robot startup", categories=["tech"], description="ai robot", tags=["ai", "robot"]), 100, "tag 'ai'"),
    ],
)
def test_score_table_matches_exactly(given, expected, expected_signal):
    result = score_category(given, category(), config())
    assert result["score"] == expected
    assert expected_signal in result["explanation"]
    assert result["explanation"].endswith(".")


def test_host_history_adds_points():
    result = score_category(facts(title="AI meetup"), category(), config(), host_category_slug="tech")
    assert result["score"] == 40
    assert "host usually posts" in result["explanation"]


def test_category_weight_multiplies_and_caps():
    result = score_category(facts(categories=["tech"]), category(weight=2.0), config())
    assert result["score"] == 80
    assert "weight x2" in result["explanation"]
    capped = score_category(
        facts(title="AI robot startup", categories=["tech"], description="ai robot", tags=["ai", "robot"]),
        category(weight=3.0), config(),
    )
    assert capped["score"] == 100


def test_short_keyword_needs_a_word_boundary():
    assert score_category(facts(title="Chair repair workshop"), category(), config())["score"] == 0
    assert score_category(facts(title="AI meetup"), category(), config())["score"] == 20


def test_words_do_not_match_inside_longer_words():
    food = CategoryView(slug="cooking", name="Food & Drink", keywords=("food", "chai"), weight=1.0)
    assert score_category(facts(title="Seafood market"), food, config())["score"] == 0


def test_no_signals_is_zero_with_explanation():
    result = score_category(facts(title="Nothing relevant"), category(), config())
    assert result["score"] == 0
    assert "No signals" in result["explanation"]
    assert result["signals"] == []


def test_decision_bands_follow_thresholds():
    cfg = config()
    assert decision_band(70, cfg) == "routed"
    assert decision_band(69, cfg) == "review"
    assert decision_band(40, cfg) == "review"
    assert decision_band(39, cfg) == "skipped"


def test_event_facts_normalise_dicts_and_strings():
    event = SimpleNamespace(
        name=" AI Night ",
        description="Robots",
        categories=[{"slug": "tech"}, "AI"],
        tags=[{"name": "Startup"}, "ai"],
    )
    result = event_facts(event)
    assert result["title"] == "AI Night"
    assert result["categories"] == ["ai", "tech"]
    assert result["tags"] == ["ai", "startup"]
