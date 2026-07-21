import json

from flask import has_request_context, request

from drims.extensions import db
from drims.models import AuditLog
from drims.services.resorts import get_default_resort


def _json_safe(value):
    if value is None:
        return None
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def audit(
    action,
    actor=None,
    entity_type=None,
    entity_id=None,
    details=None,
    before=None,
    after=None,
    correlation_id=None,
):
    resort = get_default_resort()
    record = AuditLog(
        resort_id=resort.id,
        actor_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type or "system",
        entity_id=str(entity_id) if entity_id is not None else None,
        before_json=_json_safe(before),
        after_json=_json_safe(after),
        details_json=_json_safe(details or {}),
        correlation_id=correlation_id,
        ip_address=(
            request.headers.get("X-Forwarded-For", request.remote_addr)
            if has_request_context()
            else None
        ),
        user_agent=(request.user_agent.string[:500] if has_request_context() else None),
    )
    db.session.add(record)
    return record
