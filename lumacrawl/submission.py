"""Typed, canonical URL submission and priority queue actions."""

import csv
from urllib.parse import urlparse

from django.core.exceptions import ValidationError
from django.db import transaction

from accounts.services import audit
from crawler.urls import canonicalise, is_luma_url
from lumacrawl.models import CrawlTarget, UrlSubmission

_TYPE_TO_KIND = {
    UrlSubmission.TYPE_EVENT: CrawlTarget.KIND_EVENT,
    UrlSubmission.TYPE_CALENDAR: CrawlTarget.KIND_HOST_CALENDAR,
    UrlSubmission.TYPE_USER_PROFILE: CrawlTarget.KIND_HOST_PROFILE,
    UrlSubmission.TYPE_CITY: CrawlTarget.KIND_CITY,
    UrlSubmission.TYPE_CATEGORY: CrawlTarget.KIND_CATEGORY,
}


def _declared_type_matches(declared_type, canonical_url):
    path = urlparse(canonical_url).path.strip("/")
    parts = [part for part in path.split("/") if part]
    if declared_type == UrlSubmission.TYPE_USER_PROFILE:
        return len(parts) == 2 and parts[0].casefold() == "user"
    if declared_type == UrlSubmission.TYPE_CATEGORY:
        return len(parts) >= 2 and parts[0].casefold() == "discover"
    if declared_type == UrlSubmission.TYPE_EVENT:
        return len(parts) == 1 and parts[0].casefold() not in {"discover", "user"}
    if declared_type == UrlSubmission.TYPE_CALENDAR:
        return len(parts) == 2 and parts[0].casefold() == "calendar"
    if declared_type == UrlSubmission.TYPE_CITY:
        # City pages have explicit discover/place paths; calendar and event URLs
        # share opaque slugs and require response parsing for final confirmation.
        return len(parts) >= 2 and parts[0].casefold() in {"city", "place", "discover"}
    return False


@transaction.atomic
def submit_url(*, actor, declared_type, url, recrawl=False, source=CrawlTarget.SOURCE_MANUAL):
    if declared_type not in _TYPE_TO_KIND:
        raise ValidationError("Choose one of the supported URL types.")
    canonical = canonicalise(url)
    if not canonical or not is_luma_url(canonical):
        submission = UrlSubmission.objects.create(
            submitted_by=actor, declared_type=declared_type, url=url,
            canonical_url=canonical, status=UrlSubmission.STATUS_INVALID,
            error_message="Enter a valid Luma URL.", recrawl=recrawl,
        )
        return submission
    if not _declared_type_matches(declared_type, canonical):
        return UrlSubmission.objects.create(
            submitted_by=actor, declared_type=declared_type, url=url,
            canonical_url=canonical, status=UrlSubmission.STATUS_TYPE_MISMATCH,
            error_message="The URL shape does not match the declared type.", recrawl=recrawl,
        )

    target = CrawlTarget.objects.filter(url=canonical).first()
    if target and target.kind != _TYPE_TO_KIND[declared_type]:
        return UrlSubmission.objects.create(
            submitted_by=actor, declared_type=declared_type, url=url,
            canonical_url=canonical, status=UrlSubmission.STATUS_TYPE_MISMATCH,
            error_message="The existing URL is stored with a different type.", target=target, recrawl=recrawl,
        )
    if target:
        if not recrawl:
            return UrlSubmission.objects.create(
                submitted_by=actor, declared_type=declared_type, url=url,
                canonical_url=canonical, status=UrlSubmission.STATUS_DUPLICATE,
                error_message="This URL is already queued or known.", target=target, recrawl=False,
            )
        target.status = CrawlTarget.STATUS_PENDING
        target.priority = max(target.priority, 1000)
        target.attempts = 0
        target.last_status_code = None
        target.next_attempt_at = None
        target.save(update_fields=["status", "priority", "attempts", "last_status_code", "next_attempt_at"])
    else:
        target = CrawlTarget.objects.create(
            url=canonical,
            kind=_TYPE_TO_KIND[declared_type],
            source=source,
            status=CrawlTarget.STATUS_PENDING,
            priority=1000,
        )
    submission = UrlSubmission.objects.create(
        submitted_by=actor, declared_type=declared_type, url=url,
        canonical_url=canonical, status=UrlSubmission.STATUS_QUEUED,
        target=target, recrawl=recrawl,
    )
    CrawlTarget.objects.filter(pk=target.pk).update(manual_submission_id=submission.pk)
    audit("crawler.url_submitted", actor=actor, target=submission,
          metadata={"type": declared_type, "target_id": target.pk, "recrawl": recrawl})
    return submission


def submit_bulk(*, actor, content, declared_type="", recrawl=False):
    results = []
    first_data_row = True
    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if first_data_row and line.casefold().replace(" ", "") in {"type,url", "url,type"}:
            first_data_row = False
            continue
        first_data_row = False
        if "," in line:
            row = next(csv.reader([line]))
            if len(row) < 2:
                results.append({"line": line_number, "submission": None, "error": "Expected type,url."})
                continue
            first, second = [part.strip() for part in row[:2]]
            if first.casefold() in {value for value, _ in UrlSubmission.TYPE_CHOICES}:
                line_type, url = first, second
            elif second.casefold() in {value for value, _ in UrlSubmission.TYPE_CHOICES}:
                line_type, url = second, first
            else:
                line_type, url = first, second
        elif "\t" in line:
            line_type, url = [part.strip() for part in line.split("\t", 1)]
        else:
            line_type, url = declared_type, line
        if not line_type:
            results.append({"line": line_number, "submission": None,
                            "error": "Each bulk line must include a type or use the selected default type."})
            continue
        try:
            submission = submit_url(actor=actor, declared_type=line_type, url=url, recrawl=recrawl)
        except ValidationError as exc:
            submission = None
            message = "; ".join(exc.messages)
        else:
            message = submission.error_message
        results.append({"line": line_number, "submission": submission, "error": message})
    return results


@transaction.atomic
def act_on_target(*, target, action, actor):
    if action == "retry":
        target.status = CrawlTarget.STATUS_PENDING
        target.attempts = 0
        target.next_attempt_at = None
    elif action == "cancel":
        target.status = CrawlTarget.STATUS_BLOCKED
    elif action == "bump":
        target.priority += 100
    else:
        raise ValidationError("Choose Retry, Cancel, or Bump priority.")
    target.save(update_fields=["status", "attempts", "next_attempt_at", "priority"])
    audit(f"crawler.queue_{action}", actor=actor, target=target,
          metadata={"status": target.status, "priority": target.priority})
    return target
