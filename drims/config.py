import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Config:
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
    DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"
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
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
