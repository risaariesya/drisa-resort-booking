import uuid

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from drims.extensions import db
from drims.models import Role, User, UserRole
from drims.models.mixins import utcnow
from drims.services.audit import audit
from drims.services.auth import (
    authenticate,
    create_auth_session,
    hash_pin,
    normalize_phone,
    revoke_auth_session,
    safe_next_url,
    valid_phone,
    valid_pin,
)
from drims.services.email import email_is_configured, send_email
from drims.services.customer_content import BASE_SITE_SETTING_KEYS, get_customer_content
from drims.services.features import customer_booking_enabled
from drims.services.rate_limit import rate_limit


auth_bp = Blueprint("auth", __name__)


def _reset_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="drims-pin-reset-v2")


def _customer_coming_soon():
    content = get_customer_content(BASE_SITE_SETTING_KEYS)
    return render_template("public/coming_soon.html", site=content.site())


@auth_bp.route("/register", methods=["GET", "POST"])
@rate_limit("customer_register", default_limit=20)
def register():
    if not customer_booking_enabled():
        if request.method == "POST":
            abort(403, "Pendaftaran pelanggan belum dibuka.")
        return _customer_coming_soon()
    if g.current_user:
        return redirect(url_for("public.home"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "")
        email = request.form.get("email", "").strip().lower() or None
        pin = request.form.get("pin", "")
        pin_confirm = request.form.get("pin_confirm", "")

        error = None
        if len(name) < 2:
            error = "Nama penuh diperlukan."
        elif not valid_phone(phone):
            error = "Nombor telefon Malaysia tidak sah."
        elif not valid_pin(pin):
            error = "PIN mesti mengandungi 4 hingga 12 digit."
        elif pin != pin_confirm:
            error = "Pengesahan PIN tidak sepadan."
        elif User.query.filter_by(phone=normalize_phone(phone)).first():
            error = "Nombor telefon ini telah didaftarkan."
        elif email and User.query.filter(db.func.lower(User.email) == email).first():
            error = "E-mel ini telah digunakan."

        if error:
            flash(error, "error")
        else:
            role = Role.query.filter_by(code="CUSTOMER").one()
            user = User(
                name=name,
                phone=normalize_phone(phone),
                email=email,
                pin_hash=hash_pin(pin),
            )
            db.session.add(user)
            db.session.flush()
            db.session.add(UserRole(user=user, role=role))
            audit("auth.register", actor=user, entity_type="user", entity_id=user.id)
            db.session.commit()
            create_auth_session(user)
            flash("Akaun berjaya dicipta.", "success")
            return redirect(url_for("public.booking_form"))
    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
@rate_limit("customer_login", default_limit=20)
def login():
    if not customer_booking_enabled():
        if request.method == "POST":
            abort(403, "Log masuk pelanggan belum dibuka.")
        return _customer_coming_soon()
    if g.current_user:
        return redirect(url_for("public.home"))
    if request.method == "POST":
        user, error = authenticate(
            request.form.get("phone", ""), request.form.get("pin", "")
        )
        if error:
            flash(error, "error")
            return render_template(
                "auth/login.html", recovery=user.recovery_available if user else False
            ), 401
        create_auth_session(user)
        return redirect(safe_next_url(request.form.get("next"), "public.home"))
    return render_template("auth/login.html", recovery=False)


@auth_bp.route("/admin/login", methods=["GET", "POST"])
@rate_limit("staff_login", default_limit=20)
def admin_login():
    if g.current_user and g.current_user.is_staff:
        return redirect(url_for("admin.dashboard"))
    if request.method == "POST":
        user, error = authenticate(
            request.form.get("phone", ""), request.form.get("pin", "")
        )
        if not error and not user.is_staff:
            error = "Akaun ini tidak mempunyai akses staf."
        if error:
            flash(error, "error")
            return render_template("auth/admin_login.html"), 401
        create_auth_session(user)
        return redirect(safe_next_url(request.form.get("next"), "admin.dashboard"))
    return render_template("auth/admin_login.html")


@auth_bp.post("/logout")
def logout():
    revoke_auth_session()
    return redirect(url_for("public.home"))


@auth_bp.route("/lupa-pin", methods=["GET", "POST"])
def forgot_pin():
    if request.method == "POST":
        user = User.query.filter_by(
            phone=normalize_phone(request.form.get("phone", ""))
        ).first()
        if user:
            delivery_method = "MANUAL_OWNER"
            if email_is_configured() and user.email:
                token = _reset_serializer().dumps(
                    {"user_id": str(user.id), "pin_changed_at": user.pin_changed_at.isoformat()}
                )
                reset_url = url_for("auth.reset_pin", token=token, _external=True)
                try:
                    send_email(
                        user.email,
                        "Reset PIN DRIMS",
                        "Gunakan pautan ini dalam masa 30 minit:\n{}".format(reset_url),
                    )
                    delivery_method = "EMAIL"
                except Exception:
                    delivery_method = "MANUAL_OWNER"
            audit(
                "auth.pin_reset_requested",
                actor=user,
                entity_type="user",
                entity_id=user.id,
                details={"delivery_method": delivery_method},
            )
            db.session.commit()
        flash(
            "Permintaan diterima. Jika e-mel tersedia, pautan reset akan dihantar. "
            "Jika tidak, pihak resort akan membantu reset secara manual.",
            "success",
        )
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_pin.html")


@auth_bp.route("/reset-pin/<token>", methods=["GET", "POST"])
def reset_pin(token):
    try:
        payload = _reset_serializer().loads(token, max_age=1800)
        user = db.session.get(User, uuid.UUID(payload["user_id"]))
        valid = user and payload["pin_changed_at"] == user.pin_changed_at.isoformat()
    except (BadSignature, SignatureExpired, KeyError, ValueError):
        valid = False
        user = None
    if not valid:
        flash("Pautan reset tidak sah atau telah tamat.", "error")
        return redirect(url_for("auth.forgot_pin"))
    if request.method == "POST":
        pin = request.form.get("pin", "")
        if not valid_pin(pin) or pin != request.form.get("pin_confirm", ""):
            flash("PIN mesti 4–12 digit dan pengesahan mesti sepadan.", "error")
        else:
            user.pin_hash = hash_pin(pin)
            user.failed_login_attempts = 0
            user.locked_until = None
            user.recovery_available = False
            user.pin_changed_at = utcnow()
            audit(
                "auth.pin_reset_email_completed",
                actor=user,
                entity_type="user",
                entity_id=user.id,
            )
            db.session.commit()
            flash("PIN berjaya ditukar. Sila login.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/reset_pin.html")
