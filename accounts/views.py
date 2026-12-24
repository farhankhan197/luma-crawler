import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import Group, User
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.forms import (
    InvitationAcceptanceForm,
    InviteForm,
    PasswordChangeForm,
    RoleAssignmentForm,
    SignInForm,
    TotpCodeForm,
)
from accounts.models import AuditLog, InstagramPage, Invitation, PageMembership, SecurityProfile
from accounts.permissions import can
from accounts.services import (
    accept_invitation,
    audit,
    confirm_totp,
    consume_recovery_code,
    create_invitation,
    enroll_totp,
    invalidate_user_sessions,
    make_recovery_codes,
    record_failed_signin,
    revoke_invitation,
    verify_totp,
)
from accounts_access import protected_view, public_view


def _required_2fa(user):
    if getattr(settings, "DISABLE_2FA", False):
        return False
    return user.groups.filter(name="Admin").exists() or user.page_memberships.filter(role="Page Manager").exists()


def _complete_login(request, user):
    login(request, user)
    SecurityProfile.objects.get_or_create(user=user)
    if _required_2fa(user):
        profile = user.security_profile
        if not profile.totp_confirmed:
            profile.force_totp_setup = True
            profile.save(update_fields=["force_totp_setup"])
            return redirect("accounts:totp_setup")
    return redirect("accounts:home")


@public_view
@require_http_methods(["GET", "POST"])
def sign_in(request):
    form = SignInForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"]
        user = User.objects.filter(username__iexact=username).first()
        profile = SecurityProfile.objects.get_or_create(user=user)[0] if user else None
        now = timezone.now()
        if profile and profile.locked_until and profile.locked_until > now:
            audit("signin.failed", actor=user, metadata={"username": username, "locked": True})
            form.add_error(None, "Sign-in is temporarily locked. Try again later.")
        else:
            authenticated = authenticate(request, username=username, password=form.cleaned_data["password"])
            if authenticated is None:
                if profile:
                    record_failed_signin(user)
                form.add_error(None, "Username or password is incorrect.")
            else:
                if not getattr(settings, "DISABLE_2FA", False) and profile and profile.totp_confirmed:
                    request.session["pending_2fa_user_id"] = authenticated.pk
                    return redirect("accounts:totp_challenge")
                if profile:
                    profile.failed_signins = 0
                    profile.locked_until = None
                    profile.save(update_fields=["failed_signins", "locked_until"])
                return _complete_login(request, authenticated)
    return render(request, "accounts/sign_in.html", {"form": form})


@public_view
@require_http_methods(["GET", "POST"])
def totp_challenge(request):
    user_id = request.session.get("pending_2fa_user_id")
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if not user:
        request.session.pop("pending_2fa_user_id", None)
        return redirect("accounts:login")
    form = TotpCodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        code = form.cleaned_data["code"].strip()
        profile = SecurityProfile.objects.get(user=user)
        if profile.locked_until and profile.locked_until > timezone.now():
            audit("signin.failed_2fa", actor=user, metadata={"locked": True})
            form.add_error(None, "Sign-in is temporarily locked. Try again later.")
            return render(request, "accounts/totp_challenge.html", {"form": form})
        success = verify_totp(user, code) or consume_recovery_code(user, code)
        if success:
            profile.failed_signins = 0
            profile.locked_until = None
            profile.save(update_fields=["failed_signins", "locked_until"])
            request.session.pop("pending_2fa_user_id", None)
            return _complete_login(request, user)
        audit("signin.failed_2fa", actor=user)
        record_failed_signin(user)
        form.add_error(None, "The authentication code is invalid or has already been used.")
    return render(request, "accounts/totp_challenge.html", {"form": form})


@public_view
@require_http_methods(["GET", "POST"])
def accept_invite(request):
    form = InvitationAcceptanceForm(request.POST or None)
    token = form.data.get("token", "") if request.method == "POST" else ""
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest() if token else ""
    invitation = Invitation.objects.filter(token_hash=digest).first() if digest else None
    if request.method == "POST" and (not invitation or not invitation.is_usable):
        return render(request, "accounts/invite_invalid.html", status=400)
    if request.method == "GET":
        return render(request, "accounts/accept_invite.html", {"form": form, "email": ""})
    if request.method == "POST" and form.is_valid():
        try:
            user = accept_invitation(token, username=form.cleaned_data["username"], password=form.cleaned_data["password1"])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return _complete_login(request, user)
    return render(request, "accounts/accept_invite.html", {"form": form, "email": invitation.email})


