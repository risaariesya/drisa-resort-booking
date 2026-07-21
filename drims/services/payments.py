from drims.extensions import db
from drims.models import PaymentStatusHistory, PaymentTransaction
from drims.services.audit import audit
from drims.models.mixins import utcnow
from drims.services.permissions import require_permission


def derive_payment_status(booking):
    transactions = sorted(booking.payments, key=lambda item: item.created_at or utcnow())
    if not transactions:
        return "CANCELLED" if booking.status == "CANCELLED" else "PENDING"
    net = sum(item.signed_amount_cents for item in transactions)
    if transactions[-1].transaction_type == "REFUND":
        return "REFUNDED"
    if net >= booking.total_cents:
        return "FULLY_PAID"
    if net >= booking.deposit_due_cents:
        if net == booking.deposit_due_cents:
            return "DEPOSIT_PAID"
        return "BALANCE_PENDING"
    return "PENDING"


def _sync_payment_status(booking, transaction, actor):
    old_status = booking.payment_status
    new_status = derive_payment_status(booking)
    if old_status != new_status:
        booking.payment_status = new_status
        booking.payment_status_history.append(
            PaymentStatusHistory(
                from_status=old_status,
                to_status=new_status,
                transaction_id=transaction.id,
                reason="Diselaraskan daripada lejar transaksi.",
                changed_by_id=actor.id if actor else None,
            )
        )
    return new_status


def record_transaction(
    booking,
    amount_cents,
    actor,
    transaction_type="PAYMENT",
    method="MANUAL",
    reference=None,
    notes=None,
    verified=True,
):
    require_permission(actor, "payment.record")
    if transaction_type not in {"PAYMENT", "REFUND", "ADJUSTMENT"}:
        raise ValueError("Jenis transaksi tidak sah.")
    try:
        amount_cents = int(amount_cents)
    except (TypeError, ValueError):
        raise ValueError("Jumlah transaksi tidak sah.")
    if amount_cents <= 0:
        raise ValueError("Jumlah transaksi mesti melebihi sifar.")
    if transaction_type == "REFUND" and amount_cents > booking.paid_cents:
        raise ValueError("Refund tidak boleh melebihi baki bayaran bersih.")

    transaction = PaymentTransaction(
        booking=booking,
        transaction_type=transaction_type,
        amount_cents=amount_cents,
        currency=booking.currency,
        method=method,
        reference=reference,
        notes=notes,
        created_by_id=actor.id if actor else None,
        verified_by_id=actor.id if actor and verified else None,
        verified_at=utcnow() if verified else None,
    )
    db.session.add(transaction)
    db.session.flush()
    new_status = _sync_payment_status(booking, transaction, actor)
    audit(
        "payment.transaction_recorded",
        actor=actor,
        entity_type="payment_transaction",
        entity_id=transaction.id,
        details={
            "booking_id": str(booking.id),
            "type": transaction_type,
            "amount_cents": amount_cents,
            "payment_status": new_status,
        },
    )
    return transaction
