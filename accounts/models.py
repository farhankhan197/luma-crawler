from django.conf import settings
from django.db import models
from django.utils import timezone


class ImmutableSlugQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if "slug" in kwargs:
            raise ValueError("An InstagramPage slug cannot be changed after creation.")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if "slug" in fields:
            raise ValueError("An InstagramPage slug cannot be changed after creation.")
        return super().bulk_update(objs, fields, batch_size=batch_size)


class InstagramPage(models.Model):
    objects = ImmutableSlugQuerySet.as_manager()
    STATUS_PRACTICE = "practice"
    STATUS_LIVE = "live"
    STATUS_PAUSED = "paused"
    STATUS_CHOICES = [
        (STATUS_PRACTICE, "Practice"),
        (STATUS_LIVE, "Live"),
        (STATUS_PAUSED, "Paused"),
    ]

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=100, unique=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PRACTICE)
    username = models.CharField(max_length=255, blank=True)
    ig_user_id = models.CharField(max_length=100, blank=True)
    account_type = models.CharField(max_length=40, blank=True)

    # Routing settings used by Spec 005; Spec 006 extends the rest.
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    language = models.CharField(max_length=16, default="en")
    lead_min_days = models.PositiveIntegerField(default=1)
    lead_max_days = models.PositiveIntegerField(default=45)
    windows = models.JSONField(default=dict, blank=True)
    geography = models.JSONField(
        default=list, blank=True,
        help_text="Country codes a page accepts, e.g. [\"IN\"]. Empty means no geography limit.",
    )

    # Scheduling and approval settings added by Spec 006.
    daily_cap = models.PositiveIntegerField(default=2)
    min_gap_minutes = models.PositiveIntegerField(default=180)
    require_two_approvals = models.BooleanField(default=False)
    require_different_editor = models.BooleanField(default=False)
    manual_publish = models.BooleanField(default=False)
    tagging_enabled = models.BooleanField(default=False)
    bio_page_enabled = models.BooleanField(default=False)
    encrypted_token = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.filter(pk=self.pk).values("slug", "status").first()
            if original is not None and original["slug"] != self.slug:
                raise ValueError("An InstagramPage slug cannot be changed after creation.")
            if (
                self.status == self.STATUS_LIVE
                and original is not None
                and original["status"] != self.STATUS_LIVE
                and not getattr(settings, "ALLOW_LIVE_MODE", False)
            ):
                raise ValueError("Live mode is disabled until ALLOW_LIVE_MODE is enabled.")
        elif self.status == self.STATUS_LIVE and not getattr(settings, "ALLOW_LIVE_MODE", False):
            raise ValueError("Live mode is disabled until ALLOW_LIVE_MODE is enabled.")
        if self.require_two_approvals:
            approver_count = 0
            if self.pk:
                approver_count = PageMembership.objects.filter(
                    page=self,
                    role__in=[PageMembership.ROLE_APPROVER, PageMembership.ROLE_PAGE_MANAGER],
                    user__is_active=True,
                ).values("user").distinct().count()
            if approver_count < 2:
                raise ValueError("A page with fewer than two approvers cannot enable two-approval.")
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class PageMembership(models.Model):
    ROLE_PAGE_MANAGER = "Page Manager"
    ROLE_APPROVER = "Approver"
    ROLE_EDITOR = "Editor"
    ROLE_VIEWER = "Viewer"
    ROLE_CHOICES = [
        (ROLE_PAGE_MANAGER, "Page Manager"),
        (ROLE_APPROVER, "Approver"),
        (ROLE_EDITOR, "Editor"),
        (ROLE_VIEWER, "Viewer"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="page_memberships")
    page = models.ForeignKey(InstagramPage, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "page"], name="uniq_page_membership_user_page")]
        ordering = ["page__name", "user__username"]

    def __str__(self):
        return f"{self.user} — {self.role} — {self.page}"


class Invitation(models.Model):
    email = models.EmailField()
    global_role = models.CharField(max_length=32, blank=True)
    page = models.ForeignKey(InstagramPage, null=True, blank=True, on_delete=models.CASCADE)
    page_role = models.CharField(max_length=20, blank=True, choices=PageMembership.ROLE_CHOICES)
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="sent_invitations")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_usable(self):
        return self.accepted_at is None and self.revoked_at is None and self.expires_at > timezone.now()


class SecurityProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="security_profile")
    totp_secret_encrypted = models.TextField(blank=True)
    totp_confirmed = models.BooleanField(default=False)
    last_totp_timecode = models.BigIntegerField(null=True, blank=True)
    failed_signins = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    force_totp_setup = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class RecoveryCode(models.Model):
    profile = models.ForeignKey(SecurityProfile, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=128)
    used_at = models.DateTimeField(null=True, blank=True)


class ImmutableAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("Audit log entries are append-only.")

    def delete(self):
        raise ValueError("Audit log entries are append-only.")


class AuditLog(models.Model):
    objects = ImmutableAuditQuerySet.as_manager()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    action = models.CharField(max_length=80)
    target_type = models.CharField(max_length=100, blank=True)
    target_id = models.CharField(max_length=100, blank=True)
    page = models.ForeignKey(InstagramPage, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("Audit log entries are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit log entries are append-only.")

    def __str__(self):
        return f"{self.created_at} {self.action}"
