import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import current_app
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from drims.extensions import db
from drims.models import (
    Booking,
    BookingItem,
    BookingStatusHistory,
    CheckinCredential,
    MaintenanceBlock,
    PaymentStatusHistory,
    Room,
    RoomAllocation,
)
from drims.models.enums import BOOKING_STATUSES
from drims.models.mixins import utcnow
from drims.services.audit import audit
from drims.services.auth import normalize_phone
from drims.services.availability import room_is_available, validate_stay_dates
from drims.services.resorts import get_default_resort
from drims.services.settings import get_setting
from drims.services.permissions import require_permission


BOOKING_TRANSITIONS = {
    "PENDING": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"CHECKED_IN", "CANCELLED", "NO_SHOW"},
    "CHECKED_IN": {"CHECKED_OUT"},
    "CHECKED_OUT": set(),
    "CANCELLED": set(),
    "NO_SHOW": set(),
}


def _uuid(value):
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Bilik yang dipilih tidak sah.")


def _lock_room(room_id):
    # Serialises allocation and maintenance checks for the same room. The database
    # exclusion/trigger constraints remain the final safety boundary.
    db.session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:room_key))"),
        {"room_key": str(room_id)},
    )


def generate_booking_reference(resort_id):
    date_part = utcnow().strftime("%y%m%d")
    while True:
        reference = "DR-{}-{}".format(date_part, secrets.token_hex(4).upper())
        if not Booking.query.filter_by(
            resort_id=resort_id, reference=reference
        ).first():
            return reference


def create_booking(data, customer=None):
    checkin_date = data["checkin_date"]
    checkout_date = data["checkout_date"]
    date_error = validate_stay_dates(checkin_date, checkout_date)
    if date_error:
        raise ValueError(date_error)

    room_id = _uuid(data["room_id"])
    _lock_room(room_id)
    room = db.session.get(Room, room_id)
    if not room or not room.is_active or room.deleted_at is not None:
        raise ValueError("Bilik yang dipilih tidak tersedia.")
    if not room_is_available(room.id, checkin_date, checkout_date):
        raise ValueError("Bilik ini baru sahaja ditempah untuk tarikh tersebut.")

    try:
        adults = int(data["adults"])
        children = int(data.get("children", 0))
    except (TypeError, ValueError):
        raise ValueError("Bilangan tetamu tidak sah.")
    if adults < 1 or adults > room.max_adults:
        raise ValueError("Bilangan dewasa melebihi kapasiti bilik.")
    if children < 0 or children > room.max_children:
        raise ValueError("Bilangan kanak-kanak melebihi kapasiti bilik.")

    payment_option = data.get("payment_option", "DEPOSIT")
    if payment_option not in {"DEPOSIT", "FULL"}:
        raise ValueError("Pilihan bayaran tidak sah.")
    deposit_percent = int(get_setting("booking.deposit_percent", 30))
    policy = str(
        get_setting(
            "booking.policy",
            "Tempahan tertakluk pada polisi pembatalan dan operasi D'Risa yang berkuat kuasa semasa tempahan.",
        )
    )
    nights = (checkout_date - checkin_date).days
    total_cents = room.nightly_rate_cents * nights
    resort = get_default_resort()

    booking = Booking(
        resort_id=resort.id,
        reference=generate_booking_reference(resort.id),
        customer_id=customer.id if customer else None,
        customer_name_snapshot=data["guest_name"].strip(),
        customer_phone_snapshot=normalize_phone(data["guest_phone"]),
        customer_email_snapshot=(data.get("guest_email") or "").strip().lower()
        or None,
        checkin_date=checkin_date,
        checkout_date=checkout_date,
        adults=adults,
        children=children,
        status="PENDING",
        payment_status="PENDING",
        payment_option=payment_option,
        deposit_percent_snapshot=deposit_percent,
        policy_snapshot=policy,
        currency=room.currency,
        total_cents=total_cents,
        notes=(data.get("notes") or "").strip() or None,
    )
    item = BookingItem(
        room=room,
        room_name_snapshot=room.name,
        nightly_rate_cents=room.nightly_rate_cents,
        checkin_date=checkin_date,
        checkout_date=checkout_date,
        nights=nights,
        subtotal_cents=total_cents,
    )
    booking.items.append(item)
    allocation = RoomAllocation(
        booking=booking,
        booking_item=item,
        room=room,
        start_date=checkin_date,
        end_date=checkout_date,
        status="ACTIVE",
    )
    booking.status_history.append(
        BookingStatusHistory(
            from_status=None,
            to_status="PENDING",
            note="Tempahan dihantar oleh pelanggan.",
        )
    )
    db.session.add_all([booking, allocation])
    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Bilik ini baru sahaja ditempah untuk tarikh tersebut.") from exc
    audit(
        "booking.created",
        actor=customer,
        entity_type="booking",
        entity_id=booking.id,
        details={"reference": booking.reference, "room_id": str(room.id)},
    )
    db.session.commit()
    return booking


