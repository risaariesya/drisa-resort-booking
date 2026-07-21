from drims.extensions import db
from sqlalchemy.dialects.postgresql import JSONB
from drims.models.mixins import (
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class Resort(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "resorts"

    code = db.Column(db.String(32), nullable=False)
    name = db.Column(db.String(160), nullable=False)
    tagline = db.Column(db.String(255), nullable=True)
    timezone = db.Column(db.String(64), nullable=False, default="Asia/Kuala_Lumpur")
    currency = db.Column(db.String(3), nullable=False, default="MYR")
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (
        db.Index(
            "uq_resorts_code_active",
            "code",
            unique=True,
            postgresql_where=db.text("deleted_at IS NULL"),
        ),
    )


class Setting(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "settings"

    resort_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("resorts.id", ondelete="CASCADE"), nullable=False
    )
    section = db.Column(db.String(40), nullable=False)
    key = db.Column(db.String(120), nullable=False)
    value_json = db.Column(JSONB, nullable=False)
    value_type = db.Column(db.String(24), nullable=False, default="string")
    is_secret = db.Column(db.Boolean, nullable=False, default=False)
    updated_by_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    resort = db.relationship("Resort")

    __table_args__ = (
        db.UniqueConstraint("resort_id", "key", name="uq_settings_resort_key"),
        db.Index("ix_settings_resort_section", "resort_id", "section"),
    )
