import hashlib
from datetime import timedelta
from unittest.mock import patch

import pyotp
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.core.management import call_command
from django.utils import timezone

from accounts.models import AuditLog, Invitation, RecoveryCode, SecurityProfile
from accounts.services import create_invitation, confirm_totp, enroll_totp, consume_recovery_code, revoke_invitation


@override_settings(ACCOUNT_FERNET_KEY="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=")
class AccountServiceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin", password="safe-password")
        self.admin.groups.add(Group.objects.get_or_create(name="Admin")[0])

    @patch("accounts.services.send_mail")
    def test_invitation_persists_only_token_hash_and_expires_in_seven_days(self, send_mail):
        invitation, raw_token, _ = create_invitation(
            email="new@example.org", global_role="Scraper Operator", invited_by=self.admin,
        )
        invitation.refresh_from_db()
        assert invitation.token_hash == hashlib.sha256(raw_token.encode()).hexdigest()
        assert raw_token not in invitation.token_hash
        assert abs((invitation.expires_at - invitation.created_at - timedelta(days=7)).total_seconds()) < 1
        send_mail.assert_called_once()

    def test_totp_secret_is_encrypted_and_replay_is_rejected(self):
        secret, uri = enroll_totp(self.admin)
        profile = SecurityProfile.objects.get(user=self.admin)
        assert secret not in profile.totp_secret_encrypted
        assert "otpauth://totp/" in uri
        code = pyotp.TOTP(secret).now()
        assert confirm_totp(self.admin, code)
        assert not confirm_totp(self.admin, code)

    def test_raw_recovery_codes_are_not_persisted_in_session(self):
        secret, _ = enroll_totp(self.admin)
        self.client.force_login(self.admin)
        response = self.client.post("/accounts/2fa/setup/", {"code": pyotp.TOTP(secret).now()})
        raw_codes = response.context["recovery_codes"]
        assert raw_codes
        assert "new_recovery_codes" not in self.client.session
        for code in raw_codes:
            assert not SecurityProfile.objects.get(user=self.admin).recovery_codes.filter(code_hash=code).exists()

    def test_recovery_code_can_only_be_consumed_once(self):
        code = "ABC123-DEF456"
        profile, _ = SecurityProfile.objects.get_or_create(user=self.admin)
        from django.contrib.auth.hashers import make_password

        RecoveryCode.objects.create(profile=profile, code_hash=make_password(code))
        assert consume_recovery_code(self.admin, code)
        assert not consume_recovery_code(self.admin, code)

    def test_audit_log_rejects_update_and_delete(self):
        entry = AuditLog.objects.create(actor=self.admin, action="test")
        entry.action = "changed"
        with self.assertRaisesMessage(ValueError, "append-only"):
            entry.save()
        with self.assertRaisesMessage(ValueError, "append-only"):
            entry.delete()
        with self.assertRaisesMessage(ValueError, "append-only"):
            AuditLog.objects.filter(pk=entry.pk).update(action="changed")
        with self.assertRaisesMessage(ValueError, "append-only"):
            AuditLog.objects.filter(pk=entry.pk).delete()
        with self.assertRaisesMessage(ValueError, "Sensitive values"):
            from accounts.services import audit

            audit("unsafe", metadata={"nested": [{"recovery_code": "do-not-store"}]})


