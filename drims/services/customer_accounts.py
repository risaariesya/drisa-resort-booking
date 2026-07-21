import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from drims.extensions import db
from drims.models import Booking, Role, User, UserRole
from drims.models.mixins import utcnow
from drims.services.audit import audit
from drims.services.auth import hash_pin, normalize_phone, verify_pin
from drims.services.customer_content import CONTACT_SETTING_KEYS, get_customer_content


WEAK_CUSTOMER_PINS = {"0000", "1111", "1234"}
UPCOMING_BOOKING_STATUSES = ("PENDING", "CONFIRMED")
CUSTOMER_BOOKING_STATUS_LABELS = {
    "PENDING": "Menunggu pengesahan",
    "CONFIRMED": "Disahkan",
}


class CustomerAccountError(ValueError):
    pass


@dataclass(frozen=True)
class UpcomingBookingViewModel:
    reference: str
    room_name: str
    checkin_date: str
    checkout_date: str
    status: str
    total: str


@dataclass(frozen=True)
class CustomerDashboardViewModel:
    initials: str
    name: str
    phone: str
    registered_on: str
    account_status: str
    upcoming_bookings: tuple
    whatsapp_url: str


@dataclass(frozen=True)
class CustomerProfileViewModel:
    initials: str
    name: str
    phone: str
    registered_on: str
    account_status: str


def normalize_customer_phone(value):
    raw = str(value or "").strip()
    compact = re.sub(r"[\s()-]", "", raw)
    if not re.fullmatch(r"(?:\+?60|0)\d+", compact):
        raise CustomerAccountError("Masukkan nombor telefon Malaysia yang sah.")
    normalized = normalize_phone(compact)
    # Mobile numbers start with 01; fixed lines use the remaining Malaysian
    # area-code range. Extensions and international numbers are not accepted.
    if not re.fullmatch(r"60(?:1\d{8,9}|[3-9]\d{7,9})", normalized):
        raise CustomerAccountError("Masukkan nombor telefon Malaysia yang sah.")
    return normalized


def validate_customer_pin(pin, phone):
    pin = str(pin or "")
    if not re.fullmatch(r"\d{4}", pin):
        raise CustomerAccountError("PIN mesti mengandungi tepat 4 digit.")
    if pin in WEAK_CUSTOMER_PINS:
        raise CustomerAccountError("PIN ini terlalu mudah diteka. Pilih PIN lain.")
    if pin == normalize_phone(phone)[-4:]:
        raise CustomerAccountError(
            "PIN tidak boleh sama dengan 4 digit terakhir nombor telefon."
        )
    return pin


def _validate_name(value):
    name = str(value or "").strip()
    if not name:
        raise CustomerAccountError("Nama wajib diisi.")
    if len(name) > 160:
        raise CustomerAccountError("Nama tidak boleh melebihi 160 aksara.")
    return name


def register_customer(name, phone, pin, pin_confirmation):
    name = _validate_name(name)
    phone = normalize_customer_phone(phone)
    pin = validate_customer_pin(pin, phone)
    if pin != str(pin_confirmation or ""):
        raise CustomerAccountError("Pengesahan PIN tidak sepadan.")
    if User.query.filter(
        User.phone == phone, User.deleted_at.is_(None)
    ).first():
        raise CustomerAccountError("Nombor telefon ini telah didaftarkan.")

    role = Role.query.filter_by(code="CUSTOMER").one()
    user = User(name=name, phone=phone, email=None, pin_hash=hash_pin(pin))
    try:
        db.session.add(user)
        db.session.flush()
        db.session.add(UserRole(user=user, role=role))
        audit("auth.register", actor=user, entity_type="user", entity_id=user.id)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise CustomerAccountError(
            "Nombor telefon ini telah didaftarkan."
        ) from exc
    return user


def _initials(name):
    words = [word for word in str(name or "").split() if word]
    return "".join(word[0] for word in words[:2]).upper() or "P"


def _display_phone(phone):
    return "+{}".format(phone)


def _display_date(value):
    return value.strftime("%d/%m/%Y") if value else "—"


def _account_status(user):
    if not user.is_active:
        return "Tidak aktif"
    if user.locked_until and user.locked_until > utcnow():
        return "Dikunci sementara"
    return "Aktif"


def _money(cents):
    return "RM {:,.2f}".format((cents or 0) / 100)


def upcoming_booking_viewmodels(user, today=None):
    today = today or date.today()
    bookings = (
        Booking.query.options(selectinload(Booking.items))
        .filter(
            Booking.customer_id == user.id,
            Booking.checkin_date >= today,
            Booking.status.in_(UPCOMING_BOOKING_STATUSES),
        )
        .order_by(Booking.checkin_date, Booking.created_at)
        .limit(5)
        .all()
    )
    return tuple(
        UpcomingBookingViewModel(
            reference=booking.reference,
            room_name=(
                booking.items[0].room_name_snapshot
                if booking.items
                else "Penginapan D'Risa"
            ),
            checkin_date=_display_date(booking.checkin_date),
            checkout_date=_display_date(booking.checkout_date),
            status=CUSTOMER_BOOKING_STATUS_LABELS.get(
                booking.status, booking.status
            ),
            total=_money(booking.total_cents),
        )
        for booking in bookings
    )


def dashboard_viewmodel(user):
    whatsapp = get_customer_content(CONTACT_SETTING_KEYS).whatsapp()
    return CustomerDashboardViewModel(
        initials=_initials(user.name),
        name=user.name,
        phone=_display_phone(user.phone),
        registered_on=_display_date(user.created_at),
        account_status=_account_status(user),
        upcoming_bookings=upcoming_booking_viewmodels(user),
        whatsapp_url=whatsapp["url"],
    )


def profile_viewmodel(user):
    return CustomerProfileViewModel(
        initials=_initials(user.name),
        name=user.name,
        phone=_display_phone(user.phone),
        registered_on=_display_date(user.created_at),
        account_status=_account_status(user),
    )


def update_customer_name(user, name):
    user.name = _validate_name(name)
    audit(
        "customer.profile_name_updated",
        actor=user,
        entity_type="user",
        entity_id=user.id,
    )
    db.session.commit()


def change_customer_pin(user, current_pin, new_pin, confirmation):
    if not verify_pin(user.pin_hash, str(current_pin or "")):
        raise CustomerAccountError("PIN semasa tidak tepat.")
    new_pin = validate_customer_pin(new_pin, user.phone)
    if new_pin != str(confirmation or ""):
        raise CustomerAccountError("Pengesahan PIN baharu tidak sepadan.")

    user.pin_hash = hash_pin(new_pin)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.recovery_available = False
    user.pin_changed_at = utcnow()
    audit(
        "customer.pin_changed",
        actor=user,
        entity_type="user",
        entity_id=user.id,
    )
    db.session.commit()