@protected_view
def home(request):
    from lumacrawl.models import CrawlControl, CrawlRun

    can_run = can(request.user, "run_scraper")
    return render(request, "accounts/home.html", {
        "active_run": CrawlRun.objects.filter(active_slot=1).first() if can_run else None,
        "crawl_control": CrawlControl.objects.filter(pk=1).first() if can_run else None,
    })


@protected_view
@require_POST
def sign_out(request):
    logout(request)
    return redirect("accounts:login")


@protected_view
@require_http_methods(["GET", "POST"])
def totp_setup(request):
    profile, _ = SecurityProfile.objects.get_or_create(user=request.user)
    if profile.totp_confirmed:
        return render(request, "accounts/totp_setup.html", {"enabled": True})
    secret = ""
    uri = ""
    if not profile.totp_secret_encrypted:
        secret, uri = enroll_totp(request.user)
        profile.refresh_from_db()
    else:
        from accounts.services import _decrypted_totp_secret

        import pyotp

        secret = _decrypted_totp_secret(profile)
        uri = pyotp.TOTP(secret).provisioning_uri(
            name=request.user.email or request.user.get_username(), issuer_name="Luma"
        )
    form = TotpCodeForm(request.POST or None)
    codes = None
    if request.method == "POST" and form.is_valid():
        if confirm_totp(request.user, form.cleaned_data["code"].strip()):
            codes = make_recovery_codes(request.user)
            audit("2fa.enabled", actor=request.user)
            messages.success(request, "Two-factor authentication is enabled. Save your recovery codes now.")
        else:
            form.add_error(None, "That code is not valid yet. Try the current code from your authenticator.")
    return render(request, "accounts/totp_setup.html", {"form": form, "secret": secret, "uri": uri, "recovery_codes": codes})


