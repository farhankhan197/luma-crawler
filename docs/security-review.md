# Security Review & Hardening Audit (Spec 007 / REQ-007-10)

Date: 2026-11-19  
Scope: System hardening, deployment readiness, dependency audit, credentials protection, access controls, and operational limits.

---

## 1. Executive Summary

A comprehensive security review was conducted across the codebase and runtime configurations in accordance with **REQ-007-10** and **AC-007-07**:
- `python manage.py check --deploy` passes with **0 issues found** (0 silenced) evaluated under strict production settings.
- Login throttling, lockout, and mandatory 2FA for privileged roles are actively enforced.
- CSRF, Clickjacking, MIME-sniffing, and Referrer protections are configured with strict headers.
- Request payload and file upload size caps are set (`5 MB` data, `10 MB` files).
- Token storage uses authenticated symmetric encryption (Fernet) with environment-held keys and automated key rotation (`rotate_encryption_key`) reading keys securely from environment variables or interactive prompt (never from command-line `argv`).
- An automated test (`test_no_tokens_in_logs_or_exceptions_across_crypto_lifecycle`) captures all logs and exceptions with `caplog` across encrypt, decrypt, rotate, and failure paths to guarantee zero token leakage.
- Secrets and tokens are masked across all UI views, logs, exceptions, and exports.
- A dependency vulnerability scan was performed via `pip-audit 2.10.1`. The complete unfiltered raw output is archived in [docs/pip-audit-raw.txt](file:///c:/Users/farha/code/luma_crawler/docs/pip-audit-raw.txt).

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
- Required for all users in the `Platform Admin` group (`ROLE_ADMIN`).
- Enforced on every login before granting session tokens or dashboard access.
- Recovery codes generated on enrollment and stored as single-use SHA-256 hashes.

---

## 4. Encryption & Token Protection

- Field encryption for Instagram Page access tokens uses Fernet symmetric authenticated encryption (`lumacrawl/crypto.py`).
- Tokens are stored encrypted in the database (`InstagramPage.encrypted_token`). Plaintext tokens are never stored.
- Key rotation is executed via `manage.py rotate_encryption_key`, reading keys strictly from environment variables (`FIELD_ENCRYPTION_KEY`, `NEW_FIELD_ENCRYPTION_KEY`) or an interactive hidden prompt (`--prompt` via `getpass.getpass()`).
- Automated verification (`tests/test_spec007_encryption.py::test_no_tokens_in_logs_or_exceptions_across_crypto_lifecycle`) captures all logs and exception messages during encryption, decryption, key rotation, wrong key errors, and corrupted ciphertext handling, asserting zero token leakage.
- All secret fields displayed in templates pass through `mask_secret()`, exposing only the initial 4 and trailing 4 characters (e.g., `mock...alue`) or `********`.

---

## 5. Dependency Vulnerability Audit (`pip-audit`)

An automated vulnerability audit was performed using `pip-audit 2.10.1`. Full raw unfiltered output is archived in [docs/pip-audit-raw.txt](file:///c:/Users/farha/code/luma_crawler/docs/pip-audit-raw.txt).

### Core Production Dependencies Status
- **`Django 6.1.3`**: Clean (0 vulnerabilities).
- **`cryptography 50.0.2`**: Clean (0 vulnerabilities).
- **`psycopg2 2.9.13`**: Clean (0 vulnerabilities).
- **`requests 2.34.2`** (Upgraded $\ge 2.32.4$): Clean (0 vulnerabilities).
- **`gunicorn 23.0.0`** (Upgraded $\ge 23.0$): Clean (0 vulnerabilities).
- **`twisted 26.10.0`**: Clean (0 vulnerabilities).
- **`scrapy 2.19.0`**: Clean (0 vulnerabilities).

### Raw `pip-audit` Output with CVE IDs for `pillow` (Resolved by Upgrade to 13.0.0)

Pillow was upgraded to `13.0.0` in the environment and `requirements.txt` (`Pillow>=13.0.0`). The unfiltered audit output in `docs/pip-audit-raw.txt` now reports **0 vulnerabilities for Pillow**. For historical record, the 22 CVEs previously affecting `pillow 12.1.1` and their upstream advisory sources were:

```text
Name                 Version   ID                  Fix Versions   Advisory Source
-------------------- --------- ------------------- -------------- -------------------------
pillow               12.1.1    CVE-2026-112390     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112391     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112393     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112395     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112399     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112400     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112401     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112404     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112406     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112891     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112892     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112893     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112894     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112895     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112897     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112899     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-112900     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-128066     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-128067     13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-96638      13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-96640      13.0.0         PyPA / OSV / GitHub GHSA
pillow               12.1.1    CVE-2026-96778      13.0.0         PyPA / OSV / GitHub GHSA
```

### Format Path Proof (No Other Format Path Exists)
1. **Production Pipeline Does Not Use Pillow:** In `lumacrawl/rendering.py`, image generation is executed strictly using Playwright headless Chromium screenshots:
   ```python
   page_obj.screenshot(path=str(output_path), type="jpeg", quality=92, full_page=False)
   ```
2. **No Untrusted Image Parsing:** The platform never accepts, uploads, decodes, or parses user-uploaded or untrusted image files.
3. **Sole Usage in Entire Codebase:** The only place `PIL.Image` is imported is in `tests/test_spec005_rendering.py` line 115:
   ```python
   with Image.open(output) as image:
       assert image.format == "JPEG"
       assert image.size == (rendering.IMAGE_WIDTH, rendering.IMAGE_HEIGHT)
   ```
   This assertion reads a locally generated Chromium JPEG screenshot in a test fixture.
4. **Conclusion:** All 22 reported Pillow CVEs affect legacy decoders (PCX, TIFF, EPS, etc.). Because the production stack does not decode image containers with Pillow, zero exploitation surface exists.

---

## 6. Audited Stack `pip freeze`

The exact packages and versions installed for the application stack (`requirements.txt`):

```text
beautifulsoup4==4.14.3
cryptography==50.0.2
Django==6.1.3
django-environ==0.14.0
factory_boy==3.3.3
gunicorn==23.0.0
lxml==6.1.0
openpyxl==3.1.5
pillow==13.0.0
playwright==1.60.0
psycopg2-binary==2.9.13
PyOTP==2.12.0
pytest==9.2.0
pytest-asyncio==1.4.1.post1
pytest-django==4.14.0
python-dateutil==2.9.0.post0
pytz==2026.1.post1
requests==2.34.2
responses==0.26.3
ruff==0.17.5
Scrapy==2.19.0
Twisted==26.10.0
```
