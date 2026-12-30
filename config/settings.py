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
    CSRF_TRUSTED_ORIGINS=(list, []),
    USE_PROXY_SSL_HEADER=(bool, False),
    DISABLE_2FA=(bool, False),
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
    RUN_HEARTBEAT_TIMEOUT_SECONDS=(int, 120),
    CRAWLER_SCOPE=(str, "IN"),
    CRAWLER_DEFAULT_SCOPE=(str, "IN"),
    CRAWLER_ONLINE_EVENT_RULE=(str, "strict"),
    GEOCODER_PROVIDER=(str, "none"),
)

environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-only-insecure-key")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env("CSRF_TRUSTED_ORIGINS")
if env("USE_PROXY_SSL_HEADER"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
DISABLE_2FA = env("DISABLE_2FA")

INSTALLED_APPS = [
    "accounts.admin_config.SuperuserAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.postgres",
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
SECURE_REFERRER_POLICY = "same-origin"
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
RUN_HEARTBEAT_TIMEOUT_SECONDS = env("RUN_HEARTBEAT_TIMEOUT_SECONDS")
CRAWLER_SCOPE = env("CRAWLER_SCOPE")
CRAWLER_DEFAULT_SCOPE = CRAWLER_SCOPE
CRAWLER_ONLINE_EVENT_RULE = env("CRAWLER_ONLINE_EVENT_RULE").strip().lower()
GEOCODER_PROVIDER = env("GEOCODER_PROVIDER").strip().lower()

import sys

# Spec 006 — Scheduling, approvals, and practice publisher
ALLOW_LIVE_MODE = env.bool("ALLOW_LIVE_MODE", default=False)

# Spec 007 — Operations and hardening
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", default="")

if "pytest" in sys.modules or any("pytest" in arg for arg in sys.argv):
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]