@protected_view
@require_http_methods(["GET", "POST"])
def users(request):
    if not request.user.groups.filter(name="Admin").exists():
        raise PermissionDenied
    form = InviteForm(request.POST or None)
    all_users = User.objects.filter(is_superuser=False).order_by("username")
    all_pages = InstagramPage.objects.order_by("name")
    role_form = RoleAssignmentForm(request.POST or None, prefix="roles", users=all_users, pages=all_pages)
    invitation_link = None
    if request.method == "POST" and request.POST.get("form_kind") == "roles" and role_form.is_valid():
        target = get_object_or_404(User, pk=role_form.cleaned_data["user_id"])
        old_groups = list(target.groups.filter(name__in=["Admin", "Scraper Operator"]).values_list("name", flat=True))
        target.groups.remove(*target.groups.filter(name__in=["Admin", "Scraper Operator"]))
        if role_form.cleaned_data["global_role"]:
            target.groups.add(Group.objects.get_or_create(name=role_form.cleaned_data["global_role"])[0])
        if old_groups != ([role_form.cleaned_data["global_role"]] if role_form.cleaned_data["global_role"] else []):
            audit("role.global_changed", actor=request.user, target=target, metadata={
                "old_roles": old_groups,
                "new_role": role_form.cleaned_data["global_role"],
            })
        page_id = role_form.cleaned_data["page_id"]
        if page_id:
            page = get_object_or_404(InstagramPage, pk=page_id)
            membership = target.page_memberships.filter(page=page).first()
            old_role = membership.role if membership else ""
            new_role = role_form.cleaned_data["page_role"]
            if new_role:
                PageMembership.objects.update_or_create(user=target, page=page, defaults={"role": new_role})
            elif membership:
                membership.delete()
            if old_role != new_role:
                audit("role.page_changed", actor=request.user, target=target, page=page, metadata={
                    "old_role": old_role,
                    "new_role": new_role,
                })
        messages.success(request, "Roles updated.")
        return redirect("accounts:users")
    if request.method == "POST" and request.POST.get("form_kind") != "roles" and form.is_valid():
        page = None
        if form.cleaned_data["page_id"]:
            page = get_object_or_404(InstagramPage, pk=form.cleaned_data["page_id"])
        try:
            _, _, invitation_link = create_invitation(
                email=form.cleaned_data["email"],
                invited_by=request.user,
                global_role=form.cleaned_data["global_role"],
                page=page,
                page_role=form.cleaned_data["page_role"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Invitation created. Copy the link below; it is shown only once.")
    invites = Invitation.objects.filter(accepted_at__isnull=True, revoked_at__isnull=True).order_by("-created_at")
    return render(request, "accounts/users.html", {
        "form": form,
        "role_form": role_form,
        "users": all_users.prefetch_related("groups", "page_memberships"),
        "invitations": invites,
        "invitation_link": invitation_link,
        "pages": all_pages,
    })


@protected_view
def audit_log(request):
    if not can(request.user, "view_audit_log"):
        raise PermissionDenied
    queryset = AuditLog.objects.select_related("actor", "page")
    is_admin = request.user.groups.filter(name="Admin").exists()
    if is_admin:
        pages = InstagramPage.objects.order_by("name")
    else:
        pages = InstagramPage.objects.filter(
            memberships__user=request.user, memberships__role="Page Manager"
        ).order_by("name").distinct()
        queryset = queryset.filter(page__in=pages)
    page_id = request.GET.get("page", "")
    if page_id.isdigit() and pages.filter(pk=int(page_id)).exists():
        queryset = queryset.filter(page_id=int(page_id))
    action = request.GET.get("action", "")[:80]
    if action:
        queryset = queryset.filter(action=action)
    actions = AuditLog.objects.filter(page__in=pages).values_list("action", flat=True).distinct().order_by("action")
    return render(request, "accounts/audit_log.html", {
        "entries": queryset[:200],
        "pages": pages,
        "actions": actions,
        "audit_selected_page": page_id,
        "selected_action": action,
    })


@protected_view
@require_http_methods(["GET", "POST"])
def my_account(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        request.user.set_password(form.cleaned_data["new_password1"])
        request.user.save(update_fields=["password"])
        invalidate_user_sessions(request.user, keep_session_key=request.session.session_key)
        update_session_auth_hash(request, request.user)
        audit("account.password_changed", actor=request.user)
        messages.success(request, "Password changed.")
        return redirect("accounts:my_account")
    sessions = []
    for session in Session.objects.all():
        data = session.get_decoded()
        if data.get("_auth_user_id") == str(request.user.pk):
            sessions.append({"key": session.session_key, "expire_date": session.expire_date, "current": session.session_key == request.session.session_key})
    return render(request, "accounts/my_account.html", {"form": form, "sessions": sessions, "two_factor": getattr(request.user, "security_profile", None)})


@protected_view
@require_POST
def deactivate_user(request, user_id):
    if not request.user.groups.filter(name="Admin").exists():
        raise PermissionDenied
    target = get_object_or_404(User, pk=user_id, is_superuser=False)
    target.is_active = False
    target.save(update_fields=["is_active"])
    invalidate_user_sessions(target)
    audit("user.deactivated", actor=request.user, target=target)
    return redirect("accounts:users")


@protected_view
@require_POST
def reset_user_2fa(request, user_id):
    if not request.user.groups.filter(name="Admin").exists():
        raise PermissionDenied
    target = get_object_or_404(User, pk=user_id, is_superuser=False)
    profile, _ = SecurityProfile.objects.get_or_create(user=target)
    profile.totp_secret_encrypted = ""
    profile.totp_confirmed = False
    profile.last_totp_timecode = None
    profile.force_totp_setup = True
    profile.save(update_fields=["totp_secret_encrypted", "totp_confirmed", "last_totp_timecode", "force_totp_setup"])
    profile.recovery_codes.all().delete()
    invalidate_user_sessions(target)
    audit("2fa.reset", actor=request.user, target=target)
    return redirect("accounts:users")


@protected_view
@require_POST
def revoke_user_invitation(request, invitation_id):
    if not request.user.groups.filter(name="Admin").exists():
        raise PermissionDenied
    invitation = get_object_or_404(Invitation, pk=invitation_id)
    try:
        revoke_invitation(invitation, actor=request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    return redirect("accounts:users")
