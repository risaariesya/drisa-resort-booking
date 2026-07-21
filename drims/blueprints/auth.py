from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from drims.services.auth import (
    authenticate,
    authenticate_customer,
    create_auth_session,
    revoke_auth_session,
    safe_next_url,
)
from drims.services.customer_accounts import CustomerAccountError, register_customer
from drims.services.customer_content import BASE_SITE_SETTING_KEYS, get_customer_content
from drims.services.features import customer_accounts_enabled
from drims.services.rate_limit import rate_limit


auth_bp = Blueprint("auth", __name__)


def _customer_coming_soon():
    content = get_customer_content(BASE_SITE_SETTING_KEYS)
    return render_template("public/coming_soon.html", site=content.site())


def _authenticated_destination():
    if g.current_user.is_staff:
        return url_for("admin.dashboard")
    return url_for("customer.dashboard")


@auth_bp.route("/daftar", methods=["GET", "POST"])
@rate_limit("customer_register", default_limit=20)
def register():
    if not customer_accounts_enabled():
        if request.method == "POST":
            abort(403, "Pendaftaran pelanggan belum dibuka.")
        return _customer_coming_soon()
    if g.current_user:
        return redirect(_authenticated_destination())
    if request.method == "POST":
        try:
            user = register_customer(
                request.form.get("name"),
                request.form.get("phone"),
                request.form.get("pin"),
                request.form.get("pin_confirm"),
            )
        except CustomerAccountError as exc:
            flash(str(exc), "error")
        else:
            create_auth_session(user, remember=False)
            flash("Akaun berjaya dicipta.", "success")
            return redirect(url_for("customer.dashboard"))
    return render_template("auth/register.html")


@auth_bp.route("/log-masuk", methods=["GET", "POST"])
@rate_limit("customer_login", default_limit=20)
def login():
    if not customer_accounts_enabled():
        if request.method == "POST":
            abort(403, "Log masuk pelanggan belum dibuka.")
        return _customer_coming_soon()
    if g.current_user:
        return redirect(_authenticated_destination())
    if request.method == "POST":
        user, error = authenticate_customer(
            request.form.get("phone", ""), request.form.get("pin", "")
        )
        if error:
            flash(error, "error")
            return render_template(
                "auth/login.html", recovery=user.recovery_available if user else False
            ), 401
        create_auth_session(
            user, remember=request.form.get("remember") == "on"
        )
        return redirect(
            safe_next_url(request.form.get("next"), "customer.dashboard")
        )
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


@auth_bp.get("/lupa-pin")
@rate_limit("customer_forgot_pin", default_limit=30)
def forgot_pin():
    if not customer_accounts_enabled():
        return _customer_coming_soon()
    return render_template("auth/forgot_pin.html")
