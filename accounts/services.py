"""Security-sensitive account operations kept out of view code."""

import hashlib
import secrets
from datetime import timedelta

import pyotp
from pyotp.exceptions import OTPVerificationError
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.contrib.sessions.models import Session
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import AuditLog, Invitation, PageMembership, RecoveryCode, SecurityProfile
from accounts.permissions import can

TOKEN_LIFETIME = timedelta(days=7)


def _contains_sensitive_key(value):
    forbidden = ("password", "token", "secret", "otp", "recovery", "session")
    if isinstance(value, dict):
        return any(
            any(term in str(key).lower() for term in forbidden) or _contains_sensitive_key(item)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_sensitive_key(item) for item in value)
    return False


def audit(action, *, actor=None, target=None, page=None, metadata=None, ip_address=None):
    safe_metadata = metadata or {}
    if _contains_sensitive_key(safe_metadata):
        raise ValueError("Sensitive values cannot be written to audit metadata.")
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target._meta.label if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        page=page,
        metadata=safe_metadata,
        ip_address=ip_address,
    )


def invalidate_user_sessions(user, *, keep_session_key=None):
    for session in Session.objects.all():
        if session.session_key != keep_session_key and session.get_decoded().get("_auth_user_id") == str(user.pk):
            session.delete()


def _fernet():
    key = getattr(settings, "ACCOUNT_FERNET_KEY", "")
    if not key:
        raise ImproperlyConfigured("ACCOUNT_FERNET_KEY must be configured to enable 2FA.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise ImproperlyConfigured("ACCOUNT_FERNET_KEY must be a valid Fernet key.") from exc


@transaction.atomic
def create_invitation(*, email, invited_by, global_role="", page=None, page_role=""):
    email = email.strip().lower()
    is_admin = invited_by.groups.filter(name="Admin").exists()
    if not can(invited_by, "manage_users", page=page):
        raise PermissionDenied("You cannot invite users for this page.")
    if not is_admin and (page is None or global_role):
        raise PermissionDenied("Page Managers can invite only to their own pages.")
    if User.objects.filter(email__iexact=email).exists():
        raise ValidationError("An account already uses that email address.")
    if global_role not in ("", "Admin", "Scraper Operator"):
        raise ValidationError("Choose a supported global role.")
    if page_role and page_role not in dict(PageMembership.ROLE_CHOICES):
        raise ValidationError("Choose a supported page role.")
    if bool(page) != bool(page_role):
        raise ValidationError("A page and page role must be selected together.")
    token = secrets.token_urlsafe(32)
    invitation = Invitation.objects.create(
        email=email,
        global_role=global_role,
        page=page,
        page_role=page_role,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        invited_by=invited_by,
        expires_at=timezone.now() + TOKEN_LIFETIME,
    )
    link = f"{settings.ACCOUNT_INVITATION_BASE_URL.rstrip('/')}/accounts/invite/#{token}"
    send_mail(
        subject="Your Luma platform invitation",
        message=f"Accept your invitation within 7 days: {link}",
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[email],
        fail_silently=False,
    )
    audit("invitation.created", actor=invited_by, target=invitation, page=page, metadata={"email": email})
    return invitation, token, link


@transaction.atomic
def accept_invitation(token, *, username, password):
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    try:
        invitation = Invitation.objects.select_for_update().get(token_hash=digest)
    except Invitation.DoesNotExist as exc:
        raise ValidationError("This invitation is invalid or has expired.") from exc
    if User.objects.filter(email__iexact=invitation.email).exists():
        raise ValidationError("This invitation is invalid or has expired.")
    now = timezone.now()
    claimed = Invitation.objects.filter(
        pk=invitation.pk,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=now,
    ).update(accepted_at=now)
    if claimed != 1:
        raise ValidationError("This invitation is invalid or has expired.")
    user = User.objects.create_user(username=username, email=invitation.email, password=password)
    if invitation.global_role:
        user.groups.add(Group.objects.get_or_create(name=invitation.global_role)[0])
    if invitation.page and invitation.page_role:
        PageMembership.objects.create(user=user, page=invitation.page, role=invitation.page_role)
    SecurityProfile.objects.get_or_create(user=user)
    audit("invitation.accepted", actor=user, target=invitation, page=invitation.page)
    return user


@transaction.atomic
def revoke_invitation(invitation, *, actor):
    invitation = Invitation.objects.select_for_update().get(pk=invitation.pk)
    now = timezone.now()
    revoked = Invitation.objects.filter(
        pk=invitation.pk,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=now,
    ).update(revoked_at=now)
    if revoked != 1:
        raise ValidationError("Only a pending, unexpired invitation can be revoked.")
    invitation.refresh_from_db()
    audit("invitation.revoked", actor=actor, target=invitation, page=invitation.page)
    return invitation


def enroll_totp(user):
    profile, _ = SecurityProfile.objects.get_or_create(user=user)
    secret = pyotp.random_base32()
    profile.totp_secret_encrypted = _fernet().encrypt(secret.encode("ascii")).decode("ascii")
    profile.totp_confirmed = False
    profile.last_totp_timecode = None
    profile.save(update_fields=["totp_secret_encrypted", "totp_confirmed", "last_totp_timecode"])
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email or user.get_username(), issuer_name="Luma")
    return secret, uri


