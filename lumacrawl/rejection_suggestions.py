"""Detect recurring rejection patterns and generate one-click page-scoped exclusion rules."""

import re
from collections import Counter

from django.core.exceptions import PermissionDenied
from django.db import transaction

from accounts.models import AuditLog
from accounts.permissions import can
from accounts.services import audit
from lumacrawl.models import Post, RoutingRule, SettingsVersion

STOPWORDS = {
    "this", "that", "with", "from", "have", "were", "what", "when", "where",
    "will", "more", "some", "event", "post", "host", "only", "also", "about",
    "setting", "other", "than", "them", "then", "into", "just", "such",
}


def _extract_keywords(text):
    if not text:
        return []
    words = re.findall(r"\b[a-zA-Z]{4,}\b", text.lower())
    return [w for w in words if w not in STOPWORDS]


def detect_rejection_suggestions(page):
    """Scan rejection audit logs on a page; if 5+ rejections share a keyword, propose an exclusion."""
    logs = AuditLog.objects.filter(page=page, action="post.rejected").order_by("-created_at")[:100]
    
    keyword_counter = Counter()
    keyword_samples = {}

    for log in logs:
        text_sources = []
        meta = log.metadata or {}
        if meta.get("reason_text"):
            text_sources.append(str(meta.get("reason_text")))
        if meta.get("reason"):
            text_sources.append(str(meta.get("reason")))

        # If post target exists, include event title if available
        if log.target_id:
            try:
                post = Post.objects.select_related("event").get(pk=int(log.target_id))
                if post.event and post.event.name:
                    text_sources.append(post.event.name)
                if post.reject_reason:
                    text_sources.append(post.reject_reason)
            except (Post.DoesNotExist, ValueError):
                pass

        seen_for_this_log = set()
        for src in text_sources:
            for kw in _extract_keywords(src):
                seen_for_this_log.add(kw)

        for kw in seen_for_this_log:
            keyword_counter[kw] += 1
            if kw not in keyword_samples:
                keyword_samples[kw] = []
            if len(keyword_samples[kw]) < 3:
                keyword_samples[kw].append(meta.get("reason") or "Rejected")

    suggestions = []
    # Check if rule already exists for this keyword on this page
    existing_rules = set(
        RoutingRule.objects.filter(page=page, enabled=True).values_list("name", flat=True)
    )

    for kw, count in keyword_counter.most_common():
        if count >= 5:
            rule_name = f"Exclude '{kw}'"
            if rule_name not in existing_rules:
                suggestions.append({
                    "keyword": kw,
                    "count": count,
                    "reason_summary": f"Found {count} rejections containing keyword '{kw}'.",
                    "proposed_rule_name": rule_name,
                    "samples": keyword_samples.get(kw, []),
                })

    return suggestions


@transaction.atomic
def apply_exclusion_rule(page, keyword, *, actor):
    """Apply a page-scoped RoutingRule exclusion with versioning and audit log."""
    if not can(actor, "manage_routing_rules", page):
        raise PermissionDenied(f"User '{actor}' cannot manage routing rules for page '{page}'.")

    cleaned_keyword = keyword.strip().lower()
    rule_name = f"Exclude '{cleaned_keyword}'"

    # Create page-scoped RoutingRule
    rule = RoutingRule.objects.create(
        page=page,
        name=rule_name,
        conditions={"exclude_keywords": [cleaned_keyword]},
        enabled=True,
    )

    # Save SettingsVersion for revertibility
    SettingsVersion.objects.create(
        model="RoutingRule",
        object_id=str(rule.pk),
        snapshot={
            "page_id": page.pk,
            "name": rule.name,
            "conditions": rule.conditions,
            "enabled": rule.enabled,
        },
        changed_by=actor,
        note=f"Created exclusion rule for '{cleaned_keyword}' from rejection suggestion.",
    )

    # Audit log
    audit(
        action="routing_rule.exclusion_applied",
        actor=actor,
        target=rule,
        page=page,
        metadata={"keyword": cleaned_keyword, "rule_id": rule.pk, "rule_name": rule_name},
    )

    return rule
