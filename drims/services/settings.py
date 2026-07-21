import base64
import hashlib
import json

from cryptography.fernet import Fernet
from flask import current_app

from drims.extensions import db
from drims.models import Setting
from drims.services.resorts import get_default_resort


def _fernet():
    digest = hashlib.sha256(current_app.config["SECRET_KEY"].encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _query(key):
    resort = get_default_resort(required=False)
    if resort is None:
        return None
    return Setting.query.filter_by(resort_id=resort.id, key=key).first()


def get_setting(key, default=None):
    setting = _query(key)
    if not setting:
        return default
    value = setting.value_json
    if setting.is_secret:
        try:
            ciphertext = value["ciphertext"]
            raw = _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
            return json.loads(raw)
        except (KeyError, TypeError, ValueError):
            return default
    return value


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
    return setting


def setting_is_configured(key):
    setting = _query(key)
    return bool(setting and setting.value_json not in (None, "", {}))
