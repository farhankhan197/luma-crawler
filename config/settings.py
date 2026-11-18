"""
Django settings for luma_crawler project.
Uses django-environ for all configuration.
"""
from pathlib import Path
import environ
from django.db.backends.signals import connection_created

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, True),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    USE_PROXIES=(bool, False),
    CRAWL_MAX_CONCURRENCY=(int, 4),
    CRAWL_START_DELAY=(float, 1.5),
    CRAWL_MAX_REQUESTS_PER_SECOND=(float, 0.5),
    RECRAWL_FUTURE_HOURS=(int, 24),
    HOST_YIELD_DECAY=(float, 0.9),
    SCHEMA_DRIFT_THRESHOLD=(float, 0.20),
    RECRAWL_MIN_HOURS=(int, 6),
    RECRAWL_MAX_DAYS=(int, 30),
    FRONTIER_BATCH_SIZE=(int, 100),
    STALE_THRESHOLD_MINUTES=(int, 15),
    GEOCODER_PROVIDER=(str, "none"),
)

environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-only-insecure-key")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "accounts.admin_config.SuperuserAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "lumacrawl",
    "accounts.apps.AccountsConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.IdleSessionTimeoutMiddleware",
    "accounts.middleware.RequiredTwoFactorMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.platform_flags",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

_db_config = env.db("DATABASE_URL", default="sqlite:///db.sqlite3")

# SQLite concurrency: set busy_timeout so threads wait instead of raising immediately
if _db_config.get("ENGINE") == "django.db.backends.sqlite3":
    _db_config.setdefault("OPTIONS", {})
    _db_config["OPTIONS"]["timeout"] = 60  # Django uses this as check_same_thread and isolation_level

DATABASES = {"default": _db_config}

# Apply SQLite busy_timeout pragma on every new connection
def set_sqlite_pragmas(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA busy_timeout = 60000")  # 60s
            cursor.execute("PRAGMA journal_mode = WAL")

connection_created.connect(set_sqlite_pragmas)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

EMAIL_BACKEND = env(
    "ACCOUNT_EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="luma-platform@localhost")
ACCOUNT_FERNET_KEY = env("ACCOUNT_FERNET_KEY", default="")
ACCOUNT_INVITATION_BASE_URL = env("ACCOUNT_INVITATION_BASE_URL", default="http://localhost:8000")
ACCOUNT_IDLE_TIMEOUT_SECONDS = env.int("ACCOUNT_IDLE_TIMEOUT_SECONDS", default=1800)
SESSION_SAVE_EVERY_REQUEST = True
SECURE_REFERRER_POLICY = "no-referrer"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# ── Crawler settings (read by crawler/settings.py too) ──────────────────────
CRAWLER_CONTACT_EMAIL = env("CRAWLER_CONTACT_EMAIL", default="admin@example.com")
USE_PROXIES = env.bool("USE_PROXIES", default=False)
PROXY_CSV_PATH = env("PROXY_CSV_PATH", default="proxies.csv")
PROXY_HEALTHCHECK_URL = env("PROXY_HEALTHCHECK_URL", default="https://httpbin.org/ip")
CRAWL_MAX_CONCURRENCY = env("CRAWL_MAX_CONCURRENCY")
CRAWL_START_DELAY = env("CRAWL_START_DELAY")
CRAWL_MAX_REQUESTS_PER_SECOND = env("CRAWL_MAX_REQUESTS_PER_SECOND")
RECRAWL_FUTURE_HOURS = env("RECRAWL_FUTURE_HOURS")
HOST_YIELD_DECAY = env("HOST_YIELD_DECAY")
SCHEMA_DRIFT_THRESHOLD = env("SCHEMA_DRIFT_THRESHOLD")
RECRAWL_MIN_HOURS = env("RECRAWL_MIN_HOURS")
RECRAWL_MAX_DAYS = env("RECRAWL_MAX_DAYS")
FRONTIER_BATCH_SIZE = env("FRONTIER_BATCH_SIZE")
STALE_THRESHOLD_MINUTES = env("STALE_THRESHOLD_MINUTES")
GEOCODER_PROVIDER = env("GEOCODER_PROVIDER").strip().lower()

import sys

# Spec 006 — Scheduling, approvals, and practice publisher
ALLOW_LIVE_MODE = env.bool("ALLOW_LIVE_MODE", default=False)

# Spec 007 — Operations and hardening
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", default="")
STATIC_ROOT = BASE_DIR / "staticfiles"
BACKUP_DIRECTORY = env("BACKUP_DIRECTORY", default=str(BASE_DIR / "backups"))
ALERT_EMAIL_RECIPIENTS = env.list("ALERT_EMAIL_RECIPIENTS", default=["admin@example.com"])
ALERT_WEBHOOK_URL = env("ALERT_WEBHOOK_URL", default="")
EVENT_RETENTION_DAYS = env.int("EVENT_RETENTION_DAYS", default=180)

# Upload size limits (REQ-007-10)
DATA_UPLOAD_MAX_MEMORY_SIZE = 5242880  # 5 MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 10485760  # 10 MB

# Security hardening when deployed in production (DEBUG=False)
if not DEBUG:
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=True)
    CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=True)
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)
    SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if "pytest" in sys.modules or any("pytest" in arg for arg in sys.argv):
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]