def _record_transition(booking, new_status, actor, note=None):
    if new_status not in BOOKING_STATUSES:
        raise ValueError("Status tempahan tidak sah.")
    old_status = booking.status
    if old_status == new_status:
        return None
    if new_status not in BOOKING_TRANSITIONS.get(old_status, set()):
        raise ValueError(
            "Transition tempahan {} ke {} tidak dibenarkan.".format(
                old_status, new_status
            )
        )
    booking.status = new_status
    now = utcnow()
    if new_status == "CONFIRMED":
        booking.confirmed_at = now
    elif new_status == "CHECKED_IN":
        booking.checked_in_at = now
    elif new_status == "CHECKED_OUT":
        booking.checked_out_at = now
    elif new_status == "CANCELLED":
        booking.cancelled_at = now
    booking.status_history.append(
        BookingStatusHistory(
            from_status=old_status,
            to_status=new_status,
            note=note,
            changed_by_id=actor.id if actor else None,
        )
    )
    audit(
        "booking.status_changed",
        actor=actor,
        entity_type="booking",
        entity_id=booking.id,
        details={"from": old_status, "to": new_status, "note": note},
    )
    return old_status


def change_booking_status(booking, new_status, actor, note=None):
    require_permission(actor, "booking.manage")
    if new_status in {"CHECKED_IN", "CHECKED_OUT"}:
        raise ValueError("Gunakan aliran check-in atau check-out untuk status ini.")
    old_status = _record_transition(booking, new_status, actor, note)
    raw_code = None
    if old_status is None:
        return None
    if new_status == "CONFIRMED":
        raw_code = ensure_checkin_code(booking)
        for item in booking.items:
            _set_room_reserved(item.room, booking, actor)
    elif new_status in {"CANCELLED", "NO_SHOW"}:
        for item in booking.items:
            if item.allocation:
                item.allocation.status = "CANCELLED"
            _refresh_room_after_release(item.room, booking, actor)
        if booking.paid_cents == 0 and booking.payment_status != "CANCELLED":
            old_payment_status = booking.payment_status
            booking.payment_status = "CANCELLED"
            booking.payment_status_history.append(
                PaymentStatusHistory(
                    from_status=old_payment_status,
                    to_status="CANCELLED",
                    reason="Tempahan ditamatkan tanpa bayaran diterima.",
                    changed_by_id=actor.id if actor else None,
                )
            )
    return raw_code


def _code_digest(raw_code):
    key = current_app.config.get("CHECKIN_CODE_SECRET", current_app.secret_key)
    return hmac.new(
        key.encode("utf-8"), raw_code.strip().upper().encode("utf-8"), hashlib.sha256
    ).hexdigest()


def ensure_checkin_code(booking):
    if booking.credential:
        return None
    resort = get_default_resort()
    tz = ZoneInfo(resort.timezone)
    valid_from = datetime.combine(booking.checkin_date, time.min, tzinfo=tz).astimezone(
        timezone.utc
    )
    valid_until = datetime.combine(
        booking.checkout_date, time.max, tzinfo=tz
    ).astimezone(timezone.utc)
    while True:
        raw_code = "DR{}".format(secrets.token_hex(4).upper())
        digest = _code_digest(raw_code)
        if not CheckinCredential.query.filter_by(code_hash=digest).first():
            break
    booking.credential = CheckinCredential(
        code_hash=digest,
        code_hint=raw_code[-4:],
        valid_from=valid_from,
        valid_until=valid_until,
    )
    return raw_code


def find_booking(search_value):
    value = (search_value or "").strip()
    if not value:
        return []
    code_match = Booking.query.join(CheckinCredential).filter(
        CheckinCredential.code_hash == _code_digest(value)
    ).all()
    if code_match:
        return code_match
    phone = normalize_phone(value)
    return Booking.query.filter(
        (Booking.customer_phone_snapshot == phone)
        | (Booking.customer_name_snapshot.ilike("%{}%".format(value)))
    ).order_by(Booking.created_at.desc()).all()


def verify_checkin_code(booking, raw_code):
    credential = booking.credential
    if not credential or credential.revoked_at:
        return False
    now = utcnow()
    if credential.locked_until and credential.locked_until > now:
        return False
    valid = hmac.compare_digest(credential.code_hash, _code_digest(raw_code))
    if not valid:
        credential.failed_attempts += 1
        if credential.failed_attempts >= 5:
            credential.locked_until = now.replace(microsecond=0) + timedelta(minutes=5)
        return False
    credential.failed_attempts = 0
    credential.locked_until = None
    return True


def _set_room_reserved(room, booking, actor):
    from drims.services.operations import transition_room_status

    if room.status == "AVAILABLE":
        transition_room_status(
            room, "RESERVED", actor, booking=booking, reason="Tempahan disahkan."
        )


def _refresh_room_after_release(room, booking, actor):
    from datetime import date

    from drims.models import RoomAllocation
    from drims.services.operations import transition_room_status

    db.session.flush()
    maintenance = MaintenanceBlock.query.filter(
        MaintenanceBlock.room_id == room.id,
        MaintenanceBlock.status == "ACTIVE",
        MaintenanceBlock.start_date <= date.today(),
        MaintenanceBlock.end_date > date.today(),
    ).first()
    other_allocation = RoomAllocation.query.filter(
        RoomAllocation.room_id == room.id,
        RoomAllocation.status.in_(("ACTIVE", "CHECKED_IN")),
    ).first()
    target = "MAINTENANCE" if maintenance else "RESERVED" if other_allocation else "AVAILABLE"
    if room.status == "RESERVED" and target != room.status:
        transition_room_status(
            room,
            target,
            actor,
            booking=booking,
            reason="Allocation tempahan dilepaskan.",
        )
