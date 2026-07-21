from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from drims.services.auth import (
    customer_required,
    synchronize_session_after_pin_change,
)
from drims.services.customer_accounts import (
    CustomerAccountError,
    change_customer_pin,
    dashboard_viewmodel,
    profile_viewmodel,
    update_customer_name,
)
from drims.services.customer_content import (
    BASE_SITE_SETTING_KEYS,
    get_customer_content,
)
from drims.services.features import customer_accounts_enabled
from drims.services.rate_limit import rate_limit


customer_bp = Blueprint("customer", __name__)


@customer_bp.before_request
def require_customer_accounts_feature():
    if not customer_accounts_enabled():
        abort(404)


def _site_viewmodel():
    return get_customer_content(BASE_SITE_SETTING_KEYS).site()


@customer_bp.get("/akaun")
@rate_limit("customer_dashboard", default_limit=120)
@customer_required
def dashboard():
    return render_template(
        "customer/dashboard.html",
        dashboard=dashboard_viewmodel(g.current_user),
        site=_site_viewmodel(),
    )


@customer_bp.route("/akaun/profil", methods=["GET", "POST"])
@rate_limit("customer_profile", default_limit=60)
@customer_required
def profile():
    if request.method == "POST":
        try:
            update_customer_name(g.current_user, request.form.get("name"))
        except CustomerAccountError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "customer/profile.html",
                    profile=profile_viewmodel(g.current_user),
                    site=_site_viewmodel(),
                ),
                400,
            )
        flash("Nama berjaya dikemas kini.", "success")
        return redirect(url_for("customer.profile"))
    return render_template(
        "customer/profile.html",
        profile=profile_viewmodel(g.current_user),
        site=_site_viewmodel(),
    )


@customer_bp.post("/akaun/tukar-pin")
@rate_limit("customer_change_pin", default_limit=20)
@customer_required
def change_pin():
    try:
        change_customer_pin(
            g.current_user,
            request.form.get("current_pin"),
            request.form.get("new_pin"),
            request.form.get("new_pin_confirmation"),
        )
    except CustomerAccountError as exc:
        flash(str(exc), "error")
        return (
            render_template(
                "customer/profile.html",
                profile=profile_viewmodel(g.current_user),
                site=_site_viewmodel(),
            ),
            400,
        )
    synchronize_session_after_pin_change(g.current_user)
    flash("PIN berjaya ditukar.", "success")
    return redirect(url_for("customer.profile"))
