from pathlib import Path

import pytest
from sqlalchemy import event

from drims import create_app
from drims.cli import seed_core_data
from drims.extensions import db
from drims.models import Booking, Resort, Room, RoomAllocation, Setting, User
from drims.security import DEFAULT_SECRET
from drims.services.customer_content import public_room_view
from drims.services.settings import get_setting, get_settings


def _query_count(app, client, path):
    statements = []

    def record_query(*args):
        statements.append(args[2])

    with app.app_context():
        engine = db.engine
        event.listen(engine, "before_cursor_execute", record_query)
    try:
        response = client.get(path)
    finally:
        event.remove(engine, "before_cursor_execute", record_query)
    return response, len(statements)


def test_customer_feature_routes_are_server_disabled_without_writes(app, client):
    app.config["FEATURE_CUSTOMER_ACCOUNTS_ENABLED"] = False
    with app.app_context():
        before = {
            "users": User.query.count(),
            "bookings": Booking.query.count(),
            "allocations": RoomAllocation.query.count(),
        }

    assert client.get("/login").status_code == 404
    assert client.get("/register").status_code == 404

    for path in ("/log-masuk", "/daftar", "/tempahan"):
        response = client.get(path)
        assert response.status_code == 200
        assert "Tempahan dalam talian akan dibuka tidak lama lagi".encode() in response.data

    assert client.get("/api/availability?checkin=2026-08-01&checkout=2026-08-02").status_code == 404

    assert client.post("/log-masuk", data={"phone": "0199999999", "pin": "1234"}).status_code == 403
    assert client.post(
        "/daftar",
        data={
            "name": "Pengguna Baharu",
            "phone": "0199999999",
            "pin": "123456",
            "pin_confirm": "123456",
        },
    ).status_code == 403
    assert client.post(
        "/tempahan",
        data={
            "guest_name": "Tetamu Ujian",
            "guest_phone": "0199999999",
            "room_id": "00000000-0000-0000-0000-000000000000",
            "checkin_date": "2026-08-01",
            "checkout_date": "2026-08-02",
        },
    ).status_code == 403
    assert client.post("/api/availability").status_code == 403

    with app.app_context():
        after = {
            "users": User.query.count(),
            "bookings": Booking.query.count(),
            "allocations": RoomAllocation.query.count(),
        }
    assert after == before


def test_customer_view_model_whitelists_fields_and_hides_internal_notes(app, client):
    with app.app_context():
        room = Room.query.filter_by(code="RISA-3").one()
        conflict_note = room.conflict_note
        source_reference = room.source_reference
        public_fields = set(public_room_view(room))
    assert "data_conflict" not in public_fields
    assert "conflict_note" not in public_fields
    assert "source_reference" not in public_fields

    for path in ("/", "/bilik", "/bilik/{}".format(room.id), "/galeri"):
        html = client.get(path).get_data(as_text=True)
        lowered = html.lower()
        assert conflict_note not in html
        assert source_reference not in html
        for internal_term in (
            "master_prompt",
            "settings database",
            "database drims",
            "nombor halaman katalog",
            "semakan owner",
        ):
            assert internal_term not in lowered


@pytest.mark.parametrize(
    ("path", "budget"),
    (("/", 8), ("/bilik", 6), ("/galeri", 6)),
)
def test_customer_page_query_budgets(app, client, path, budget):
    response, count = _query_count(app, client, path)
    assert response.status_code == 200
    assert count <= budget, "{} menggunakan {} query (budget {})".format(path, count, budget)


def test_room_detail_query_budget(app, client):
    with app.app_context():
        room_id = Room.query.filter_by(code="RISA-1").one().id
    response, count = _query_count(app, client, "/bilik/{}".format(room_id))
    assert response.status_code == 200
    assert count <= 6


def test_settings_bulk_loader_uses_one_query_and_request_cache(app):
    statements = []

    def record_query(*args):
        statements.append(args[2])

    with app.test_request_context("/"):
        from drims.services.resorts import get_default_resort

        resort = get_default_resort()
        event.listen(db.engine, "before_cursor_execute", record_query)
        try:
            values = get_settings(
                (
                    "content.hero_headline",
                    "content.hero_subtitle",
                    "content.facilities",
                    "contact.whatsapp",
                ),
                resort=resort,
            )
            assert values["content.hero_headline"]
            assert get_setting("content.hero_headline") == values["content.hero_headline"]
        finally:
            event.remove(db.engine, "before_cursor_execute", record_query)
    assert len(statements) == 1


