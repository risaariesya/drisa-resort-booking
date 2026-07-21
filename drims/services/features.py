from flask import current_app


def customer_booking_enabled():
    """Return the single server-side gate for all pre-PHASE 3B customer flows."""
    return bool(current_app.config.get("FEATURE_CUSTOMER_BOOKING_ENABLED", False))
