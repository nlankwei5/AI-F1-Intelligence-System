"""
Django settings for the pit wall decision platform.

Everything environment-specific is read from .env (see .env.example).
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    """Read an env var, treating an empty value as unset."""
    value = os.getenv(name)
    return value if value not in (None, "") else default


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-key")
DEBUG = env("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
TESTING = "test" in sys.argv

INSTALLED_APPS = [
    "daphne",  # ASGI runserver (HTTP + WebSockets)
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "corsheaders",
    "channels",
    # Domain-agnostic decision engine
    "engine",
    # Domain packs
    "domains.f1",
    # Supporting apps
    "ingestion",
    "analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"
ASGI_APPLICATION = "core.asgi.application"

# Database: Postgres by default (docker compose), SQLite if DB_ENGINE says so.
DB_ENGINE = env("DB_ENGINE", "django.db.backends.postgresql")
if DB_ENGINE.endswith("sqlite3"):
    DATABASES = {"default": {"ENGINE": DB_ENGINE, "NAME": BASE_DIR / "db.sqlite3"}}
else:
    DATABASES = {
        "default": {
            "ENGINE": DB_ENGINE,
            "NAME": env("DB_NAME", "pitwall"),
            "USER": env("DB_USER", "pitwall"),
            "PASSWORD": env("DB_PASSWORD", "pitwall"),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", "5433"),
        }
    }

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
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 100,
}

# The React dev server talks to the API directly.
CORS_ALLOWED_ORIGINS = env(
    "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",")

# --- Redis / Celery / Channels -------------------------------------------------
REDIS_URL = env("REDIS_URL", "redis://localhost:6379")

CELERY_BROKER_URL = f"{REDIS_URL}/0"
CELERY_RESULT_BACKEND = f"{REDIS_URL}/0"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
CELERY_TASK_ALWAYS_EAGER = TESTING or env("CELERY_EAGER", "0") == "1"

if TESTING:
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [f"{REDIS_URL}/1"]},
        }
    }

CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
        if TESTING
        else {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": f"{REDIS_URL}/2"}
    )
}

# --- Streaming -----------------------------------------------------------------
KAFKA_BOOTSTRAP_SERVERS = env("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
# "kafka" in normal runs; "memory" runs runner + processor in one process without a broker.
EVENT_BUS = env("EVENT_BUS", "kafka")

# --- Data + AI -------------------------------------------------------------------
FASTF1_CACHE_DIR = env("FASTF1_CACHE_DIR", str(BASE_DIR / "fastf1_cache"))
# AI narration: any provider (see analytics/llm.py). The legacy OPENAI_API_KEY /
# OPENAI_MODEL still work and imply LLM_PROVIDER=openai.
_legacy_openai = env("OPENAI_API_KEY")
LLM_PROVIDER = env("LLM_PROVIDER", "openai" if _legacy_openai else "none")
LLM_API_KEY = env("LLM_API_KEY") or (_legacy_openai if LLM_PROVIDER == "openai" else None)
LLM_MODEL = env("LLM_MODEL") or (env("OPENAI_MODEL") if LLM_PROVIDER == "openai" else None)
LLM_BASE_URL = env("LLM_BASE_URL")
if TESTING:  # tests never call an LLM
    LLM_PROVIDER, LLM_API_KEY = "none", None

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {
        "engine": {"handlers": ["console"], "level": "INFO"},
        "domains": {"handlers": ["console"], "level": "INFO"},
        "analytics": {"handlers": ["console"], "level": "INFO"},
    },
}
