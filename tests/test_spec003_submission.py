import pytest
from django.contrib.auth.models import User

from lumacrawl.models import CrawlTarget, UrlSubmission
from lumacrawl.submission import act_on_target, submit_bulk, submit_url


@pytest.mark.django_db
def test_submitted_event_is_canonical_manual_and_top_priority():
    user = User.objects.create_user(username="submitter")
    submission = submit_url(actor=user, declared_type=UrlSubmission.TYPE_EVENT,
                            url="https://www.luma.com/an-event/?utm_source=test")
    assert submission.status == UrlSubmission.STATUS_QUEUED
    assert submission.target.kind == CrawlTarget.KIND_EVENT
    assert submission.target.source == CrawlTarget.SOURCE_MANUAL
    assert submission.target.priority == 1000
    assert submission.canonical_url == "https://luma.com/an-event"


@pytest.mark.django_db
@pytest.mark.parametrize(("declared_type", "url", "target_kind"), [
    (UrlSubmission.TYPE_EVENT, "https://luma.com/event-slug", CrawlTarget.KIND_EVENT),
    (UrlSubmission.TYPE_CALENDAR, "https://luma.com/calendar/slug", CrawlTarget.KIND_HOST_CALENDAR),
    (UrlSubmission.TYPE_USER_PROFILE, "https://luma.com/user/alice", CrawlTarget.KIND_HOST_PROFILE),
    (UrlSubmission.TYPE_CITY, "https://luma.com/city/delhi", CrawlTarget.KIND_CITY),
    (UrlSubmission.TYPE_CATEGORY, "https://luma.com/discover/city/technology", CrawlTarget.KIND_CATEGORY),
])
def test_each_declared_type_creates_the_matching_frontier_kind(declared_type, url, target_kind):
    user = User.objects.create_user(username=f"submit-{declared_type}")
    result = submit_url(actor=user, declared_type=declared_type, url=url)
    assert result.status == UrlSubmission.STATUS_QUEUED
    assert result.target.kind == target_kind


@pytest.mark.django_db
def test_mismatch_records_type_mismatch_without_frontier_write():
    user = User.objects.create_user(username="mismatch-no-write")
    result = submit_url(actor=user, declared_type=UrlSubmission.TYPE_EVENT,
                        url="https://luma.com/user/alice")
    assert result.status == UrlSubmission.STATUS_TYPE_MISMATCH
    assert result.target is None
    assert not CrawlTarget.objects.exists()


@pytest.mark.django_db
def test_mismatched_user_route_does_not_create_target():
    user = User.objects.create_user(username="mismatch")
    submission = submit_url(actor=user, declared_type=UrlSubmission.TYPE_EVENT,
                            url="https://luma.com/user/alice")
    assert submission.status == UrlSubmission.STATUS_TYPE_MISMATCH
    assert not CrawlTarget.objects.exists()


@pytest.mark.django_db
def test_duplicate_requires_explicit_recrawl_and_recrawl_resets_frontier():
    user = User.objects.create_user(username="duplicate")
    first = submit_url(actor=user, declared_type=UrlSubmission.TYPE_EVENT, url="luma.com/event-one")
    duplicate = submit_url(actor=user, declared_type=UrlSubmission.TYPE_EVENT, url="event-one")
    assert duplicate.status == UrlSubmission.STATUS_DUPLICATE
    first.target.status = CrawlTarget.STATUS_DONE
    first.target.attempts = 3
    first.target.priority = 3
    first.target.save()
    recrawl = submit_url(actor=user, declared_type=UrlSubmission.TYPE_EVENT,
                         url="event-one", recrawl=True)
    first.target.refresh_from_db()
    assert recrawl.status == UrlSubmission.STATUS_QUEUED
    assert first.target.status == CrawlTarget.STATUS_PENDING
    assert first.target.attempts == 0
    assert first.target.priority == 1000


@pytest.mark.django_db
def test_bulk_reports_bad_line_and_keeps_valid_lines():
    user = User.objects.create_user(username="bulk")
    results = submit_bulk(actor=user, declared_type=UrlSubmission.TYPE_EVENT,
                          content="valid-event\nhttps://luma.com/user/alice")
    assert len(results) == 2
    assert results[0]["submission"].status == UrlSubmission.STATUS_QUEUED
    assert results[1]["submission"].status == UrlSubmission.STATUS_TYPE_MISMATCH


@pytest.mark.django_db
def test_queue_actions_update_state_and_audit():
    user = User.objects.create_user(username="queue-operator")
    target = CrawlTarget.objects.create(url="https://luma.com/q", kind=CrawlTarget.KIND_EVENT)
    act_on_target(target=target, action="bump", actor=user)
    target.refresh_from_db()
    assert target.priority == 100
    act_on_target(target=target, action="cancel", actor=user)
    target.refresh_from_db()
    assert target.status == CrawlTarget.STATUS_BLOCKED
