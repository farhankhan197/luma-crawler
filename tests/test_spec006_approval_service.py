"""Unit and flow tests for Spec 006 Approval Service."""

import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied

from accounts.models import AuditLog, InstagramPage, PageMembership
from accounts.permissions import ROLE_ADMIN
from lumacrawl.approval_service import (
    add_comment,
    approve,
    edit_post,
    reject,
    reopen,
    submit_for_review,
)
from lumacrawl.models import Notification, Post, PostApproval


@pytest.mark.django_db
class TestApprovalService:
    @pytest.fixture(autouse=True)
    def setup_fixtures(self):
        self.page = InstagramPage.objects.create(name="Approval Test Page", slug="approval-test-page")
        
        # Users
        self.admin = User.objects.create_user(username="admin_user")
        admin_group, _ = Group.objects.get_or_create(name=ROLE_ADMIN)
        self.admin.groups.add(admin_group)

        self.editor = User.objects.create_user(username="editor_user")
        PageMembership.objects.create(page=self.page, user=self.editor, role=PageMembership.ROLE_EDITOR)

        self.approver1 = User.objects.create_user(username="approver_1")
        PageMembership.objects.create(page=self.page, user=self.approver1, role=PageMembership.ROLE_APPROVER)

        self.approver2 = User.objects.create_user(username="approver_2")
        PageMembership.objects.create(page=self.page, user=self.approver2, role=PageMembership.ROLE_APPROVER)

        self.outsider = User.objects.create_user(username="outsider_user")

        self.post = Post.objects.create(
            page=self.page,
            state=Post.STATE_DRAFT,
            caption="Initial Caption",
            alt_text="Alt text",
            image_url="https://example.com/img.jpg",
        )

    def test_submit_for_review_permissions_and_state(self):
        """Editor can submit draft, outsider cannot."""
        with pytest.raises(PermissionDenied):
            submit_for_review(self.post, actor=self.outsider)

        res = submit_for_review(self.post, actor=self.editor)
        assert res.state == Post.STATE_IN_REVIEW
        assert AuditLog.objects.filter(target_id=str(self.post.pk), action="post.submitted").exists()

    def test_single_approval_workflow(self):
        """When require_two_approvals is False, 1 approval is sufficient."""
        submit_for_review(self.post, actor=self.editor)
        
        # Outsider cannot approve
        with pytest.raises(PermissionDenied):
            approve(self.post, actor=self.outsider)

        # Editor cannot approve (editor does not have approve_posts permission)
        with pytest.raises(PermissionDenied):
            approve(self.post, actor=self.editor)

        # Approver 1 approves
        res = approve(self.post, actor=self.approver1)
        assert res.state == Post.STATE_APPROVED
        assert res.approved_by == self.approver1
        assert res.approved_at is not None
        assert PostApproval.objects.filter(post=self.post, approver=self.approver1).exists()
        assert AuditLog.objects.filter(target_id=str(self.post.pk), action="post.approved").exists()

    def test_two_approvals_workflow(self):
        """When require_two_approvals is True, 2 distinct approvers required."""
        self.page.require_two_approvals = True
        self.page.save()

        submit_for_review(self.post, actor=self.editor)

        # First approval
        res1 = approve(self.post, actor=self.approver1)
        assert res1.state == Post.STATE_IN_REVIEW
        assert self.post.approvals.count() == 1

        # Same approver cannot vote twice
        with pytest.raises(ValueError, match="already approved"):
            approve(self.post, actor=self.approver1)

        # Second approval from distinct approver
        res2 = approve(self.post, actor=self.approver2)
        assert res2.state == Post.STATE_APPROVED
        assert self.post.approvals.count() == 2
        assert res2.approved_by == self.approver2

    def test_two_approvals_with_insufficient_page_approvers(self):
        """If page approver count drops below 2, approval is held and notice sent."""
        self.page.require_two_approvals = True
        self.page.save()

        # Deactivate approver2
        self.approver2.is_active = False
        self.approver2.save()

        submit_for_review(self.post, actor=self.editor)

        res = approve(self.post, actor=self.approver1)
        # Should stay in_review
        assert res.state == Post.STATE_IN_REVIEW
        # Notice sent
        assert Notification.objects.filter(recipient=self.approver1, kind=Notification.KIND_APPROVER_DROP).exists()

    def test_different_editor_rule(self):
        """When require_different_editor is True, editor cannot approve their own post."""
        self.page.require_different_editor = True
        self.page.save()

        # Give approver1 also editor capability
        PageMembership.objects.filter(page=self.page, user=self.approver1).update(role=PageMembership.ROLE_PAGE_MANAGER)

        # approver1 edits the post
        edit_post(self.post, actor=self.approver1, caption="Updated caption by approver1")
        submit_for_review(self.post, actor=self.approver1)

        # approver1 attempts to approve own edit -> rejected
        with pytest.raises(PermissionDenied, match="Different-editor rule"):
            approve(self.post, actor=self.approver1)

        # approver2 can approve
        res = approve(self.post, actor=self.approver2)
        assert res.state == Post.STATE_APPROVED

    def test_different_editor_fails_closed_without_audit_history(self):
        """When require_different_editor is True and no edit audit exists, approval fails closed."""
        self.page.require_different_editor = True
        self.page.save()

        # Create a post directly in in_review state with no audit trail (like a legacy import)
        legacy_post = Post.objects.create(
            page=self.page,
            state=Post.STATE_IN_REVIEW,
            caption="Legacy post without edit log",
        )

        with pytest.raises(PermissionDenied, match="cannot verify editor history"):
            approve(legacy_post, actor=self.approver1)

    def test_rejection_reasons_and_never_deletes(self):
        """Reject sets rejected state and reason, audits post.rejected, and never deletes post."""
        submit_for_review(self.post, actor=self.editor)

        # Invalid reason code
        with pytest.raises(ValueError, match="Invalid rejection reason code"):
            reject(self.post, actor=self.approver1, reason_code="not_real")

        # 'other' without free text raises ValueError
        with pytest.raises(ValueError, match="Free text explanation is required"):
            reject(self.post, actor=self.approver1, reason_code="other", reason_text="")

        # Valid rejection with standard reason
        post_id = self.post.pk
        res = reject(self.post, actor=self.approver1, reason_code="low_quality", reason_text="Image is blurry")
        assert res.state == Post.STATE_REJECTED
        assert res.reject_reason == "Low quality: Image is blurry"
        assert Post.objects.filter(pk=post_id).exists()  # Never deleted
        
        audit_entry = AuditLog.objects.filter(target_id=str(post_id), action="post.rejected").first()
        assert audit_entry is not None
        assert audit_entry.metadata["reason_code"] == "low_quality"

    def test_reopen_resets_approvals_to_draft(self):
        """Reopening moves post to draft and clears previous approvals."""
        submit_for_review(self.post, actor=self.editor)
        reject(self.post, actor=self.approver1, reason_code="wrong_category")
        assert self.post.state == Post.STATE_REJECTED

        # Editor reopens
        reopened = reopen(self.post, actor=self.editor)
        assert reopened.state == Post.STATE_DRAFT
        assert reopened.reject_reason == ""
        assert reopened.approvals.count() == 0
        assert AuditLog.objects.filter(target_id=str(self.post.pk), action="post.reopened").exists()

    def test_edit_resets_approval(self):
        """Editing an approved post resets approvals and transitions back to in_review."""
        submit_for_review(self.post, actor=self.editor)
        approve(self.post, actor=self.approver1)
        assert self.post.state == Post.STATE_APPROVED
        assert self.post.approvals.count() == 1

        # Editor edits caption
        edited = edit_post(self.post, actor=self.editor, caption="Brand new caption")
        assert edited.state == Post.STATE_IN_REVIEW
        assert edited.approvals.count() == 0
        assert edited.approved_by is None
        assert edited.approved_at is None
        assert edited.caption == "Brand new caption"

    def test_comments(self):
        """Reviewers and editors can leave comments on a post."""
        comment = add_comment(self.post, author=self.approver1, body="Please adjust the crop.")
        assert comment.post == self.post
        assert comment.author == self.approver1
        assert comment.body == "Please adjust the crop."
        assert self.post.comments.count() == 1
        assert AuditLog.objects.filter(target_id=str(self.post.pk), action="post.commented").exists()

        with pytest.raises(ValueError, match="cannot be blank"):
            add_comment(self.post, author=self.approver1, body="   ")

        with pytest.raises(PermissionDenied):
            add_comment(self.post, author=self.outsider, body="Spam comment")
