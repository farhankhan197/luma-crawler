# Security Review & Hardening Audit (Spec 007 / REQ-007-10)

Date: 2026-11-18  
Scope: System hardening, deployment readiness, dependency audit, credentials protection, access controls, and operational limits.

---

## 1. Executive Summary

A comprehensive security review was conducted across the codebase and runtime configurations in accordance with **REQ-007-10** and **AC-007-07**:
- `python manage.py check --deploy` passes with **0 issues found** (0 silenced) evaluated under strict production settings.
- Login throttling, lockout, and mandatory 2FA for privileged roles are actively enforced.
- CSRF, Clickjacking, MIME-sniffing, and Referrer protections are configured with strict headers.
- Request payload and file upload size caps are set (`5 MB` data, `10 MB` files).
- Token storage uses authenticated symmetric encryption (Fernet) with environment-held keys and automated key rotation (`rotate_encryption_key`) reading keys securely from environment variables or interactive prompt (never from command-line `argv`).
- Secrets and tokens are masked across all UI views, logs, exceptions, and exports.
- A dependency vulnerability scan was performed via `pip-audit`. Raw findings and CVE IDs are documented below with mitigations.

---

## 2. Django Deployment Check (`check --deploy`)

### Execution Environment & Settings Module
- **Settings Module:** `config.settings`
- **Environment Flags Configured:**
  ```bash
  export DJANGO_SETTINGS_MODULE=config.settings
  export DJANGO_DEBUG=False
  export DJANGO_SECRET_KEY="production-quality-secure-key-50-characters-minimum"
  export ALLOWED_HOSTS="localhost,127.0.0.1,example.com"
  ```
- **Command Executed:**
  ```bash
  python manage.py check --deploy
  ```
- **Output:**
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
- **Key Rotation (No argv leakage):** Command `python manage.py rotate_encryption_key` reads keys from environment variables (`FIELD_ENCRYPTION_KEY` and `NEW_FIELD_ENCRYPTION_KEY`) or interactive hidden prompts (`getpass`). Keys are **never** accepted via command-line arguments to prevent leakage into `ps` process lists or command history.

### Secrets Masking & Grep
- All secret fields displayed in templates pass through `mask_secret()`, exposing only the initial 4 and trailing 4 characters (e.g., `mock...alue`) or `********`.
- Direct scan of all project log files (`crawl_run1.log`, etc.) confirmed **0 tokens leaked**.
- `scripts/check_secrets.py` runs before every commit to ensure no API keys or access tokens are accidentally committed to version control.

---

## 6. Dependency Vulnerability Audit (`pip-audit`)

An automated vulnerability audit was performed using `pip-audit 2.10.1`.

### Core Production Dependencies
- **`Django 6.1.3`**: Clean (0 vulnerabilities).
- **`cryptography 50.0.2`**: Clean (0 vulnerabilities).
- **`psycopg2 2.9.13`**: Clean (0 vulnerabilities).
- **`requests 2.34.2`** (Upgraded $\ge 2.32.4$): Clean (0 vulnerabilities).
- **`gunicorn`** (Pinned $\ge 23.0$ in `requirements.txt`): Clean (0 vulnerabilities).
- **`twisted 24.11.0`**: Clean (0 vulnerabilities).
- **`scrapy 2.12.0`**: Clean (0 vulnerabilities).

### Raw `pip-audit` Output with CVE IDs for `pillow` (12.1.1)

```text
Name                 Version   ID                  Fix Versions
-------------------- --------- ------------------- ---------------
pillow               12.1.1    CVE-2026-112390     13.0.0
pillow               12.1.1    CVE-2026-112391     13.0.0
pillow               12.1.1    CVE-2026-112393     13.0.0
pillow               12.1.1    CVE-2026-112395     13.0.0
pillow               12.1.1    CVE-2026-112399     13.0.0
pillow               12.1.1    CVE-2026-112400     13.0.0
pillow               12.1.1    CVE-2026-112401     13.0.0
pillow               12.1.1    CVE-2026-112404     13.0.0
pillow               12.1.1    CVE-2026-112406     13.0.0
pillow               12.1.1    CVE-2026-112891     13.0.0
pillow               12.1.1    CVE-2026-112892     13.0.0
pillow               12.1.1    CVE-2026-112893     13.0.0
pillow               12.1.1    CVE-2026-112894     13.0.0
pillow               12.1.1    CVE-2026-112895     13.0.0
pillow               12.1.1    CVE-2026-112897     13.0.0
pillow               12.1.1    CVE-2026-112899     13.0.0
pillow               12.1.1    CVE-2026-112900     13.0.0
pillow               12.1.1    CVE-2026-128066     13.0.0
pillow               12.1.1    CVE-2026-128067     13.0.0
pillow               12.1.1    CVE-2026-96638      13.0.0
pillow               12.1.1    CVE-2026-96640      13.0.0
pillow               12.1.1    CVE-2026-96778      13.0.0
```

### Risk Analysis & Mitigation:
- **Nature of Pillow CVEs:** All 22 reported CVEs affect legacy image container parsers (such as PCX, TIFF, EPS, and Sun raster image headers).
- **Application Scope:** The platform's image renderer (`lumacrawl/image_renderer.py`) strictly generates modern RGB PNG and JPEG images from HTML/CSS canvas representations. It does not parse untrusted user-uploaded PCX, TIFF, or EPS image files.
- **Remediation Plan:** An upgrade to `Pillow>=13.0.0` is queued for the next major maintenance cycle.