def test_seed_does_not_overwrite_owner_public_content(app):
    with app.app_context():
        resort = Resort.query.one()
        resort.tagline = "Tagline pilihan pemilik"
        setting = Setting.query.filter_by(
            resort_id=resort.id, key="content.hero_headline"
        ).one()
        setting.value_json = "Tajuk pilihan pemilik"
        db.session.commit()

        seed_core_data()
        seed_core_data()
        db.session.expire_all()

        assert Resort.query.one().tagline == "Tagline pilihan pemilik"
        assert Setting.query.filter_by(
            resort_id=resort.id, key="content.hero_headline"
        ).one().value_json == "Tajuk pilihan pemilik"


def test_gallery_is_paginated_and_deduplicates_placeholders(client):
    first = client.get("/galeri")
    second = client.get("/galeri?page=2")
    assert first.status_code == second.status_code == 200
    assert first.data.count(b"data-gallery-item") == 8
    assert second.data.count(b"data-gallery-item") == 5
    assert b"Muat Lagi" in first.data
    assert b"Halaman 2 daripada 2" in second.data


def test_security_headers_cache_policy_and_favicon(client):
    response = client.get("/")
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'self'" in response.headers["Content-Security-Policy"]
    assert "geolocation=()" in response.headers["Permissions-Policy"]

    favicon = client.get("/favicon.ico")
    assert favicon.status_code == 200
    assert favicon.mimetype == "image/svg+xml"

    asset = client.get("/public/css/app.css?v=test")
    assert asset.status_code == 200
    assert asset.headers["Cache-Control"] == "public, max-age=31536000, immutable"


def test_production_rejects_default_or_debug_secret_configuration(tmp_path):
    class UnsafeProduction:
        ENVIRONMENT = "production"
        SECRET_KEY = DEFAULT_SECRET
        DEBUG = False
        SQLALCHEMY_DATABASE_URI = "postgresql+psycopg://unused:unused@127.0.0.1/unused"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        SQLALCHEMY_ENGINE_OPTIONS = {}
        BACKUP_DIRECTORY = str(tmp_path / "backups")

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(UnsafeProduction)

    class DebugProduction(UnsafeProduction):
        SECRET_KEY = "a-secure-random-production-secret-over-32-characters"
        DEBUG = True

    with pytest.raises(RuntimeError, match="Debug"):
        create_app(DebugProduction)

    class SafeProduction(DebugProduction):
        DEBUG = False

    production_app = create_app(SafeProduction)
    assert production_app.config["DEBUG"] is False
    assert production_app.config["SESSION_COOKIE_SECURE"] is True
    assert production_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert production_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    response = production_app.test_client().get("/favicon.ico")
    assert response.status_code == 200
    assert "max-age=31536000" in response.headers["Strict-Transport-Security"]


def test_accessibility_baseline_and_responsive_images(client):
    home = client.get("/").get_data(as_text=True)
    rooms = client.get("/bilik").get_data(as_text=True)
    assert 'class="skip-link"' in home
    assert 'aria-current="page"' in home
    assert 'id="main-content"' in home
    assert "width=\"800\"" in home
    assert "height=\"520\"" in home
    assert 'loading="lazy"' in rooms
    assert 'decoding="async"' in rooms

    css = Path("public/css/app.css").read_text(encoding="utf-8")
    assert ":focus-visible" in css
    assert "min-height: 44px" in css


def test_disabled_customer_routes_have_basic_rate_limiting(app, client):
    app.config["FEATURE_CUSTOMER_ACCOUNTS_ENABLED"] = False
    app.config["RATE_LIMIT_CUSTOMER_LOGIN"] = 2
    assert client.get("/log-masuk").status_code == 200
    assert client.get("/log-masuk").status_code == 200
    assert client.get("/log-masuk").status_code == 429
