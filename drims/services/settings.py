import base64
import hashlib
import json

from cryptography.fernet import Fernet
from flask import current_app, g, has_request_context

from drims.extensions import db
from drims.models import Setting
from drims.services.resorts import get_default_resort


def _fernet():
    digest = hashlib.sha256(current_app.config["SECRET_KEY"].encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _decode_setting(setting, default=None):
    value = setting.value_json
    if not setting.is_secret:
        return value
    try:
        ciphertext = value["ciphertext"]
        raw = _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
        return json.loads(raw)
    except (KeyError, TypeError, ValueError):
        return default


def get_settings(keys, resort=None):
    """Load a set of keys in one query and reuse them for the current request."""
    keys = tuple(dict.fromkeys(keys))
    resort = resort or get_default_resort(required=False)
    if resort is None or not keys:
        return {key: None for key in keys}

    if has_request_context():
        all_caches = getattr(g, "_drims_settings_cache", None)
        if all_caches is None:
            all_caches = {}
            g._drims_settings_cache = all_caches
        cache = all_caches.setdefault(str(resort.id), {"loaded": set(), "values": {}})
        missing = [key for key in keys if key not in cache["loaded"]]
    else:
        cache = {"loaded": set(), "values": {}}
        missing = list(keys)

    if missing:
        records = Setting.query.filter(
            Setting.resort_id == resort.id, Setting.key.in_(missing)
        ).all()
        found = {record.key: _decode_setting(record) for record in records}
        for key in missing:
            cache["values"][key] = found.get(key)
            cache["loaded"].add(key)
    return {key: cache["values"].get(key) for key in keys}


def get_setting(key, default=None):
    value = get_settings((key,)).get(key)
    return default if value is None else value


def set_setting(
    section,
    key,
    value,
    value_type="string",
    is_secret=False,
    description=None,
    actor=None,
):
    del description  # Descriptions belong to future settings metadata, not core data.
    resort = get_default_resort()
    setting = Setting.query.filter_by(resort_id=resort.id, key=key).first()
    if not setting:
        setting = Setting(resort_id=resort.id, section=section, key=key, value_json={})
        db.session.add(setting)
    setting.section = section
    setting.value_type = value_type
    setting.is_secret = is_secret
    setting.updated_by_id = actor.id if actor else None
    if is_secret:
        serialized = json.dumps(value, ensure_ascii=False)
        ciphertext = _fernet().encrypt(serialized.encode("utf-8")).decode("ascii")
        setting.value_json = {"ciphertext": ciphertext}
    else:
        setting.value_json = value
    if has_request_context() and hasattr(g, "_drims_settings_cache"):
        cache = g._drims_settings_cache.get(str(resort.id))
        if cache:
            cache["values"][key] = value
            cache["loaded"].add(key)
    return setting


def setting_is_configured(key):
    return get_setting(key) not in (None, "", {})
