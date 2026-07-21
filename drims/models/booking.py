from sqlalchemy.dialects.postgresql import ExcludeConstraint

from drims.extensions import db
from drims.models.enums import (
    ALLOCATION_STATUSES,
    BOOKING_STATUSES,
    PAYMENT_STATUSES,
)
from drims.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class Booking(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "bookings"

    resort_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("resorts.id"), nullable=False, index=True
    )
    reference = db.Column(db.String(24), nullable=False)
    customer_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("users.id"), nullable=True, index=True
    )
    customer_name_snapshot = db.Column(db.String(160), nullable=False)
    customer_phone_snapshot = db.Column(db.String(32), nullable=False, index=True)
    customer_email_snapshot = db.Column(db.String(255))
    checkin_date = db.Column(db.Date, nullable=False, index=True)
    checkout_date = db.Column(db.Date, nullable=False, index=True)
    adults = db.Column(db.SmallInteger, nullable=False)
    children = db.Column(db.SmallInteger, nullable=False, default=0)
    status = db.Column(db.String(24), nullable=False, default="PENDING", index=True)
    payment_status = db.Column(
        db.String(24), nullable=False, default="PENDING", index=True
    )
    payment_option = db.Column(db.String(20), nullable=False, default="DEPOSIT")
    deposit_percent_snapshot = db.Column(db.SmallInteger, nullable=False, default=30)
    policy_snapshot = db.Column(db.Text, nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="MYR")
    total_cents = db.Column(db.BigInteger, nullable=False)
    notes = db.Column(db.Text)
    source = db.Column(db.String(30), nullable=False, default="WEBSITE")
    confirmed_at = db.Column(db.DateTime(timezone=True))
    checked_in_at = db.Column(db.DateTime(timezone=True))
    checked_out_at = db.Column(db.DateTime(timezone=True))
    cancelled_at = db.Column(db.DateTime(timezone=True))

    customer = db.relationship("User", foreign_keys=[customer_id])
    items = db.relationship(
        "BookingItem", back_populates="booking", cascade="all, delete-orphan"
    )
    payments = db.relationship(
        "PaymentTransaction", back_populates="booking", cascade="all, delete-orphan"
    )
    status_history = db.relationship(
        "BookingStatusHistory",
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="BookingStatusHistory.changed_at",
    )
    payment_status_history = db.relationship(
        "PaymentStatusHistory",
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="PaymentStatusHistory.changed_at",
    )
    credential = db.relationship(
        "CheckinCredential",
        back_populates="booking",
        uselist=False,
        cascade="all, delete-orphan",
    )
    stays = db.relationship("Stay", back_populates="booking")

    __table_args__ = (
        db.UniqueConstraint("resort_id", "reference", name="uq_bookings_reference"),
        db.CheckConstraint(
            "checkout_date > checkin_date", name="ck_bookings_valid_dates"
        ),
        db.CheckConstraint("adults > 0", name="ck_bookings_positive_adults"),
        db.CheckConstraint(
            "children >= 0", name="ck_bookings_nonnegative_children"
        ),
        db.CheckConstraint(
            f"status IN {BOOKING_STATUSES}", name="ck_bookings_valid_status"
        ),
        db.CheckConstraint(
            f"payment_status IN {PAYMENT_STATUSES}",
            name="ck_bookings_valid_payment_status",
        ),
        db.CheckConstraint(
            "deposit_percent_snapshot BETWEEN 0 AND 100",
            name="ck_bookings_valid_deposit_percent",
        ),
        db.CheckConstraint("total_cents >= 0", name="ck_bookings_nonnegative_total"),
    )

    @property
    def guest_name(self):
        return self.customer_name_snapshot

    @property
    def guest_phone(self):
        return self.customer_phone_snapshot

    @property
    def guest_email(self):
        return self.customer_email_snapshot

    @property
    def paid_cents(self):
        return sum(transaction.signed_amount_cents for transaction in self.payments)

    @property
    def balance_cents(self):
        return max(self.total_cents - self.paid_cents, 0)

    @property
    def deposit_due_cents(self):
        return (self.total_cents * self.deposit_percent_snapshot + 99) // 100


class BookingItem(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "booking_items"

    booking_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id"), nullable=False, index=True
    )
    room_name_snapshot = db.Column(db.String(100), nullable=False)
    nightly_rate_cents = db.Column(db.BigInteger, nullable=False)
    checkin_date = db.Column(db.Date, nullable=False)
    checkout_date = db.Column(db.Date, nullable=False)
    nights = db.Column(db.Integer, nullable=False)
    subtotal_cents = db.Column(db.BigInteger, nullable=False)

    booking = db.relationship("Booking", back_populates="items")
    room = db.relationship("Room")
    allocation = db.relationship(
        "RoomAllocation",
        back_populates="booking_item",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        db.CheckConstraint(
            "checkout_date > checkin_date", name="ck_booking_items_valid_dates"
        ),
        db.CheckConstraint("nights > 0", name="ck_booking_items_positive_nights"),
        db.CheckConstraint(
            "nightly_rate_cents >= 0", name="ck_booking_items_nonnegative_rate"
        ),
        db.CheckConstraint(
            "subtotal_cents >= 0", name="ck_booking_items_nonnegative_subtotal"
        ),
    )


class BookingStatusHistory(UUIDPrimaryKeyMixin, db.Model):
    __tablename__ = "booking_status_history"

    booking_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status = db.Column(db.String(24))
    to_status = db.Column(db.String(24), nullable=False)
    note = db.Column(db.String(500))
    changed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    changed_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    booking = db.relationship("Booking", back_populates="status_history")

    __table_args__ = (
        db.CheckConstraint(
            f"to_status IN {BOOKING_STATUSES}",
            name="ck_booking_status_history_valid_to",
        ),
    )


class RoomAllocation(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "room_allocations"

    booking_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    booking_item_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("booking_items.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id"), nullable=False, index=True
    )
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="ACTIVE", index=True)

    booking = db.relationship("Booking")
    booking_item = db.relationship("BookingItem", back_populates="allocation")
    room = db.relationship("Room")

    __table_args__ = (
        db.CheckConstraint(
            "end_date > start_date", name="ck_room_allocations_valid_dates"
        ),
        db.CheckConstraint(
            f"status IN {ALLOCATION_STATUSES}",
            name="ck_room_allocations_valid_status",
        ),
        ExcludeConstraint(
            ("room_id", "="),
            (db.func.daterange(start_date, end_date, "[)"), "&&"),
            where=db.text("status IN ('ACTIVE', 'CHECKED_IN')"),
            using="gist",
            name="excl_room_allocations_no_overlap",
        ),
    )
