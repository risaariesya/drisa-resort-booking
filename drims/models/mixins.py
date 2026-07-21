import uuid
from datetime import datetime, timezone

from drims.extensions import db
from sqlalchemy.orm import declared_attr


def utcnow():
    return datetime.now(timezone.utc)


class UUIDPrimaryKeyMixin:
    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SoftDeleteMixin:
    deleted_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)

    @declared_attr
    def deleted_by_id(cls):
        return db.Column(
            db.Uuid(as_uuid=True),
            db.ForeignKey(
                "users.id",
                use_alter=True,
                ondelete="SET NULL",
                name="fk_{}_deleted_by_id_users".format(cls.__tablename__),
            ),
            nullable=True,
        )