def _decrypted_totp_secret(profile):
    if not profile.totp_secret_encrypted:
        return ""
    return _fernet().decrypt(profile.totp_secret_encrypted.encode("ascii")).decode("ascii")


@transaction.atomic
def confirm_totp(user, code):
    profile = SecurityProfile.objects.select_for_update().get(user=user)
    secret = _decrypted_totp_secret(profile)
    if not secret:
        return False
    totp = pyotp.TOTP(secret)
    try:
        timecode = totp.verify_and_get_timecode(code, valid_window=1)
    except OTPVerificationError:
        return False
    if timecode is None:
        return False
    return SecurityProfile.objects.filter(pk=profile.pk).filter(
        Q(last_totp_timecode__isnull=True) | Q(last_totp_timecode__lt=timecode)
    ).update(last_totp_timecode=timecode, totp_confirmed=True, force_totp_setup=False) == 1


@transaction.atomic
def make_recovery_codes(user, count=10):
    profile, _ = SecurityProfile.objects.get_or_create(user=user)
    profile.recovery_codes.all().delete()
    raw_codes = [secrets.token_urlsafe(9).upper() for _ in range(count)]
    RecoveryCode.objects.bulk_create([
        RecoveryCode(profile=profile, code_hash=make_password(code)) for code in raw_codes
    ])
    return raw_codes


@transaction.atomic
def consume_recovery_code(user, code):
    profile = SecurityProfile.objects.select_for_update().get(user=user)
    for recovery in profile.recovery_codes.filter(used_at__isnull=True):
        if check_password(code, recovery.code_hash):
            return RecoveryCode.objects.filter(pk=recovery.pk, used_at__isnull=True).update(
                used_at=timezone.now()
            ) == 1
    return False


@transaction.atomic
def verify_totp(user, code):
    profile = SecurityProfile.objects.select_for_update().get(user=user)
    secret = _decrypted_totp_secret(profile)
    if not secret or not profile.totp_confirmed:
        return False
    try:
        timecode = pyotp.TOTP(secret).verify_and_get_timecode(code, valid_window=1)
    except OTPVerificationError:
        return False
    if timecode is None:
        return False
    return SecurityProfile.objects.filter(pk=profile.pk).filter(
        Q(last_totp_timecode__isnull=True) | Q(last_totp_timecode__lt=timecode)
    ).update(last_totp_timecode=timecode) == 1


@transaction.atomic
def record_failed_signin(user):
    if user is None:
        return
    profile, _ = SecurityProfile.objects.select_for_update().get_or_create(user=user)
    now = timezone.now()
    if profile.locked_until and profile.locked_until > now:
        return
    profile.failed_signins += 1
    if profile.failed_signins >= 5:
        profile.failed_signins = 0
        profile.locked_until = now + timedelta(minutes=15)
    profile.save(update_fields=["failed_signins", "locked_until"])
