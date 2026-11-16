# Account security operations

Spec 002 adds invited accounts, page roles, two-factor authentication, and audit events. It does not connect to Instagram or Meta.

## Initial Admin

Create the first platform Admin from the project environment:

```sh
python manage.py create_admin <username> --email <address>
```

The command prompts for a password, creates the `Admin` platform group membership (not a Django superuser), and requires TOTP enrollment at first sign-in. Use a separate Django superuser only when developer access to `/django-admin/` is needed.

## Encryption key

TOTP secrets are encrypted with Fernet. Generate a key locally and store it in the environment or an ignored `.env` file; never commit it:

```sh
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Set `ACCOUNT_FERNET_KEY` to that value before enrolling users. Back up the value securely with the deployment's secrets. Losing it makes enrolled TOTP secrets unrecoverable; a platform Admin can then be reset from the host with:

```sh
python manage.py reset_2fa <admin-username>
```

Resetting clears the device and recovery codes, invalidates sessions, and records an audit event. The Admin must enroll again on next sign-in. To rotate the encryption key without lockouts, decrypt and re-encrypt every stored secret with a planned key migration; do not replace the key directly.

## Invitations

`ACCOUNT_EMAIL_BACKEND` defaults to Django's console backend. The Admin Users page generates a seven-day single-use invitation and displays its link once. The raw token is carried in the URL fragment, which browsers do not send in HTTP requests, then posted in the acceptance form; only its SHA-256 digest is stored. Configure `ACCOUNT_INVITATION_BASE_URL` for the deployment origin. Real email delivery is deferred to Spec 007.

## Sessions and audit

`ACCOUNT_IDLE_TIMEOUT_SECONDS` sets the inactivity limit (default 1800 seconds). Deactivating a user, changing their password, or resetting their 2FA removes other active sessions. Audit entries are immutable through the application and Django admin; direct database-administrator access remains a trusted operational boundary.

The built-in Django admin is available at `/django-admin/` to active superusers only. Django users and role groups are managed through the audited platform UI and are not registered there. Security profiles and credential-bearing records are not registered; audit records are view-only.
