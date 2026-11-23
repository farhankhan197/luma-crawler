"""
lumacrawl/routing_service.py
----------------------------
Spec 005 routing: eligibility, scoring, decision bands, page caps and drafts.

The decision logic is deliberately separate from image rendering and from the
command wrapper so it can be unit-tested and reused by dry runs, the Needs
review page and the ``route_events`` command.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from django.utils import timezone

from crawler.routing import category_view, decision_band, event_facts, score_category
from lumacrawl.models import Event, Post, RoutingDecision, RoutingRule

# Every skip has a stable code so the UI and tests can rely on it.
REASON_PAST = "past"
REASON_NO_START = "no_start"
REASON_TOO_FAR = "too_far_ahead"
REASON_TOO_SOON = "too_soon"
REASON_OUTSIDE_GEOGRAPHY = "outside_geography"
REASON_INCOMPLETE = "incomplete"
REASON_BLOCKLISTED = "blocklisted"
REASON_HOST_OPTED_OUT = "host_opted_out"
REASON_NEVER_PROMOTE = "never_promote"
REASON_DISMISSED = "dismissed"
REASON_REMOVED = "removed"
REASON_RECURRING = "recurring"
REASON_PAGE_CAP = "page_cap"
REASON_NO_SIGNAL = "no_signal"
REASON_NO_CATEGORY = "no_category"
REASON_OUT_OF_SCOPE = "out_of_scope"

REASON_LABELS = {
    REASON_PAST: "Event has already started",
    REASON_NO_START: "Event has no start time",
    REASON_TOO_FAR: "Event is beyond the page's lead-time window",
    REASON_TOO_SOON: "Event starts sooner than the page's minimum lead time",
    REASON_OUTSIDE_GEOGRAPHY: "Event is outside the page's geography",
    REASON_INCOMPLETE: "Event record is incomplete",
    REASON_BLOCKLISTED: "Event matches a blocklist keyword",
    REASON_HOST_OPTED_OUT: "A host has opted out",
    REASON_NEVER_PROMOTE: "Event is marked never promote",
    REASON_DISMISSED: "An editor dismissed this event",
    REASON_REMOVED: "Event was removed from Luma",
    REASON_RECURRING: "Recurring series is set to first occurrence only",
    REASON_PAGE_CAP: "Page already reached the per-event page limit",
    REASON_NO_SIGNAL: "Score is below the review threshold",
    REASON_NO_CATEGORY: "Page has no category configured",
    REASON_OUT_OF_SCOPE: "Event is flagged as out of scope",
}

# Luma writes country names in several forms; treat these as India.
INDIA_ALIASES = {"in", "ind", "india", "bharat", "भारत", "republic of india"}


def _normalise_country(value) -> str:
    return str(value or "").strip().lower()


def country_matches(event_country, accepted) -> bool:
    """True when the event country is in the page's accepted list."""
    if not accepted:
        return True
    event_value = _normalise_country(event_country)
    if not event_value:
        # An unknown country is outside a restricted page, by design.
        return False
    aliases = {_normalise_country(item) for item in accepted}
    if "in" in aliases and event_value in INDIA_ALIASES:
        return True
    return event_value in aliases


def blocklist_hit(event, keywords) -> str:
    haystack = f"{event.name or ''}\n{event.description or ''}".lower()
    for keyword in keywords:
        cleaned = str(keyword or "").strip().lower()
        if cleaned and cleaned in haystack:
            return cleaned
    return ""


def host_has_opted_out(event) -> bool:
    if event.calendar_id and event.calendar and (
        event.calendar.opted_out or event.calendar.excluded
    ):
        return True
    return event.event_hosts.filter(host__opted_out=True).exists() or event.event_hosts.filter(
        host__excluded=True
    ).exists()


def series_key(event) -> str:
    """Return an explicit Luma recurrence id when the payload carries one."""
    raw = event.raw_json or {}
    if isinstance(raw, dict):
        direct = raw.get("recurrence_id")
        if direct:
            return str(direct)
        inner = raw.get("event")
        if isinstance(inner, dict) and inner.get("recurrence_id"):
            return str(inner["recurrence_id"])
    return ""


def check_event_eligibility(event, now=None) -> tuple[str, str] | None:
    """Return ``(code, detail)`` for the first event-level skip, else None."""
    now = now or timezone.now()
    if getattr(event, "is_out_of_scope", False):
        return REASON_OUT_OF_SCOPE, REASON_LABELS[REASON_OUT_OF_SCOPE]
    if event.is_removed:
        return REASON_REMOVED, REASON_LABELS[REASON_REMOVED]
    if event.never_promote:
        return REASON_NEVER_PROMOTE, REASON_LABELS[REASON_NEVER_PROMOTE]
    if event.review_dismissed:
        return REASON_DISMISSED, REASON_LABELS[REASON_DISMISSED]
    if event.is_partial or not (event.name or "").strip() or not (event.url or "").strip():
        return REASON_INCOMPLETE, REASON_LABELS[REASON_INCOMPLETE]
    if event.start_at is None:
        return REASON_NO_START, REASON_LABELS[REASON_NO_START]
    if event.start_at <= now:
        return REASON_PAST, REASON_LABELS[REASON_PAST]
    if host_has_opted_out(event):
        return REASON_HOST_OPTED_OUT, REASON_LABELS[REASON_HOST_OPTED_OUT]
    return None


