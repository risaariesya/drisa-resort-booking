from datetime import date, timedelta
from pathlib import Path

import pytest
from flask import template_rendered

from drims.extensions import db
from drims.models import Booking, BookingItem, Resort, Room, User
from drims.models.mixins import utcnow
from drims.services.auth import verify_pin
from drims.services.customer_accounts import (
    CustomerAccountError,
    CustomerDashboardViewModel,
    CustomerProfileViewModel,
    UpcomingBookingViewModel,
    dashboard_viewmodel,
    profile_viewmodel,
    register_customer,
)


def _create_customer(app, phone="0123456789", pin="2468", name="Nur Aisyah"):
    with app.app_context():
        user = register_customer(name, phone, pin, pin)
        return user.id


def _login(client, csrf, phone="0123456789", pin="2468", remember=False):
    token = csrf(client.get("/log-masuk"))
    data = {"_csrf": token, "phone": phone, "pin": pin}
    if remember:
        data["remember"] = "on"
    return client.post("/log-masuk", data=data, follow_redirects=False)


def test_customer_registration_uses_canonical_route_and_hashes_pin(app, client, csrf):
    assert client.get("/login").status_code == 404
    assert client.get("/register").status_code == 404

    token = csrf(client.get("/daftar"))
    response = client.post(
        "/daftar",
        data={
            "_csrf": token,
            "name": "Nur Aisyah",
            "phone": "019-555 6789",
            "pin": "2468",
            "pin_confirm": "2468",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.location.endswith("/akaun")

    with app.app_context():
        user = User.query.filter_by(phone="60195556789").one()
        assert user.name == "Nur Aisyah"
        assert user.email is None
        assert user.pin_hash != "2468"
        assert verify_pin(user.pin_hash, "2468")
        assert user.role_codes == {"CUSTOMER"}


def test_registration_server_validation_and_unique_phone(app, client, csrf):
    token = csrf(client.get("/daftar"))
    invalid_cases = (
        {"name": "", "phone": "0195556789", "pin": "2468", "pin_confirm": "2468"},
        {"name": "Aisyah", "phone": "+14155552671", "pin": "2468", "pin_confirm": "2468"},
        {"name": "Aisyah", "phone": "0195556789", "pin": "0000", "pin_confirm": "0000"},
        {"name": "Aisyah", "phone": "0195556789", "pin": "1111", "pin_confirm": "1111"},
        {"name": "Aisyah", "phone": "0195556789", "pin": "1234", "pin_confirm": "1234"},
        {"name": "Aisyah", "phone": "0195556789", "pin": "6789", "pin_confirm": "6789"},
        {"name": "Aisyah", "phone": "0195556789", "pin": "246", "pin_confirm": "246"},
        {"name": "Aisyah", "phone": "0195556789", "pin": "2468", "pin_confirm": "1357"},
    )
    for data in invalid_cases:
        response = client.post("/daftar", data={"_csrf": token, **data})
        assert response.status_code == 200

    with app.app_context():
        assert User.query.filter_by(phone="60195556789").count() == 0
        register_customer("Aisyah", "0195556789", "2468", "2468")
        with pytest.raises(CustomerAccountError, match="telah didaftarkan"):
            register_customer("Nama Lain", "0195556789", "2468", "2468")


def test_login_phone_pin_session_and_logout(app, client, csrf):
    _create_customer(app)
    response = _login(client, csrf)
    assert response.status_code == 302
    assert response.location.endswith("/akaun")

    dashboard = client.get("/akaun")
    assert dashboard.status_code == 200
    assert b"Nur Aisyah" in dashboard.data
    assert b"+60123456789" in dashboard.data

    token = csrf(dashboard)
    logout = client.post("/logout", data={"_csrf": token}, follow_redirects=False)
    assert logout.status_code == 302
    assert client.get("/akaun").status_code == 302


def test_staff_cannot_login_or_access_customer_flow(app, admin_client, csrf):
    customer_login_client = app.test_client()
    response = _login(
        customer_login_client, csrf, phone="0194241064", pin="123456"
    )
    assert response.status_code == 401
    with app.app_context():
        owner = User.query.filter_by(phone="60194241064").one()
        assert owner.failed_login_attempts == 0
    assert admin_client.get("/akaun").status_code == 403


def test_wrong_pin_locks_after_five_attempts_and_shows_forgot_pin(app, client, csrf):
    user_id = _create_customer(app)
    token = csrf(client.get("/log-masuk"))
    response = None
    for _ in range(5):
        response = client.post(
            "/log-masuk",
            data={"_csrf": token, "phone": "0123456789", "pin": "9876"},
        )
        assert response.status_code == 401
    assert b"Lupa PIN" in response.data
    assert b"dikunci selama 1 minit" in response.data

    locked = client.post(
        "/log-masuk",
        data={"_csrf": token, "phone": "0123456789", "pin": "2468"},
    )
    assert locked.status_code == 401
    assert b"Lupa PIN" in locked.data

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.failed_login_attempts == 5
        assert user.recovery_available is True
        user.locked_until = utcnow() - timedelta(seconds=1)
        db.session.commit()

    assert _login(client, csrf).status_code == 302
    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.failed_login_attempts == 0
        assert user.locked_until is None


def test_forgot_pin_is_information_only_without_email_or_token_route(client):
    page = client.get("/lupa-pin")
    assert page.status_code == 200
    assert b"Sila hubungi pihak resort untuk reset PIN." in page.data
    assert b"email" not in page.data.lower()
    with client.session_transaction() as state:
        token = state["csrf_token"]
    assert client.post("/lupa-pin", data={"_csrf": token}).status_code == 405
    assert client.get("/reset-pin/sebarang-token").status_code == 404


def test_session_timeout_and_remember_login(app, client, csrf):
    _create_customer(app)
    assert _login(client, csrf).status_code == 302
    with client.session_transaction() as state:
        assert state.permanent is False
        assert state["session_timeout_seconds"] == 120 * 60
        state["last_activity_at"] = (utcnow() - timedelta(hours=3)).isoformat()
    assert client.get("/akaun").status_code == 302

    assert _login(client, csrf, remember=True).status_code == 302
    with client.session_transaction() as state:
        assert state.permanent is True
        assert state["session_timeout_seconds"] == 30 * 86400


def test_unauthorized_access_and_csrf_are_enforced(client):
    for path in ("/akaun", "/akaun/profil"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/log-masuk" in response.location
    assert client.post("/akaun/profil", data={"name": "Nama"}).status_code == 400
    assert client.post(
        "/daftar",
        data={"name": "Nama", "phone": "0195556789", "pin": "2468"},
    ).status_code == 400


def test_customer_can_change_name_but_not_phone(app, client, csrf):
    user_id = _create_customer(app)
    assert _login(client, csrf).status_code == 302
    token = csrf(client.get("/akaun/profil"))
    response = client.post(
        "/akaun/profil",
        data={"_csrf": token, "name": "Nur Aisyah Baharu", "phone": "0111111111"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.name == "Nur Aisyah Baharu"
        assert user.phone == "60123456789"


def test_change_pin_flow_and_other_session_invalidation(app, client, csrf):
    user_id = _create_customer(app)
    other_client = app.test_client()
    assert _login(client, csrf).status_code == 302
    assert _login(other_client, csrf).status_code == 302

    token = csrf(client.get("/akaun/profil"))
    wrong = client.post(
        "/akaun/tukar-pin",
        data={
            "_csrf": token,
            "current_pin": "9999",
            "new_pin": "1357",
            "new_pin_confirmation": "1357",
        },
    )
    assert wrong.status_code == 400

    changed = client.post(
        "/akaun/tukar-pin",
        data={
            "_csrf": token,
            "current_pin": "2468",
            "new_pin": "1357",
            "new_pin_confirmation": "1357",
        },
        follow_redirects=False,
    )
    assert changed.status_code == 302
    assert changed.location.endswith("/akaun/profil")
    assert client.get("/akaun").status_code == 200
    assert other_client.get("/akaun").status_code == 302

    with app.app_context():
        user = db.session.get(User, user_id)
        assert verify_pin(user.pin_hash, "1357")
        assert not verify_pin(user.pin_hash, "2468")

    fresh_client = app.test_client()
    assert _login(fresh_client, csrf, pin="2468").status_code == 401
    assert _login(fresh_client, csrf, pin="1357").status_code == 302


def _add_booking(customer_id, reference, start, status="PENDING"):
    resort = Resort.query.one()
    room = Room.query.filter_by(code="RISA-1").one()
    booking = Booking(
        resort_id=resort.id,
        reference=reference,
        customer_id=customer_id,
        customer_name_snapshot="Snapshot Pelanggan",
        customer_phone_snapshot="60123456789",
        checkin_date=start,
        checkout_date=start + timedelta(days=2),
        adults=2,
        children=0,
        status=status,
        payment_status="PENDING",
        payment_option="DEPOSIT",
        deposit_percent_snapshot=30,
        policy_snapshot="Polisi ujian",
        currency="MYR",
        total_cents=30000,
        source="WEBSITE",
    )
    booking.items.append(
        BookingItem(
            room_id=room.id,
            room_name_snapshot=room.name,
            nightly_rate_cents=15000,
            checkin_date=start,
            checkout_date=start + timedelta(days=2),
            nights=2,
            subtotal_cents=30000,
        )
    )
    db.session.add(booking)


def test_dashboard_uses_viewmodels_and_only_own_upcoming_bookings(app, client, csrf):
    customer_id = _create_customer(app)
    other_id = _create_customer(
        app, phone="0112223344", pin="2468", name="Pelanggan Lain"
    )
    with app.app_context():
        _add_booking(customer_id, "UPCOMING-OWN", date.today() + timedelta(days=7))
        _add_booking(
            customer_id,
            "HISTORY-OWN",
            date.today() - timedelta(days=7),
            status="CHECKED_OUT",
        )
        _add_booking(other_id, "UPCOMING-OTHER", date.today() + timedelta(days=8))
        db.session.commit()

        user = db.session.get(User, customer_id)
        dashboard = dashboard_viewmodel(user)
        profile = profile_viewmodel(user)
        assert isinstance(dashboard, CustomerDashboardViewModel)
        assert isinstance(profile, CustomerProfileViewModel)
        assert all(
            isinstance(item, UpcomingBookingViewModel)
            for item in dashboard.upcoming_bookings
        )
        assert [item.reference for item in dashboard.upcoming_bookings] == [
            "UPCOMING-OWN"
        ]

    assert _login(client, csrf).status_code == 302
    rendered_contexts = []

    def record_template(sender, template, context, **extra):
        rendered_contexts.append(context)

    template_rendered.connect(record_template, app)
    try:
        page = client.get("/akaun")
    finally:
        template_rendered.disconnect(record_template, app)
    assert page.status_code == 200
    assert b"UPCOMING-OWN" in page.data
    assert b"HISTORY-OWN" not in page.data
    assert b"UPCOMING-OTHER" not in page.data
    assert b"Hubungi WhatsApp" in page.data
    assert b"Lihat Bilik" in page.data
    assert rendered_contexts
    assert rendered_contexts[-1]["current_user"] is None
    assert isinstance(
        rendered_contexts[-1]["dashboard"], CustomerDashboardViewModel
    )

    for template in (
        Path("drims/templates/customer/dashboard.html"),
        Path("drims/templates/customer/profile.html"),
    ):
        source = template.read_text(encoding="utf-8")
        assert "current_user" not in source


def test_dashboard_empty_state_and_booking_routes_remain_disabled(app, client, csrf):
    _create_customer(app)
    assert _login(client, csrf).status_code == 302
    dashboard = client.get("/akaun")
    assert b"Tiada tempahan lagi." in dashboard.data
    assert client.get("/tempahan").status_code == 200
    assert client.get("/api/availability").status_code == 404
