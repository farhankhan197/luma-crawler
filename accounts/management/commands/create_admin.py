from getpass import getpass

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from accounts.models import SecurityProfile
from accounts.services import audit


class Command(BaseCommand):
    help = "Create a platform Admin account; it must enroll in 2FA on first sign-in."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        username = options["username"].strip()
        email = options["email"].strip().lower()
        try:
            validate_email(email)
        except Exception as exc:
            raise CommandError("A valid email address is required.") from exc
        if User.objects.filter(username__iexact=username).exists() or User.objects.filter(email__iexact=email).exists():
            raise CommandError("That username or email is already in use.")
        password = getpass("Password: ")
        confirmation = getpass("Confirm password: ")
        if password != confirmation:
            raise CommandError("Passwords did not match.")
        user = User.objects.create_user(username=username, email=email, password=password)
        user.groups.add(Group.objects.get_or_create(name="Admin")[0])
        SecurityProfile.objects.create(user=user, force_totp_setup=True)
        audit("admin.created", target=user, metadata={"username": username})
        self.stdout.write(self.style.SUCCESS(f"Created platform Admin {username}; 2FA enrollment is required at first login."))
