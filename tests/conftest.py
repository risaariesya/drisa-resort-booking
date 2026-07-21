import os
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import text

from drims import create_app
from drims.cli import seed_core_data
from drims.extensions import db


ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://drims:drims@127.0.0.1:5432/drims_test",
)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    CHECKIN_CODE_SECRET = "test-checkin-hmac-key"
    SQLALCHEMY_DATABASE_URI = TEST_DATABASE_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    BACKUP_DIRECTORY = "/tmp/drims-test-backups"
    SESSION_COOKIE_NAME = "drims_test_session"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=1)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
    DEBUG = False
    FEATURE_CUSTOMER_ACCOUNTS_ENABLED = True
    FEATURE_CUSTOMER_BOOKING_ENABLED = False
    CUSTOMER_SESSION_TIMEOUT_MINUTES = 120
    CUSTOMER_REMEMBER_DAYS = 30
    BASE_URL = "http://localhost"


def _psycopg_url(url):
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _database_available():
    try:
        with psycopg.connect(_psycopg_url(TEST_DATABASE_URL), connect_timeout=2):
            return True
    except psycopg.Error:
        return False


@pytest.fixture()
def app(monkeypatch):
    if not _database_available():
        pytest.skip(
            "PostgreSQL ujian tidak tersedia; tetapkan TEST_DATABASE_URL kepada database PostgreSQL."
        )
    monkeypatch.setenv("ADMIN_PIN", "123456")
    monkeypatch.setenv("ADMIN_PHONE", "0194241064")
    env = os.environ.copy()
    env["DATABASE_URL"] = TEST_DATABASE_URL
    migration = subprocess.run(
        [sys.executable, "-m", "flask", "--app", "run.py", "db", "upgrade"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert migration.returncode == 0, migration.stdout + migration.stderr

    application = create_app(TestConfig)
    with application.app_context():
        db.session.remove()
        tables = ", ".join('"{}"'.format(name) for name in db.metadata.tables)
        db.session.execute(text("TRUNCATE {} CASCADE".format(tables)))
        db.session.commit()
        seed_core_data()
    yield application
    with application.app_context():
        db.session.remove()


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf_from(response):
    match = re.search(rb'name="_csrf" value="([^"]+)"', response.data)
    assert match, response.data[:500]
    return match.group(1).decode()


@pytest.fixture()
def csrf():
    return csrf_from


@pytest.fixture()
def owner(app):
    from drims.models import User

    with app.app_context():
        return User.query.filter_by(phone="60194241064").one().id


@pytest.fixture()
def reception(app):
    from drims.models import Role, User, UserRole
    from drims.services.auth import hash_pin

    with app.app_context():
        role = Role.query.filter_by(code="RECEPTION").one()
        user = User(
            name="Reception Test",
            phone="60112223344",
            email="reception@example.test",
            pin_hash=hash_pin("123456"),
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(UserRole(user=user, role=role))
        db.session.commit()
        return user.id


@pytest.fixture()
def customer(app):
    from drims.models import Role, User, UserRole
    from drims.services.auth import hash_pin

    with app.app_context():
        role = Role.query.filter_by(code="CUSTOMER").one()
        user = User(
            name="Customer Test",
            phone="60113334444",
            email="customer@example.test",
            pin_hash=hash_pin("123456"),
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(UserRole(user=user, role=role))
        db.session.commit()
        return user.id


@pytest.fixture()
def admin_client(client, csrf):
    response = client.get("/admin/login")
    token = csrf(response)
    response = client.post(
        "/admin/login",
        data={"_csrf": token, "phone": "0194241064", "pin": "123456"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    return client
