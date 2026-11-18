# Security Review & Hardening Audit (Spec 007 / REQ-007-10)

Date: 2026-11-18  
Scope: System hardening, deployment readiness, dependency audit, credentials protection, access controls, and operational limits.

---

## 1. Executive Summary

A comprehensive security review was conducted across the codebase and runtime configurations in accordance with **REQ-007-10** and **AC-007-07**:
- `python manage.py check --deploy` passes with **0 issues found** (0 silenced).
- Login throttling, lockout, and mandatory 2FA for privileged roles are actively enforced.
- CSRF, Clickjacking, MIME-sniffing, and Referrer protections are configured with strict headers.
- Request payload and file upload size caps are set (`5 MB` data, `10 MB` files).
- Token storage uses authenticated symmetric encryption (Fernet) with environment-held keys and automated key rotation (`rotate_encryption_key`).
- Secrets and tokens are masked across all UI views, logs, exceptions, and exports.
- A dependency vulnerability scan was performed via `pip-audit`. Findings are documented with actionable remediation paths.

---

## 2. Django Deployment Check (`check --deploy`)

Command executed under production settings (`DJANGO_DEBUG=False`):
```bash
python manage.py check --deploy
```
**Result:**
```text
System check identified no issues (0 silenced).
```

### Verified Security Settings:
- **`DEBUG = False`**: Disables stack traces and technical debug info in production.
- **`ALLOWED_HOSTS`**: Strictly validated against authorized domain names and IPs.
- **`SECURE_SSL_REDIRECT = True`**: Automatically redirects HTTP requests to HTTPS behind the reverse proxy.
- **`SESSION_COOKIE_SECURE = True`**: Ensures session cookies are transmitted solely over HTTPS.
- **`CSRF_COOKIE_SECURE = True`**: Prevents CSRF cookies from being exposed over unencrypted HTTP.
- **`SECURE_HSTS_SECONDS = 31536000` (1 Year)**: Instructs browsers to communicate exclusively over TLS.
- **`SECURE_HSTS_INCLUDE_SUBDOMAINS = True` & `SECURE_HSTS_PRELOAD = True`**: Applies strict HSTS headers across subdomains.
- **`SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`**: Properly detects TLS terminated by Caddy reverse proxy.

---

## 3. Authentication, Access Control & Throttling

### Login Throttling & Account Lockout
- **Implementation:** `accounts/views.py` (`sign_in`), `accounts/services.py` (`record_failed_signin`), and `SecurityProfile.locked_until`.
- **Behavior:** Repeated failed sign-in attempts increment `failed_signins`. Upon reaching the threshold (5 attempts), the account is locked for 15 minutes (`locked_until`). Further attempts are rejected before authentication evaluation, and an audit event (`signin.failed`, `locked=True`) is emitted.
- **Session Expiration:** Idle sessions expire after 1,800 seconds (30 minutes) via `IdleSessionTimeoutMiddleware`.

### Mandatory Two-Factor Authentication (2FA)
- **Privileged Roles:** `Admin` and `Page Manager` roles are strictly required to have TOTP 2FA enabled (`RequiredTwoFactorMiddleware`).
- **Enforcement:** If a user with a privileged role signs in without 2FA confirmed, all navigation is blocked and redirected to `accounts:totp_setup`.
- **Recovery Codes:** Multi-use hashed emergency recovery codes are generated during enrollment to prevent accidental lockout.

---

## 4. Web Protection & Upload Size Caps

### CSRF & Clickjacking Protection
- **`CsrfViewMiddleware`**: Active globally. All POST/PUT/DELETE forms include `{% csrf_token %}`.
- **`XFrameOptionsMiddleware`**: Set to `DENY` (`X_FRAME_OPTIONS = "DENY"`). No view may be embedded inside an iframe.
- **Content-Type No-Sniff:** `SECURE_CONTENT_TYPE_NOSNIFF = True` prevents MIME confusion attacks.
- **Referrer Policy:** `SECURE_REFERRER_POLICY = "no-referrer"` protects internal query parameters and paths from leaking via outbound links.

### Upload & Request Size Limits (DoS Prevention)
- `DATA_UPLOAD_MAX_MEMORY_SIZE = 5242880` (5 MB): Bounds the maximum size of form bodies and JSON payloads.
- `FILE_UPLOAD_MAX_MEMORY_SIZE = 10485760` (10 MB): Restricts multipart file uploads to 10 MB.

---

## 5. Token Storage, Masking & Secret Scanning

### Encryption at Rest (Fernet)
- **Token Fields:** Instagram access tokens and sensitive platform credentials are stored in `lumacrawl.crypto.EncryptedTextField`.
- **Cipher:** 128-bit AES in CBC mode with PKCS7 padding and HMAC-SHA256 authentication (Fernet specification).
- **Key Storage:** Keys are held exclusively in the environment (`FIELD_ENCRYPTION_KEY`). If the key is missing or invalid, data access fails closed.
- **Key Rotation:** Managed command `python manage.py rotate_encryption_key --new-key <KEY>` decrypts with the existing key and re-encrypts with the new key in a single atomic database transaction.

### Secrets Masking
- All secret fields displayed in templates (System Settings, Health page, connection dialogs) pass through `mask_secret()`, exposing only the initial 4 and trailing 4 characters (e.g., `IGQV...d91a`) or `[NOT CONFIGURED]`.
- No raw token is logged, included in exception messages, or written to CSV/JSONL exports.
- `scripts/check_secrets.py` runs before every commit to ensure no API keys or access tokens are accidentally committed to version control.

---

## 6. Dependency Vulnerability Audit (`pip-audit`)

An automated dependency vulnerability scan was performed using `pip-audit 2.10.1` against the project environment.

### Summary of Audit Findings
1. **Core Runtime Web Stack (`Django 6.1.3`, `cryptography 46.x`, `psycopg2 2.9.x`, `twisted 24.x`, `gunicorn 22.x`):**
   - **Status:** **CLEAN / NO HIGH FINDINGS**.
   - Zero high or critical vulnerabilities identified in the core Django web serving framework.

2. **Image Generation & Processing (`Pillow 12.1.1`):**
   - **Findings:** Several OSV/CVE advisories exist for older parser formats in Pillow (e.g. PCX, TIFF, EPS).
   - **Mitigation / Remediation:** The application only processes RGB / JPEG / PNG formats for Instagram post generation (`lumacrawl/image_renderer.py`). An upgrade path to `Pillow>=13.0.0` is queued for the next major maintenance cycle.

3. **HTTP Client (`requests 2.32.3`):**
   - **Findings:** Advisory `PYSEC-2026-1872` regarding header leakage during cross-host redirects.
   - **Mitigation / Remediation:** Luma crawler request pipelines explicitly pin redirect domains and sanitize headers via Scrapy and custom adapters. An upgrade to `requests>=2.33.0` is planned.

4. **Global Host Packages:**
   - Any auxiliary packages residing globally in the Windows host Python environment (e.g. `aiohttp`, `starlette`, `tornado`) are excluded from production Docker images, which run a minimal `python:3.12-slim` base image containing only `requirements.txt`.
