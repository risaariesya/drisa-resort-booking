import secrets
from datetime import date, datetime

from flask import abort, g, request, session

from drims.models.enums import BOOKING_STATUS_LABELS, PAYMENT_STATUS_LABELS
from drims.services.resorts import get_default_resort
from drims.services.auth import load_current_user, session_identity_viewmodel
from drims.services.features import (
    customer_accounts_enabled,
    customer_booking_enabled,
)


ROOM_STATUS_LABELS = {
    "AVAILABLE": "Available",
    "RESERVED": "Reserved",
    "OCCUPIED": "Occupied",
    "CLEANING": "Cleaning",
    "MAINTENANCE": "Maintenance",
}


def register_web_helpers(app):
    @app.before_request
    def prepare_request():
        load_current_user()
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not customer_accounts_enabled() and request.endpoint in {
                "auth.login",
                "auth.register",
            }:
                abort(403, "Fungsi akaun pelanggan belum dibuka.")
            if not customer_booking_enabled() and request.endpoint in {
                "public.booking_form",
                "public.availability_api",
            }:
                abort(403, "Tempahan dalam talian belum dibuka.")
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            supplied = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
            if not supplied or not secrets.compare_digest(
                supplied, session["csrf_token"]
            ):
                abort(400, "Token keselamatan borang tidak sah. Muat semula halaman.")

    @app.context_processor
    def inject_globals():
        resort = get_default_resort(required=False)
        return {
            # ORM users are exposed only to the staff blueprint. Public and
            # customer templates receive the immutable session ViewModel.
            "current_user": g.current_user if request.blueprint == "admin" else None,
            "session_identity": session_identity_viewmodel(g.current_user),
            "csrf_token": session.get("csrf_token"),
            "booking_status_labels": BOOKING_STATUS_LABELS,
            "payment_status_labels": PAYMENT_STATUS_LABELS,
            "room_status_labels": ROOM_STATUS_LABELS,
            "resort_name": resort.name if resort else "D'Risa Impiana Resort",
            "resort_tagline": resort.tagline if resort else "",
            "asset_version": app.config["STATIC_ASSET_VERSION"],
            "today": date.today(),
        }

    @app.template_filter("money")
    def money_filter(cents):
        return "RM {:,.2f}".format((cents or 0) / 100)

    @app.template_filter("date_ms")
    def date_ms_filter(value):
        if not value:
            return "—"
        if isinstance(value, str):
            return value
        return value.strftime("%d/%m/%Y")

    @app.template_filter("datetime_ms")
    def datetime_ms_filter(value):
        if not value:
            return "—"
        return value.strftime("%d/%m/%Y %H:%M")
