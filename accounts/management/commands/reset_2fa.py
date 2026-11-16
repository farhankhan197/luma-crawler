from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from accounts.models import RecoveryCode, SecurityProfile
from accounts.services import audit, invalidate_user_sessions


class Command(BaseCommand):
    help = "Reset an Admin's 2FA enrollment so the account must enroll again at next sign-in."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        try:
            user = User.objects.get(username=options["username"], is_active=True)
        except User.DoesNotExist as exc:
            raise CommandError("No active user has that username.") from exc
        if not user.groups.filter(name="Admin").exists():
            raise CommandError("Only a platform Admin can have 2FA reset with this command.")
        profile, _ = SecurityProfile.objects.get_or_create(user=user)
        profile.totp_secret_encrypted = ""
        profile.totp_confirmed = False
        profile.last_totp_timecode = None
        profile.force_totp_setup = True
        profile.save(update_fields=["totp_secret_encrypted", "totp_confirmed", "last_totp_timecode", "force_totp_setup"])
        RecoveryCode.objects.filter(profile=profile).delete()
        invalidate_user_sessions(user)
        audit("2fa.reset", target=user)
        self.stdout.write(self.style.SUCCESS(f"2FA reset for {user.username}; enrollment is required at next sign-in."))
