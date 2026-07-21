from sqlalchemy.dialects.postgresql import JSONB

from drims.extensions import db
from drims.models.mixins import UUIDPrimaryKeyMixin, utcnow


class AuditLog(UUIDPrimaryKeyMixin, db.Model):
    __tablename__ = "audit_logs"

    resort_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("resorts.id"), nullable=False, index=True
    )
    actor_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"), index=True)
    action = db.Column(db.String(120), nullable=False, index=True)
    entity_type = db.Column(db.String(80), nullable=False, index=True)
    entity_id = db.Column(db.String(80))
    before_json = db.Column(JSONB)
    after_json = db.Column(JSONB)
    details_json = db.Column(JSONB)
    correlation_id = db.Column(db.Uuid(as_uuid=True), index=True)
    ip_address = db.Column(db.String(64))
    user_agent = db.Column(db.String(500))
    occurred_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    @property
    def created_at(self):
        return self.occurred_at
