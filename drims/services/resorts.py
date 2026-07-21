from drims.models import Resort


def get_default_resort(required=True):
    resort = Resort.query.filter(
        Resort.is_active.is_(True), Resort.deleted_at.is_(None)
    ).order_by(Resort.created_at).first()
    if required and resort is None:
        raise RuntimeError("Tiada resort aktif. Jalankan arahan `flask seed` dahulu.")
    return resort