class AccountFlowTests(TestCase):
    @patch("accounts.management.commands.create_admin.getpass", side_effect=["A-long-safe-password-2026!", "A-long-safe-password-2026!"])
    def test_create_admin_creates_platform_admin_not_django_superuser_and_requires_2fa(self, _getpass):
        call_command("create_admin", "first-admin", email="first@example.org")
        user = User.objects.get(username="first-admin")
        assert user.groups.filter(name="Admin").exists()
        assert not user.is_superuser
        assert user.security_profile.force_totp_setup

    def test_reset_2fa_clears_devices_and_sessions(self):
        admin = User.objects.create_user(username="admin-reset", password="A-long-safe-password-2026!")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        profile = SecurityProfile.objects.create(user=admin, totp_secret_encrypted="encrypted", totp_confirmed=True)
        call_command("reset_2fa", "admin-reset")
        profile.refresh_from_db()
        assert profile.force_totp_setup
        assert not profile.totp_confirmed
        assert profile.totp_secret_encrypted == ""
        assert AuditLog.objects.filter(action="2fa.reset", target_id=str(admin.pk)).exists()

    def test_invitation_is_single_use_and_creates_selected_role(self):
        admin = User.objects.create_user(username="inviter", password="safe-password")
        group, _ = Group.objects.get_or_create(name="Admin")
        admin.groups.add(group)
        from accounts.models import InstagramPage
        from accounts.services import create_invitation, accept_invitation

        page = InstagramPage.objects.create(name="Page", slug="page")
        with patch("accounts.services.send_mail"):
            invitation, token, _ = create_invitation(
                email="accepted@example.org", invited_by=admin, page=page, page_role="Editor"
            )
        new_user = accept_invitation(token, username="accepted", password="A-long-safe-password-2026!")
        assert new_user.page_memberships.get().role == "Editor"
        with self.assertRaises(ValidationError):
            accept_invitation(token, username="second", password="A-long-safe-password-2026!")
        invitation.refresh_from_db()
        assert invitation.accepted_at is not None

    def test_expired_invitation_is_rejected(self):
        from accounts.services import create_invitation, accept_invitation

        admin = User.objects.create_user(username="inviter", password="safe-password")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        with patch("accounts.services.send_mail"):
            invitation, token, _ = create_invitation(email="expired@example.org", invited_by=admin)
        Invitation.objects.filter(pk=invitation.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        with self.assertRaises(ValidationError):
            accept_invitation(token, username="expired", password="A-long-safe-password-2026!")

    def test_revoked_invitation_cannot_be_accepted(self):
        from accounts.services import accept_invitation

        admin = User.objects.create_user(username="revoke-admin", password="safe-password")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        with patch("accounts.services.send_mail"):
            invitation, token, _ = create_invitation(email="revoked@example.org", invited_by=admin)
        revoke_invitation(invitation, actor=admin)
        with self.assertRaises(ValidationError):
            accept_invitation(token, username="revoked", password="A-long-safe-password-2026!")

    def test_page_manager_can_invite_only_to_owned_page(self):
        from django.core.exceptions import PermissionDenied
        from accounts.models import InstagramPage, PageMembership

        own_page = InstagramPage.objects.create(name="Own", slug="own")
        other_page = InstagramPage.objects.create(name="Other", slug="other")
        manager = User.objects.create_user(username="pm-inviter", password="safe-password")
        PageMembership.objects.create(user=manager, page=own_page, role="Page Manager")
        with patch("accounts.services.send_mail"):
            invitation, _, _ = create_invitation(
                email="member@example.org", invited_by=manager, page=own_page, page_role="Editor"
            )
        assert invitation.page == own_page
        with self.assertRaises(PermissionDenied):
            create_invitation(email="other@example.org", invited_by=manager, page=other_page, page_role="Viewer")

    def test_admin_login_enforces_first_2fa_enrollment_and_other_routes_protect_anonymous(self):
        admin = User.objects.create_user(username="admin", password="A-long-safe-password-2026!")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        response = self.client.post("/accounts/login/", {"username": "admin", "password": "A-long-safe-password-2026!"})
        assert response.status_code == 302
        assert response["Location"] == "/accounts/2fa/setup/"
        assert self.client.get("/")["Location"] == "/accounts/2fa/setup/"
        anonymous = self.client_class()
        assert anonymous.get("/admin/users/").status_code == 302

    def test_django_admin_is_superuser_only(self):
        from django.contrib import admin
        from django.contrib.auth.models import Group
        from accounts.models import PageMembership

        assert User not in admin.site._registry
        assert Group not in admin.site._registry
        assert PageMembership not in admin.site._registry
        assert AuditLog in admin.site._registry
        staff = User.objects.create_user(username="staff", password="safe-password", is_staff=True)
        self.client.force_login(staff)
        response = self.client.get("/django-admin/")
        assert response.status_code == 302
        assert "/django-admin/login/" in response["Location"]
        self.client.logout()
        root = User.objects.create_superuser(username="root", email="root@example.org", password="safe-password")
        self.client.force_login(root)
        assert self.client.get("/django-admin/").status_code == 200

    def test_admin_users_page_shows_copyable_invitation_link_and_assigns_roles(self):
        from accounts.models import InstagramPage, PageMembership

        admin = User.objects.create_user(username="admin-ui", password="A-long-safe-password-2026!")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        SecurityProfile.objects.create(user=admin, totp_confirmed=True)
        member = User.objects.create_user(username="member", password="A-long-safe-password-2026!")
        page = InstagramPage.objects.create(name="Test page", slug="test-page")
        self.client.force_login(admin)
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            response = self.client.post("/admin/users/", {
                "email": "invite@example.org",
                "global_role": "Scraper Operator",
                "page_id": "",
                "page_role": "",
            })
        assert response.status_code == 200
        link = response.context["invitation_link"]
        assert link.startswith("http://localhost:8000/accounts/invite/#")
        assert Invitation.objects.get(email="invite@example.org").token_hash

        response = self.client.post("/admin/users/", {
            "form_kind": "roles",
            "roles-user_id": str(member.pk),
            "roles-global_role": "",
            "roles-page_id": str(page.pk),
            "roles-page_role": "Editor",
        })
        assert response.status_code == 302
        assert PageMembership.objects.get(user=member, page=page).role == "Editor"
        assert AuditLog.objects.filter(action="role.page_changed", actor=admin, page=page).exists()

    def test_platform_admin_group_does_not_access_django_admin(self):
        admin = User.objects.create_user(username="platform-only", password="safe-password")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        SecurityProfile.objects.create(user=admin, totp_confirmed=True)
        self.client.force_login(admin)
        response = self.client.get("/django-admin/")
        assert response.status_code == 302
        assert "/django-admin/login/" in response["Location"]

    def test_page_manager_audit_is_limited_to_own_page(self):
        from accounts.models import InstagramPage, PageMembership

        page_a = InstagramPage.objects.create(name="A", slug="a")
        page_b = InstagramPage.objects.create(name="B", slug="b")
        manager = User.objects.create_user(username="manager", password="safe-password")
        PageMembership.objects.create(user=manager, page=page_a, role="Page Manager")
        SecurityProfile.objects.create(user=manager, totp_confirmed=True)
        AuditLog.objects.create(action="a.event", page=page_a)
        AuditLog.objects.create(action="b.event", page=page_b)
        self.client.force_login(manager)
        response = self.client.get("/admin/audit/")
        assert response.status_code == 200
        assert [entry.action for entry in response.context["entries"]] == ["a.event"]

    @override_settings(ACCOUNT_IDLE_TIMEOUT_SECONDS=1)
    def test_idle_session_expires_and_redirects_to_signin(self):
        import time

        user = User.objects.create_user(username="idle", password="safe-password")
        self.client.force_login(user)
        session = self.client.session
        session["_account_last_activity"] = time.time() - 10
        session.save()
        response = self.client.get("/")
        assert response.status_code == 302
        assert response["Location"] == "/accounts/login/"

    def test_deactivation_invalidates_existing_session(self):
        from django.contrib.sessions.models import Session

        admin = User.objects.create_user(username="admin-deactivate", password="safe-password")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        SecurityProfile.objects.create(user=admin, totp_confirmed=True)
        target = User.objects.create_user(username="target", password="safe-password")
        target_client = self.client_class()
        target_client.force_login(target)
        session_key = target_client.session.session_key
        self.client.force_login(admin)
        response = self.client.post(f"/admin/users/{target.pk}/deactivate/")
        assert response.status_code == 302
        target.refresh_from_db()
        assert not target.is_active
        assert not Session.objects.filter(session_key=session_key).exists()
        assert target_client.get("/")["Location"] == "/accounts/login/"

    def test_password_change_invalidates_other_sessions_and_keeps_current_session(self):
        from django.contrib.sessions.models import Session

        user = User.objects.create_user(username="password-change", password="Old-safe-password-2026!")
        SecurityProfile.objects.create(user=user, totp_confirmed=True)
        other_client = self.client_class()
        other_client.force_login(user)
        other_session_key = other_client.session.session_key
        self.client.force_login(user)
        response = self.client.post("/account/", {
            "old_password": "Old-safe-password-2026!",
            "new_password1": "New-safe-password-2026!",
            "new_password2": "New-safe-password-2026!",
        })
        assert response.status_code == 302
        user.refresh_from_db()
        assert user.check_password("New-safe-password-2026!")
        assert not Session.objects.filter(session_key=other_session_key).exists()
        assert self.client.get("/account/").status_code == 200
        assert other_client.get("/")["Location"] == "/accounts/login/"

    def test_login_locks_for_fifteen_minutes_on_fifth_failure(self):
        user = User.objects.create_user(username="locked", password="correct-password")
        for _ in range(5):
            self.client.post("/accounts/login/", {"username": "locked", "password": "wrong-password"})
        profile = SecurityProfile.objects.get(user=user)
        assert profile.locked_until is not None
        assert profile.locked_until > timezone.now() + timedelta(minutes=14)

    @override_settings(ACCOUNT_FERNET_KEY="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=")
    def test_signin_accepts_one_recovery_code_longer_than_totp(self):
        from accounts.services import enroll_totp, make_recovery_codes

        user = User.objects.create_user(username="optional", password="A-long-safe-password-2026!")
        secret, _ = enroll_totp(user)
        profile = SecurityProfile.objects.get(user=user)
        from accounts.services import confirm_totp

        assert confirm_totp(user, pyotp.TOTP(secret).now())
        code = make_recovery_codes(user)[0]
        assert len(code) > 8
        response = self.client.post("/accounts/login/", {"username": "optional", "password": "A-long-safe-password-2026!"})
        assert response["Location"] == "/accounts/2fa/challenge/"
        response = self.client.post("/accounts/2fa/challenge/", {"code": code})
        assert response["Location"] == "/"
        assert RecoveryCode.objects.filter(profile=profile, used_at__isnull=False).count() == 1
