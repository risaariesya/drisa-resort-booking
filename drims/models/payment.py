from drims.extensions import db
from drims.models.enums import PAYMENT_STATUSES
from drims.models.mixins import UUIDPrimaryKeyMixin, utcnow


class PaymentTransaction(UUIDPrimaryKeyMixin, db.Model):
    __tablename__ = "payment_transactions"

    booking_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_type = db.Column(db.String(20), nullable=False)
    amount_cents = db.Column(db.BigInteger, nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="MYR")
    method = db.Column(db.String(40), nullable=False, default="MANUAL")
    reference = db.Column(db.String(160))
    notes = db.Column(db.Text)
    provider = db.Column(db.String(40))
    provider_event_id = db.Column(db.String(160), unique=True)
    verified_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    verified_at = db.Column(db.DateTime(timezone=True))
    created_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    booking = db.relationship("Booking", back_populates="payments")

    __table_args__ = (
        db.CheckConstraint(
            "transaction_type IN ('PAYMENT', 'REFUND', 'ADJUSTMENT')",
            name="ck_payment_transactions_valid_type",
        ),
        db.CheckConstraint(
            "amount_cents > 0", name="ck_payment_transactions_positive_amount"
        ),
    )

    @property
    def signed_amount_cents(self):
        return -self.amount_cents if self.transaction_type == "REFUND" else self.amount_cents

    @property
    def received_at(self):
        return self.created_at


class PaymentStatusHistory(UUIDPrimaryKeyMixin, db.Model):
    __tablename__ = "payment_status_history"

    booking_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status = db.Column(db.String(24))
    to_status = db.Column(db.String(24), nullable=False)
    reason = db.Column(db.String(500))
    transaction_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("payment_transactions.id")
    )
    changed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"))
    changed_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    booking = db.relationship("Booking", back_populates="payment_status_history")

    __table_args__ = (
        db.CheckConstraint(
            f"to_status IN {PAYMENT_STATUSES}",
            name="ck_payment_status_history_valid_to",
        ),
    )
