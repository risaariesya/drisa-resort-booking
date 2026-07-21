import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    ENVIRONMENT = os.environ.get("DRIMS_ENV", "development").strip().lower()
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-before-production")
    CHECKIN_CODE_SECRET = os.environ.get("CHECKIN_CODE_SECRET", SECRET_KEY)
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://drims:drims@127.0.0.1:5432/drims",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
    }
    DEBUG = _env_bool("FLASK_DEBUG", False)
    FEATURE_CUSTOMER_ACCOUNTS_ENABLED = _env_bool(
        "FEATURE_CUSTOMER_ACCOUNTS_ENABLED", True
    )
    FEATURE_CUSTOMER_BOOKING_ENABLED = _env_bool(
        "FEATURE_CUSTOMER_BOOKING_ENABLED", False
    )
    CUSTOMER_SESSION_TIMEOUT_MINUTES = int(
        os.environ.get("CUSTOMER_SESSION_TIMEOUT_MINUTES", "120")
    )
    CUSTOMER_REMEMBER_DAYS = int(os.environ.get("CUSTOMER_REMEMBER_DAYS", "30"))
    BASE_URL = os.environ.get("DRIMS_BASE_URL", "http://127.0.0.1:5000")
    BACKUP_DIRECTORY = os.environ.get(
        "BACKUP_DIRECTORY", str(BASE_DIR / "var" / "backups")
    )
    AUTH_COOKIE_NAME = "drims_session"
    AUTH_SESSION_DAYS = 30
    SESSION_COOKIE_NAME = "drims_session"
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("COOKIE_SECURE", ENVIRONMENT == "production")
    SESSION_REFRESH_EACH_REQUEST = True
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
