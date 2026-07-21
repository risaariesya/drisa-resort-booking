from sqlalchemy.dialects.postgresql import ExcludeConstraint

from drims.extensions import db
from drims.models.enums import CLEANING_STATUSES, ROOM_STATUSES
from drims.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class CheckinCredential(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "checkin_credentials"

    booking_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    code_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    code_hint = db.Column(db.String(8), nullable=False)
    valid_from = db.Column(db.DateTime(timezone=True), nullable=False)
    valid_until = db.Column(db.DateTime(timezone=True), nullable=False)
    failed_attempts = db.Column(db.SmallInteger, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True))
    revoked_at = db.Column(db.DateTime(timezone=True))
    used_at = db.Column(db.DateTime(timezone=True))
    used_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))

    booking = db.relationship("Booking", back_populates="credential")

    __table_args__ = (
        db.CheckConstraint(
            "valid_until > valid_from", name="ck_checkin_credentials_valid_window"
        ),
        db.CheckConstraint(
            "failed_attempts >= 0", name="ck_checkin_credentials_failed_attempts"
        ),
    )


class Stay(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "stays"

    booking_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("bookings.id"), nullable=False, index=True
    )
    booking_item_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("booking_items.id"),
        nullable=False,
        unique=True,
    )
    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id"), nullable=False, index=True
    )
    status = db.Column(db.String(20), nullable=False, default="CHECKED_IN")
    checked_in_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow
    )
    checked_in_by_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("users.id"), nullable=False
    )
    checked_out_at = db.Column(db.DateTime(timezone=True))
    checked_out_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))

    booking = db.relationship("Booking", back_populates="stays")
    booking_item = db.relationship("BookingItem")
    room = db.relationship("Room")
    cleaning_task = db.relationship(
        "CleaningTask", back_populates="stay", uselist=False
    )

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('CHECKED_IN', 'CHECKED_OUT')", name="ck_stays_valid_status"
        ),
    )


class RoomStatusEvent(UUIDPrimaryKeyMixin, db.Model):
    __tablename__ = "room_status_events"

    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id"), nullable=False, index=True
    )
    booking_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("bookings.id"))
    from_status = db.Column(db.String(20))
    to_status = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.String(500))
    changed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    occurred_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    room = db.relationship("Room")
    booking = db.relationship("Booking")

    __table_args__ = (
        db.CheckConstraint(
            f"to_status IN {ROOM_STATUSES}", name="ck_room_status_events_valid_to"
        ),
    )


class CleaningTask(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "cleaning_tasks"

    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id"), nullable=False, index=True
    )
    stay_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("stays.id"), nullable=False, unique=True
    )
    status = db.Column(db.String(20), nullable=False, default="PENDING", index=True)
    duration_mode = db.Column(db.String(10), nullable=False, default="12")
    scheduled_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow
    )
    expected_complete_at = db.Column(db.DateTime(timezone=True))
    completed_at = db.Column(db.DateTime(timezone=True))
    completed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    notes = db.Column(db.Text)

    room = db.relationship("Room")
    stay = db.relationship("Stay", back_populates="cleaning_task")

    __table_args__ = (
        db.CheckConstraint(
            f"status IN {CLEANING_STATUSES}", name="ck_cleaning_tasks_valid_status"
        ),
        db.CheckConstraint(
            "duration_mode IN ('6', '12', '24', '48', 'MANUAL')",
            name="ck_cleaning_tasks_valid_duration",
        ),
    )


class MaintenanceBlock(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "maintenance_blocks"

    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id"), nullable=False, index=True
    )
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="ACTIVE", index=True)
    reason = db.Column(db.String(500), nullable=False)
    created_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    cancelled_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    cancelled_at = db.Column(db.DateTime(timezone=True))

    room = db.relationship("Room")

    __table_args__ = (
        db.CheckConstraint(
            "end_date > start_date", name="ck_maintenance_blocks_valid_dates"
        ),
        db.CheckConstraint(
            "status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')",
            name="ck_maintenance_blocks_valid_status",
        ),
        ExcludeConstraint(
            ("room_id", "="),
            (db.func.daterange(start_date, end_date, "[)"), "&&"),
            where=db.text("status = 'ACTIVE'"),
            using="gist",
            name="excl_maintenance_blocks_no_overlap",
        ),
    )
