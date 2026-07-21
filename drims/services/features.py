from flask import current_app


def customer_accounts_enabled():
    """Customer identity can be released without enabling public booking."""
    return bool(current_app.config.get("FEATURE_CUSTOMER_ACCOUNTS_ENABLED", True))


def customer_booking_enabled():
    """Public booking stays independently gated until its own phase is approved."""
    return bool(current_app.config.get("FEATURE_CUSTOMER_BOOKING_ENABLED", False))
