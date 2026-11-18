"""Management command: rotate_encryption_key (Spec 007 / REQ-007-04).

Re-encrypts all encrypted tokens from old Fernet key to new Fernet key.
Reads keys from environment variables or secure interactive prompts — NEVER from argv.
"""

import getpass
import os

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import InstagramPage
from lumacrawl.crypto import decrypt_token, encrypt_token


class Command(BaseCommand):
    help = "Re-encrypt stored tokens with a new Fernet encryption key from env vars or interactive prompt."

    def add_arguments(self, parser):
        parser.add_argument(
            "--old-key-env",
            default="FIELD_ENCRYPTION_KEY",
            help="Environment variable name holding the current Fernet key (default: FIELD_ENCRYPTION_KEY).",
        )
        parser.add_argument(
            "--new-key-env",
            default="NEW_FIELD_ENCRYPTION_KEY",
            help="Environment variable name holding the new Fernet key (default: NEW_FIELD_ENCRYPTION_KEY).",
        )
        parser.add_argument(
            "--prompt",
            action="store_true",
            help="Interactively prompt for keys using secure password input instead of reading environment.",
        )

    def handle(self, *args, **options):
        old_key = None
        new_key = None

        if options["prompt"]:
            old_key = getpass.getpass("Enter current Fernet encryption key: ").strip()
            new_key = getpass.getpass("Enter new Fernet encryption key: ").strip()
        else:
            old_key_env = options["old_key_env"]
            new_key_env = options["new_key_env"]

            old_key = os.environ.get(old_key_env) or getattr(settings, "FIELD_ENCRYPTION_KEY", "")
            new_key = os.environ.get(new_key_env, "")

            if not old_key:
                old_key = getpass.getpass(f"Environment variable '{old_key_env}' not set. Enter current key: ").strip()
            if not new_key:
                new_key = getpass.getpass(f"Environment variable '{new_key_env}' not set. Enter new key: ").strip()

        if not old_key or not new_key:
            raise CommandError("Both old and new encryption keys must be provided.")

        old_key = old_key.strip()
        new_key = new_key.strip()

        if old_key == new_key:
            raise CommandError("New key must be different from old key.")

        # Validate Fernet key format
        try:
            Fernet(old_key.encode("utf-8") if isinstance(old_key, str) else old_key)
        except Exception as exc:
            raise CommandError(f"Current key is not a valid Fernet key: {exc}")

        try:
            Fernet(new_key.encode("utf-8") if isinstance(new_key, str) else new_key)
        except Exception as exc:
            raise CommandError(f"New key is not a valid Fernet key: {exc}")

        pages = InstagramPage.objects.exclude(encrypted_token="")
        count = 0

        with transaction.atomic():
            for page in pages:
                decrypted = decrypt_token(page.encrypted_token, key=old_key)
                page.encrypted_token = encrypt_token(decrypted, key=new_key)
                page.save(update_fields=["encrypted_token"])
                count += 1

        self.stdout.write(
            self.style.SUCCESS(f"Successfully rotated encryption keys for {count} page(s).")
        )
