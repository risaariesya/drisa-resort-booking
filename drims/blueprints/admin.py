import io
import re
from datetime import date, datetime

from flask import Blueprint, flash, g, redirect, render_template, request, send_file, url_for

from drims.extensions import db
from drims.models import Amenity, Booking, CleaningTask, Resort, Role, Room, RoomAmenity, RoomType, User
from drims.models.enums import BOOKING_STATUSES, ROOM_STATUSES
from drims.models.mixins import utcnow
from drims.services.audit import audit
from drims.services.auth import RECEPTION_PERMISSIONS, admin_required, hash_pin, normalize_phone, staff_required, valid_phone, valid_pin
from drims.services.availability import calendar_matrix
from drims.services.backup import export_database
from drims.services.booking import BOOKING_TRANSITIONS, change_booking_status, find_booking
from drims.services.operations import (
    check_in_booking,
    check_out_booking,
    complete_cleaning,
    create_maintenance_block,
    transition_room_status,
)
from drims.services.payments import record_transaction
from drims.services.permissions import PermissionDenied
from drims.services.settings import get_setting, set_setting, setting_is_configured
from drims.services.users import assign_role, set_reception_permissions


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _code(value):
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


@admin_bp.get("/")
@staff_required
def dashboard():
    today = date.today()
    counts = {
        "rooms": Room.query.filter_by(is_active=True).count(),
        "pending": Booking.query.filter_by(status="PENDING").count(),
        "arrivals": Booking.query.filter(
            Booking.checkin_date == today,
            Booking.status.in_(("CONFIRMED", "CHECKED_IN")),
        ).count(),
        "departures": Booking.query.filter(
            Booking.checkout_date == today, Booking.status == "CHECKED_IN"
        ).count(),
    }
    return render_template(
        "admin/dashboard.html",
        counts=counts,
        recent_bookings=Booking.query.order_by(Booking.created_at.desc()).limit(8),
    )


@admin_bp.get("/rooms")
@staff_required
def rooms():
    return render_template(
        "admin/rooms.html",
        rooms=Room.query.order_by(Room.display_order, Room.name).all(),
    )


@admin_bp.route("/rooms/<uuid:room_id>", methods=["GET", "POST"])
@admin_required
def edit_room(room_id):
    room = db.get_or_404(Room, room_id)
    if request.method == "POST":
        try:
            rate_cents = round(float(request.form["nightly_rate"]) * 100)
            max_adults = int(request.form["max_adults"])
            max_children = int(request.form.get("max_children") or 0)
            if rate_cents < 0 or max_adults < 1 or max_children < 0:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            flash("Harga dan kapasiti bilik tidak sah.", "error")
            return render_template("admin/room_edit.html", room=room)

        old_data = {"rate_cents": room.nightly_rate_cents, "status": room.status}
        type_name = request.form.get("room_type", "").strip()
        room_type = RoomType.query.filter_by(
            resort_id=room.resort_id, code=_code(type_name)
        ).first()
        if room_type is None:
            room_type = RoomType(
                resort_id=room.resort_id,
                code=_code(type_name),
                name=type_name,
                max_adults=max_adults,
                max_children=max_children,
            )
            db.session.add(room_type)
        room.type_rel = room_type
        room.name = request.form.get("name", "").strip()
        room.nightly_rate_cents = rate_cents
        room.beds = request.form.get("beds", "").strip()
        room.toilet_type = request.form.get("toilet_type", "").strip()
        room.max_adults = max_adults
        room.max_children = max_children
        room.description = request.form.get("description", "").strip() or None
        room.is_active = request.form.get("is_active") == "on"
        room.data_conflict = request.form.get("data_conflict") == "on"
        room.conflict_note = request.form.get("conflict_note", "").strip() or None
        room.source_reference = request.form.get("source_reference", "").strip() or None

        room.amenity_links.clear()
        for feature in {
            item.strip() for item in request.form.get("features", "").split(",") if item.strip()
        }:
            amenity = Amenity.query.filter_by(
                resort_id=room.resort_id, code=_code(feature)
            ).first()
            if amenity is None:
                amenity = Amenity(resort_id=room.resort_id, code=_code(feature), name=feature)
                db.session.add(amenity)
            room.amenity_links.append(RoomAmenity(amenity=amenity))

        room.image_front_path = request.form.get("image_front_path", "").strip() or "/public/images/rooms/placeholder.svg"
        room.image_side_path = request.form.get("image_bed_path", "").strip() or "/public/images/rooms/placeholder.svg"
        room.image_toilet_path = request.form.get("image_toilet_path", "").strip() or "/public/images/rooms/placeholder.svg"
        room.image_back_path = request.form.get("image_room_path", "").strip() or "/public/images/rooms/placeholder.svg"
        requested_status = request.form.get("status")
        if requested_status in ROOM_STATUSES and requested_status != room.status:
            transition_room_status(
                room, requested_status, g.current_user, reason="Dikemas kini oleh Owner."
            )
        audit(
            "room.updated",
            actor=g.current_user,
            entity_type="room",
            entity_id=room.id,
            before=old_data,
            after={"rate_cents": room.nightly_rate_cents, "status": room.status},
        )
        db.session.commit()
        flash("Maklumat bilik berjaya dikemas kini.", "success")
        return redirect(url_for("admin.rooms"))
    return render_template("admin/room_edit.html", room=room)


