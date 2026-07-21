from flask import g, has_request_context

from drims.models import Resort


def get_default_resort(required=True):
    if has_request_context() and hasattr(g, "_drims_default_resort"):
        resort = g._drims_default_resort
        if required and resort is None:
            raise RuntimeError("Tiada resort aktif. Jalankan arahan `flask seed` dahulu.")
        return resort
    resort = Resort.query.filter(
        Resort.is_active.is_(True), Resort.deleted_at.is_(None)
    ).order_by(Resort.created_at).first()
    if has_request_context():
        g._drims_default_resort = resort
    if required and resort is None:
        raise RuntimeError("Tiada resort aktif. Jalankan arahan `flask seed` dahulu.")
    return resort
