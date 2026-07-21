import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import urlparse

from flask import abort, current_app, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from drims.extensions import db
from drims.models import User
from drims.models.mixins import utcnow
from drims.services.audit import audit


RECEPTION_PERMISSIONS = (
    "booking.view",
    "booking.manage",
    "payment.record",
    "payment.verify",
    "checkin.manage",
    "checkout.manage",
    "cleaning.manage",
    "room.status.manage",
    "customer.booking_data.view",
)


@dataclass(frozen=True)
class SessionIdentityViewModel:
    name: str
    is_staff: bool
    is_customer: bool


def session_identity_viewmodel(user):
    if user is None:
        return None
    is_staff = user.is_staff
    return SessionIdentityViewModel(
        name=user.name,
        is_staff=is_staff,
        is_customer=not is_staff and "CUSTOMER" in user.role_codes,
    )


def normalize_phone(value):
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("0"):
        digits = "60" + digits[1:]
    elif not digits.startswith("60"):
        digits = "60" + digits
    return digits


def valid_phone(value):
    return bool(re.fullmatch(r"60\d{8,11}", normalize_phone(value)))


def valid_pin(pin):
    return bool(re.fullmatch(r"\d{4,12}", pin or ""))


def hash_pin(pin):
    return generate_password_hash(pin, method="pbkdf2:sha256:1000000")


def verify_pin(pin_hash, pin):
    return check_password_hash(pin_hash, pin)


def _session_timeout_seconds(user, remember):
    if user.is_staff:
        return int(current_app.config.get("AUTH_SESSION_DAYS", 30) * 86400)
    if remember:
        return int(current_app.config.get("CUSTOMER_REMEMBER_DAYS", 30) * 86400)
    return int(current_app.config.get("CUSTOMER_SESSION_TIMEOUT_MINUTES", 120) * 60)


def create_auth_session(user, remember=False):
    now = utcnow()
    remember = bool(remember and not user.is_staff)
    session.clear()
    session["user_id"] = str(user.id)
    session["authenticated_at"] = now.isoformat()
    session["last_activity_at"] = now.isoformat()
    session["session_timeout_seconds"] = _session_timeout_seconds(user, remember)
    session["remember_login"] = remember
    session["pin_changed_at"] = user.pin_changed_at.isoformat()
    # Staff behaviour remains compatible with Phase 2. Customer sessions only
    # receive a persistent cookie after explicitly selecting "Ingat saya".
    session.permanent = user.is_staff or remember
    audit("auth.login", actor=user, entity_type="user", entity_id=user.id)
    db.session.commit()


def synchronize_session_after_pin_change(user):
    session["pin_changed_at"] = user.pin_changed_at.isoformat()
    session["last_activity_at"] = utcnow().isoformat()


def revoke_auth_session(_raw_token=None):
    user = getattr(g, "current_user", None)
    if user:
        audit("auth.logout", actor=user, entity_type="user", entity_id=user.id)
    session.clear()
    if user:
        db.session.commit()


def authenticate(phone, pin, user_predicate=None):
    user = User.query.filter(
        User.phone == normalize_phone(phone), User.deleted_at.is_(None)
    ).first()
    if (
        not user
        or not user.is_active
        or (user_predicate is not None and not user_predicate(user))
    ):
        return None, "Nombor telefon atau PIN tidak tepat."

    now = utcnow()
    if user.locked_until and user.locked_until > now:
        user.recovery_available = True
        db.session.commit()
        seconds = max(int((user.locked_until - now).total_seconds()), 1)
        return user, "Akaun dikunci sementara. Cuba semula dalam {} saat.".format(
            seconds
        )

    if not verify_pin(user.pin_hash, pin):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= 5:
            user.recovery_available = True
        if user.failed_login_attempts % 5 == 0:
            user.locked_until = now + timedelta(minutes=1)
        audit(
            "auth.login_failed",
            actor=user,
            entity_type="user",
            entity_id=user.id,
            details={"attempts": user.failed_login_attempts},
        )
        db.session.commit()
        message = "Nombor telefon atau PIN tidak tepat."
        if user.failed_login_attempts % 5 == 0:
            message += " Akaun dikunci selama 1 minit."
        return user, message

    user.failed_login_attempts = 0
    user.locked_until = None
    user.recovery_available = False
    db.session.commit()
    return user, None


def authenticate_customer(phone, pin):
    return authenticate(
        phone,
        pin,
        user_predicate=lambda user: not user.is_staff
        and "CUSTOMER" in user.role_codes,
    )


def load_current_user():
    g.current_user = None
    value = session.get("user_id")
    if not value:
        return
    try:
        last_activity = datetime.fromisoformat(
            session.get("last_activity_at") or session["authenticated_at"]
        )
        timeout_seconds = int(
            session.get(
                "session_timeout_seconds",
                current_app.config.get("CUSTOMER_SESSION_TIMEOUT_MINUTES", 120)
                * 60,
            )
        )
    except (KeyError, TypeError, ValueError):
        session.clear()
        return
    now = utcnow()
    if last_activity.tzinfo is None:
        last_activity = last_activity.replace(tzinfo=now.tzinfo)
    if timeout_seconds < 1 or now - last_activity > timedelta(seconds=timeout_seconds):
        session.clear()
        return
    try:
        user_id = uuid.UUID(value)
    except (TypeError, ValueError):
        session.clear()
        return
    user = db.session.get(User, user_id)
    pin_version = session.get("pin_changed_at")
    if (
        user
        and user.is_active
        and user.deleted_at is None
        and (not pin_version or pin_version == user.pin_changed_at.isoformat())
    ):
        g.current_user = user
        session["last_activity_at"] = now.isoformat()
        session.setdefault("pin_changed_at", user.pin_changed_at.isoformat())
    else:
        session.clear()


def safe_next_url(value, default_endpoint):
    if value:
        parsed = urlparse(value)
        if not parsed.netloc and parsed.path.startswith("/"):
            return value
    return url_for(default_endpoint)


def _role_required(predicate, login_endpoint="auth.admin_login"):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.current_user:
                return redirect(url_for(login_endpoint, next=request.full_path))
            if not predicate(g.current_user):
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


login_required = _role_required(lambda user: True, "auth.login")
customer_required = _role_required(
    lambda user: not user.is_staff and "CUSTOMER" in user.role_codes,
    "auth.login",
)
staff_required = _role_required(lambda user: user.is_staff)
owner_required = _role_required(lambda user: user.is_owner)
admin_required = owner_required  # Compatibility: no separate Admin role in Phase 2.


def permission_required(permission):
    return _role_required(lambda user: user.has_permission(permission))