def check_page_eligibility(event, page, config, now=None, blocklist=()) -> tuple[str, str] | None:
    """Return ``(code, detail)`` for the first page-specific skip, else None."""
    now = now or timezone.now()
    lead_min = timedelta(days=page.lead_min_days or 0)
    lead_max = timedelta(days=page.lead_max_days or 0)
    if page.lead_min_days and event.start_at < now + lead_min:
        return REASON_TOO_SOON, (
            f"{REASON_LABELS[REASON_TOO_SOON]} (starts before "
            f"{page.lead_min_days} day(s) from now)"
        )
    if page.lead_max_days and event.start_at > now + lead_max:
        return REASON_TOO_FAR, (
            f"{REASON_LABELS[REASON_TOO_FAR]} (more than {page.lead_max_days} days ahead)"
        )
    if not country_matches(event.country, page.geography):
        return REASON_OUTSIDE_GEOGRAPHY, (
            f"{REASON_LABELS[REASON_OUTSIDE_GEOGRAPHY]} ({event.country or 'unknown'}; "
            f"page accepts {', '.join(page.geography) or 'any'})"
        )
    hit = blocklist_hit(event, blocklist)
    if hit:
        return REASON_BLOCKLISTED, f"{REASON_LABELS[REASON_BLOCKLISTED]}: '{hit}'"
    return None


def rule_matches(rule, event) -> bool:
    """Evaluate a RoutingRule's conditions against one event."""
    conditions = rule.conditions or {}
    text = f"{event.name or ''}\n{event.description or ''}".lower()
    category_values = set()
    for item in event.categories or []:
        if isinstance(item, dict):
            for key in ("slug", "name"):
                if item.get(key):
                    category_values.add(str(item[key]).strip().lower())
        else:
            category_values.add(str(item).strip().lower())

    def values(key):
        return [str(value).strip().lower() for value in conditions.get(key, []) if str(value).strip()]

    category_any = values("category_any")
    if category_any and not category_values.intersection(category_any):
        return False
    text_any = values("text_any")
    if text_any and not any(value in text for value in text_any):
        return False
    city_in = values("city_in")
    if city_in and (event.city or "").strip().lower() not in city_in:
        return False
    text_not = values("text_not")
    if text_not and any(value in text for value in text_not):
        return False
    return True


def host_history_category(event, page, config) -> str:
    """Most common category slug the event's hosts have posted before."""
    allowed = set(page.page_categories.values_list("category__slug", flat=True))
    if not allowed:
        return ""
    host_ids = list(event.event_hosts.values_list("host_id", flat=True))
    if event.calendar_id:
        host_ids.append(event.calendar_id)
    if not host_ids:
        return ""
    recent = (
        Event.objects.filter(event_hosts__host_id__in=host_ids)
        .exclude(pk=event.pk)
        .order_by("-start_at")
        .values_list("categories", flat=True)[:200]
    )
    counts = Counter()
    for values in recent:
        for item in values or []:
            if isinstance(item, dict):
                slug = item.get("slug") or item.get("name") or ""
            else:
                slug = item
            slug = str(slug).strip().lower()
            if slug in allowed:
                counts[slug] += 1
    if not counts:
        return ""
    return counts.most_common(1)[0][0]


def score_page(event, facts, page, config, host_slug="") -> dict | None:
    """Best category score for one page, with its explanation."""
    best = None
    for link in page.page_categories.select_related("category"):
        category = link.category
        result = score_category(facts, category_view(category), config, host_slug)
        candidate = {
            "page": page,
            "category": category,
            "score": result["score"],
            "explanation": f"{category.name}: {result['explanation']}",
            "signals": result["signals"],
        }
        if best is None or candidate["score"] > best["score"]:
            best = candidate
    return best


