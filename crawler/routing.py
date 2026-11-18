"""
crawler/routing.py
------------------
Pure category scoring for Spec 005. No database or network access: callers pass
small fact dictionaries and a Category-like object, so the function is easy to
unit test and its explanation can be stored verbatim.

Signals, each worth the configured points:
  - Luma already tagged the event with this category
  - a category keyword appears in the title (up to two keywords)
  - a category keyword appears in the description (up to two keywords)
  - a category keyword appears in the event tags (up to two tags)
  - the host usually posts this category

A category's ``weight`` multiplies the raw total; the result is capped at 100.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class CategoryView:
    """The category fields scoring needs; avoids importing Django models."""

    slug: str
    name: str
    keywords: tuple[str, ...]
    weight: float = 1.0


def category_view(category) -> CategoryView:
    return CategoryView(
        slug=(category.slug or "").strip().lower(),
        name=(category.name or "").strip().lower(),
        keywords=tuple(str(k).strip().lower() for k in (category.keywords or []) if str(k).strip()),
        weight=float(category.weight or 1.0),
    )


def _slug_set(values) -> set[str]:
    slugs = set()
    for item in values or []:
        if isinstance(item, dict):
            value = item.get("slug") or item.get("name") or ""
        else:
            value = item
        value = str(value).strip().lower()
        if value:
            slugs.add(value)
    return slugs


def event_facts(event) -> dict:
    """Normalise the Event fields used by scoring."""
    return {
        "title": (event.name or "").strip(),
        "description": (event.description or "").strip(),
        "categories": sorted(_slug_set(event.categories)),
        "tags": sorted(_slug_set(event.tags)),
    }


def _keywords_in(text: str, keywords) -> list[str]:
    """Match keywords as words, so 'ai' does not match inside 'said'."""
    lowered = (text or "").lower()
    hits = []
    for keyword in keywords:
        if not keyword:
            continue
        pattern = r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])"
        if re.search(pattern, lowered):
            hits.append(keyword)
    return hits


def score_category(facts: dict, category: CategoryView, config, host_category_slug: str | None = None) -> dict:
    """Return score, signal list and a human-readable explanation."""
    title = facts.get("title", "")
    description = facts.get("description", "")
    tags = facts.get("tags", [])
    category_slugs = set(facts.get("categories", []))
    weight = float(category.weight or 1.0)

    signals = []
    raw = 0

    matched_luma = (
        category.slug in category_slugs
        or (category.name and category.name in category_slugs)
    )
    if matched_luma:
        raw += config.weight_luma_category
        signals.append(f"Luma category '{category.slug}' +{config.weight_luma_category}")

    title_hits = _keywords_in(title, category.keywords)[:2]
    for keyword in title_hits:
        raw += config.weight_title_keyword
        signals.append(f"title keyword '{keyword}' +{config.weight_title_keyword}")

    description_hits = _keywords_in(description, category.keywords)[:2]
    for keyword in description_hits:
        raw += config.weight_description_keyword
        signals.append(f"description keyword '{keyword}' +{config.weight_description_keyword}")

    tag_hits = sorted(set(category.keywords) & {str(t).strip().lower() for t in tags})[:2]
    for keyword in tag_hits:
        raw += config.weight_tag
        signals.append(f"tag '{keyword}' +{config.weight_tag}")

    if host_category_slug and host_category_slug == category.slug:
        raw += config.weight_host_history
        signals.append(f"host usually posts '{category.slug}' +{config.weight_host_history}")

    weighted = int(round(raw * weight))
    score = max(0, min(100, weighted))

    if signals:
        detail = "; ".join(signals)
        weight_note = f"; weight x{weight:g}" if weight != 1.0 else ""
        explanation = f"{detail} = {score}{weight_note}."
    else:
        explanation = f"No signals for '{category.slug}' = 0."

    return {"score": score, "signals": signals, "explanation": explanation}


def decision_band(score: int, config) -> str:
    """Map a score to routed / review / skipped using the editable thresholds."""
    if score >= config.threshold_routed:
        return "routed"
    if score >= config.threshold_review:
        return "review"
    return "skipped"
