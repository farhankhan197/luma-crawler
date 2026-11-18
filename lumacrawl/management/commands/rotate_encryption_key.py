"""Management command: rotate_encryption_key (Spec 007 / REQ-007-04).

Re-encrypts all encrypted tokens from old Fernet key to new Fernet key.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import InstagramPage
from lumacrawl.crypto import decrypt_token, encrypt_token


class Command(BaseCommand):
    help = "Re-encrypt stored tokens with a new Fernet encryption key."

    def add_arguments(self, parser):
        parser.add_argument("--old-key", required=True, help="Previous Fernet encryption key.")
        parser.add_argument("--new-key", required=True, help="New Fernet encryption key.")

    def handle(self, *args, **options):
        old_key = options["old_key"].strip()
        new_key = options["new_key"].strip()

        if old_key == new_key:
            raise CommandError("New key must be different from old key.")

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