@admin_bp.post("/rooms/<uuid:room_id>/block")
@staff_required
def block_room(room_id):
    room = db.get_or_404(Room, room_id)
    start = date.today()
    try:
        start = datetime.strptime(request.form["start_date"], "%Y-%m-%d").date()
        end = datetime.strptime(request.form["end_date"], "%Y-%m-%d").date()
        create_maintenance_block(
            room,
            start,
            end,
            request.form.get("reason", "").strip() or "Maintenance",
            g.current_user,
        )
        db.session.commit()
        flash("Bilik telah disekat untuk maintenance.", "success")
    except (KeyError, ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc) or "Julat tarikh maintenance tidak sah.", "error")
    return redirect(url_for("admin.calendar", year=start.year, month=start.month))


@admin_bp.get("/calendar")
@staff_required
def calendar():
    today = date.today()
    year = request.args.get("year", today.year, type=int)
    month = request.args.get("month", today.month, type=int)
    if month < 1 or month > 12 or year < 2020 or year > 2100:
        year, month = today.year, today.month
    days, rows = calendar_matrix(year, month)
    previous = date(year - 1, 12, 1) if month == 1 else date(year, month - 1, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return render_template(
        "admin/calendar.html",
        days=days,
        rows=rows,
        year=year,
        month=month,
        previous=previous,
        next_month=next_month,
        rooms=Room.query.filter_by(is_active=True).order_by(Room.display_order),
    )


@admin_bp.get("/bookings")
@staff_required
def bookings():
    status = request.args.get("status")
    search = request.args.get("q", "").strip()
    if search:
        records = find_booking(search)
        if status in BOOKING_STATUSES:
            records = [record for record in records if record.status == status]
    else:
        query = Booking.query
        if status in BOOKING_STATUSES:
            query = query.filter_by(status=status)
        records = query.order_by(Booking.created_at.desc()).all()
    return render_template(
        "admin/bookings.html", bookings=records, active_status=status, search=search
    )


@admin_bp.get("/bookings/<uuid:booking_id>")
@staff_required
def booking_detail(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    manual_targets = BOOKING_TRANSITIONS.get(booking.status, set()) - {
        "CHECKED_IN",
        "CHECKED_OUT",
    }
    return render_template(
        "admin/booking_detail.html",
        booking=booking,
        statuses=(booking.status,) + tuple(sorted(manual_targets)),
    )


@admin_bp.post("/bookings/<uuid:booking_id>/status")
@staff_required
def update_booking_status(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    try:
        raw_code = change_booking_status(
            booking,
            request.form.get("status"),
            g.current_user,
            request.form.get("note", "").strip() or None,
        )
        db.session.commit()
        message = "Status tempahan berjaya dikemas kini."
        if raw_code:
            message += " Kod check-in (paparan sekali): {}".format(raw_code)
        flash(message, "success")
    except (ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("admin.booking_detail", booking_id=booking.id))


@admin_bp.post("/bookings/<uuid:booking_id>/payments")
@staff_required
def add_payment(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    try:
        amount_cents = round(float(request.form.get("amount", "0")) * 100)
        transaction = record_transaction(
            booking,
            amount_cents,
            g.current_user,
            transaction_type=request.form.get("transaction_type", "PAYMENT"),
            method=request.form.get("method", "MANUAL"),
            reference=request.form.get("reference", "").strip() or None,
            notes=request.form.get("notes", "").strip() or None,
        )
        db.session.commit()
        flash("Transaksi {} telah direkod.".format(transaction.transaction_type), "success")
    except (TypeError, ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc) or "Jumlah bayaran tidak sah.", "error")
    return redirect(url_for("admin.booking_detail", booking_id=booking.id))


@admin_bp.post("/bookings/<uuid:booking_id>/check-in")
@staff_required
def check_in(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    try:
        check_in_booking(booking, g.current_user, request.form.get("checkin_code", ""))
        db.session.commit()
        flash("Check-in berjaya.", "success")
    except (ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("admin.booking_detail", booking_id=booking.id))


@admin_bp.post("/bookings/<uuid:booking_id>/check-out")
@staff_required
def check_out(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    try:
        check_out_booking(booking, g.current_user)
        db.session.commit()
        flash("Check-out berjaya dan bilik kini menunggu cleaning.", "success")
    except (ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("admin.booking_detail", booking_id=booking.id))


@admin_bp.post("/cleaning/<uuid:task_id>/complete")
@staff_required
def cleaning_complete(task_id):
    task = db.get_or_404(CleaningTask, task_id)
    try:
        complete_cleaning(task, g.current_user, request.form.get("notes"))
        db.session.commit()
        flash("Cleaning ditandakan selesai.", "success")
    except (ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("admin.rooms"))


@admin_bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    resort = Resort.query.filter_by(is_active=True).first()
    if request.method == "POST":
        try:
            deposit_percent = max(0, min(100, int(request.form.get("deposit_percent", 30))))
            cleaning_duration = request.form.get("cleaning_duration", "12").upper()
            if cleaning_duration not in {"6", "12", "24", "48", "MANUAL"}:
                raise ValueError
            smtp_port = int(request.form.get("smtp_port", 587))
        except (TypeError, ValueError):
            flash("Nilai nombor atau tempoh cleaning tidak sah.", "error")
            return redirect(url_for("admin.settings"))
        resort.name = request.form.get("resort_name", "").strip() or resort.name
        set_setting("Booking", "booking.deposit_percent", deposit_percent, "integer", actor=g.current_user)
        set_setting("Operations", "operations.cleaning_duration", cleaning_duration, actor=g.current_user)
        set_setting("Contact", "contact.whatsapp", request.form.get("whatsapp", "").strip(), actor=g.current_user)
        set_setting("Website", "website.hero_image", request.form.get("hero_image", "").strip() or "/public/images/gallery/placeholder.svg", "path", actor=g.current_user)
        set_setting("Website", "website.map_image", request.form.get("map_image", "").strip() or "/public/images/facilities/placeholder.svg", "path", actor=g.current_user)
        set_setting("Website", "website.facilities_image", request.form.get("facilities_image", "").strip() or "/public/images/facilities/placeholder.svg", "path", actor=g.current_user)
        set_setting("Security", "security.smtp_enabled", request.form.get("smtp_enabled") == "on", "boolean", actor=g.current_user)
        set_setting("Security", "security.smtp_host", request.form.get("smtp_host", "").strip(), actor=g.current_user)
        set_setting("Security", "security.smtp_port", smtp_port, "integer", actor=g.current_user)
        set_setting("Security", "security.smtp_username", request.form.get("smtp_username", "").strip(), actor=g.current_user)
        set_setting("Security", "security.smtp_from", request.form.get("smtp_from", "").strip(), actor=g.current_user)
        set_setting("Security", "security.smtp_tls", request.form.get("smtp_tls") == "on", "boolean", actor=g.current_user)
        if request.form.get("smtp_password"):
            set_setting("Security", "security.smtp_password", request.form["smtp_password"], "string", True, actor=g.current_user)
        audit("settings.updated", actor=g.current_user, entity_type="settings")
        db.session.commit()
        flash("Tetapan berjaya disimpan.", "success")
        return redirect(url_for("admin.settings"))

    values = {
        "resort.name": resort.name,
        "booking.deposit_percent": get_setting("booking.deposit_percent", 30),
        "operations.cleaning_duration": get_setting("operations.cleaning_duration", "12"),
        "contact.whatsapp": get_setting("contact.whatsapp", "60194241064"),
        "website.hero_image": get_setting("website.hero_image", "/public/images/gallery/placeholder.svg"),
        "website.map_image": get_setting("website.map_image", "/public/images/facilities/placeholder.svg"),
        "website.facilities_image": get_setting("website.facilities_image", "/public/images/facilities/placeholder.svg"),
        "security.smtp_enabled": get_setting("security.smtp_enabled", False),
        "security.smtp_host": get_setting("security.smtp_host", ""),
        "security.smtp_port": get_setting("security.smtp_port", 587),
        "security.smtp_username": get_setting("security.smtp_username", ""),
        "security.smtp_from": get_setting("security.smtp_from", ""),
        "security.smtp_tls": get_setting("security.smtp_tls", True),
        "smtp_password_configured": setting_is_configured("security.smtp_password"),
        "google_credentials_configured": False,
    }
    return render_template("admin/settings.html", values=values)


@admin_bp.get("/backups")
@admin_required
def backups():
    return render_template("admin/backups.html", records=[])


@admin_bp.post("/backups/run")
@admin_required
def backup_now():
    flash("Automasi backup PostgreSQL ditangguhkan daripada skop Fasa 2 teras.", "warning")
    return redirect(url_for("admin.backups"))


@admin_bp.get("/exports/<export_format>")
@admin_required
def export_data(export_format):
    try:
        content, file_name, mimetype = export_database(export_format)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin.backups"))
    audit("backup.exported", actor=g.current_user, entity_type="export", details={"format": export_format.upper()})
    db.session.commit()
    return send_file(io.BytesIO(content), mimetype=mimetype, as_attachment=True, download_name=file_name)


@admin_bp.get("/users")
@admin_required
def users():
    return render_template(
        "admin/users.html",
        users=User.query.order_by(User.created_at.desc()).all(),
        resets=User.query.filter(db.false()),
        reception_role=Role.query.filter_by(code="RECEPTION").one(),
        reception_permissions=RECEPTION_PERMISSIONS,
    )


@admin_bp.post("/users/create-staff")
@admin_required
def create_staff():
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "")
    pin = request.form.get("pin", "")
    if len(name) < 2 or not valid_phone(phone) or not valid_pin(pin):
        flash("Nama, nombor telefon atau PIN staf tidak sah.", "error")
        return redirect(url_for("admin.users"))
    if User.query.filter_by(phone=normalize_phone(phone)).first():
        flash("Nombor telefon ini telah digunakan.", "error")
        return redirect(url_for("admin.users"))
    user = User(
        name=name,
        phone=normalize_phone(phone),
        email=request.form.get("email", "").strip().lower() or None,
        pin_hash=hash_pin(pin),
    )
    db.session.add(user)
    db.session.flush()
    assign_role(user, "RECEPTION", g.current_user)
    db.session.commit()
    flash("Akaun Reception berjaya dicipta.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.post("/roles/reception/permissions")
@admin_required
def reception_role_permissions():
    try:
        set_reception_permissions(request.form.getlist("permissions"), g.current_user)
        db.session.commit()
        flash("Permission Reception berjaya dikemas kini.", "success")
    except (ValueError, PermissionDenied) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("admin.users"))


@admin_bp.post("/users/<uuid:user_id>/reset-pin")
@admin_required
def manual_reset_pin(user_id):
    user = db.get_or_404(User, user_id)
    pin = request.form.get("pin", "")
    if not valid_pin(pin):
        flash("PIN baharu mesti mengandungi 4 hingga 12 digit.", "error")
        return redirect(url_for("admin.users"))
    user.pin_hash = hash_pin(pin)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.recovery_available = False
    user.pin_changed_at = utcnow()
    audit("auth.pin_reset_owner", actor=g.current_user, entity_type="user", entity_id=user.id)
    db.session.commit()
    flash("PIN pengguna berjaya direset.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.post("/users/<uuid:user_id>/active")
@admin_required
def toggle_user_active(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == g.current_user.id and user.is_active:
        flash("Owner tidak boleh menyahaktifkan akaun sendiri.", "error")
        return redirect(url_for("admin.users"))
    before = user.is_active
    user.is_active = request.form.get("active") == "1"
    audit(
        "user.active_changed",
        actor=g.current_user,
        entity_type="user",
        entity_id=user.id,
        before={"is_active": before},
        after={"is_active": user.is_active},
    )
    db.session.commit()
    flash("Status akaun berjaya dikemas kini.", "success")
    return redirect(url_for("admin.users"))