def build_page_decisions(event, pages, config, now, blocklist=()):
    """Return one candidate per page with eligibility, score and band."""
    event_skip = check_event_eligibility(event, now)
    facts = event_facts(event)
    candidates = []
    for page in pages:
        if not page.page_categories.exists():
            continue
        if event_skip:
            code, detail = event_skip
            candidates.append({
                "page": page, "score": 0, "outcome": RoutingDecision.OUTCOME_SKIPPED,
                "reason": f"{code}: {detail}", "code": code, "category": None,
            })
            continue
        page_skip = check_page_eligibility(event, page, config, now, blocklist)
        if page_skip:
            code, detail = page_skip
            candidates.append({
                "page": page, "score": 0, "outcome": RoutingDecision.OUTCOME_SKIPPED,
                "reason": f"{code}: {detail}", "code": code, "category": None,
            })
            continue
        host_slug = host_history_category(event, page, config)
        scored = score_page(event, facts, page, config, host_slug)
        if scored is None:
            candidates.append({
                "page": page, "score": 0, "outcome": RoutingDecision.OUTCOME_SKIPPED,
                "reason": f"{REASON_NO_CATEGORY}: {REASON_LABELS[REASON_NO_CATEGORY]}",
                "code": REASON_NO_CATEGORY, "category": None,
            })
            continue
        outcome = decision_band(scored["score"], config)
        code = "" if outcome != RoutingDecision.OUTCOME_SKIPPED else REASON_NO_SIGNAL
        reason = scored["explanation"]
        for rule in RoutingRule.objects.filter(page=page, enabled=True):
            if rule_matches(rule, event):
                outcome = RoutingDecision.OUTCOME_ROUTED
                code = ""
                reason = f"Rule '{rule.name}' matched; {reason}"
                break
        if outcome == RoutingDecision.OUTCOME_SKIPPED:
            reason = f"{REASON_NO_SIGNAL}: {reason}"
        candidates.append({
            "page": page, "score": scored["score"], "outcome": outcome,
            "reason": reason, "code": code, "category": scored["category"],
        })
    return candidates


def apply_page_cap(candidates, limit):
    """Keep the best ``limit`` routed pages; mark the rest as capped."""
    routed = [item for item in candidates if item["outcome"] == RoutingDecision.OUTCOME_ROUTED]
    routed.sort(key=lambda item: (-item["score"], item["page"].pk))
    for item in routed[limit:]:
        item["outcome"] = RoutingDecision.OUTCOME_SKIPPED
        item["code"] = REASON_PAGE_CAP
        item["reason"] = f"{REASON_PAGE_CAP}: {REASON_LABELS[REASON_PAGE_CAP]}"
    return candidates


def first_occurrence_seen(event, page) -> bool:
    """True when another event in the same series already has a post on the page."""
    key = series_key(event)
    if not key:
        return False
    for other in Event.objects.filter(start_at__lt=event.start_at).exclude(pk=event.pk):
        if series_key(other) == key and Post.objects.filter(page=page, event=other).exists():
            return True
    return False


def apply_recurring_policy(event, candidates, config):
    if config.recurring_policy != "first":
        return candidates
    for item in candidates:
        if item["outcome"] != RoutingDecision.OUTCOME_ROUTED:
            continue
        if first_occurrence_seen(event, item["page"]):
            item["outcome"] = RoutingDecision.OUTCOME_SKIPPED
            item["code"] = REASON_RECURRING
            item["reason"] = f"{REASON_RECURRING}: {REASON_LABELS[REASON_RECURRING]}"
    return candidates


def route_events_batch(events, pages, config, now, blocklist=()):
    """Yield ``(event, candidates)`` after cap and recurring rules."""
    for event in events:
        candidates = build_page_decisions(event, pages, config, now, blocklist)
        candidates = apply_page_cap(candidates, config.max_pages_per_event or 2)
        candidates = apply_recurring_policy(event, candidates, config)
        yield event, candidates


def record_decisions(event, candidates, run_id):
    """Write one RoutingDecision per considered page; return routed candidates."""
    for item in candidates:
        RoutingDecision.objects.create(
            event=event,
            page=item["page"],
            outcome=item["outcome"],
            score=item["score"],
            reason=item["reason"],
            run_id=run_id,
        )
    return [item for item in candidates if item["outcome"] == RoutingDecision.OUTCOME_ROUTED]


def create_draft(event, page, category=None, images=True):
    """Create exactly one Draft Post for a page/event, or return None.

    Rendering errors leave the draft visible in the Failed state and are
    re-raised so the caller can report them.
    """
    from lumacrawl import rendering
    from lumacrawl.models import Template

    if Post.objects.filter(page=page, event=event).exists():
        return None
    image_template = (
        page.templates.filter(kind=Template.KIND_IMAGE, is_active=True)
        .order_by("-version").first()
    )
    caption_template = (
        page.templates.filter(kind=Template.KIND_CAPTION, is_active=True)
        .order_by("-version").first()
    )
    if caption_template is None:
        return None
    post = Post.objects.create(
        page=page, event=event, state=Post.STATE_DRAFT,
        event_snapshot={
            "name": event.name, "url": event.url, "start_at": str(event.start_at),
            "city": event.city, "venue": event.venue_name,
        },
    )
    try:
        if images and image_template is not None:
            assets = rendering.render_draft_assets(
                event, page, image_template, caption_template, category
            )
        else:
            assets = {
                "caption": rendering.render_caption(event, page, caption_template, category),
                "alt_text": rendering.render_alt_text(event, page, caption_template, category),
                "image_url": "",
            }
        post.caption = assets["caption"]
        post.alt_text = assets["alt_text"]
        post.image_url = assets.get("image_url", "")
        post.save(update_fields=["caption", "alt_text", "image_url", "updated_at"])
        return post
    except Exception as exc:
        post.state = Post.STATE_FAILED
        post.error = str(exc)[:2000]
        post.save(update_fields=["state", "error", "updated_at"])
        raise
