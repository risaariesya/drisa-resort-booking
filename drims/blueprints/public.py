from datetime import date, datetime

from flask import (
    Blueprint,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from drims.models import Booking, Room
from drims.services.auth import valid_phone
from drims.services.availability import available_rooms, validate_stay_dates
from drims.services.booking import create_booking
from drims.services.settings import get_setting


public_bp = Blueprint("public", __name__)


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


@public_bp.get("/")
def home():
    rooms = Room.query.filter_by(is_active=True).order_by(
        Room.display_order, Room.name
    )
    return render_template(
        "public/home.html",
        rooms=rooms,
        hero_image=get_setting(
            "website.hero_image", "/public/images/gallery/placeholder.svg"
        ),
        map_image=get_setting(
            "website.map_image", "/public/images/facilities/placeholder.svg"
        ),
        announcement=(
            get_setting("announcement.message", "")
            if get_setting("announcement.active", False)
            else ""
        ),
    )


@public_bp.get("/api/availability")
def availability_api():
    checkin = _parse_date(request.args.get("checkin"))
    checkout = _parse_date(request.args.get("checkout"))
    error = validate_stay_dates(checkin, checkout)
    if error:
        return jsonify({"error": error}), 400
    rooms = available_rooms(checkin, checkout)
    return jsonify(
        {
            "rooms": [
                {
                    "id": str(room.id),
                    "name": room.name,
                    "type": room.room_type,
                    "rate_cents": room.nightly_rate_cents,
                    "max_adults": room.max_adults,
                    "image": room.images[0].path
                    if room.images
                    else "/public/images/rooms/placeholder.svg",
                }
                for room in rooms
            ]
        }
    )


@public_bp.route("/tempahan", methods=["GET", "POST"])
def booking_form():
    selected_room_id = request.args.get("room")
    rooms = Room.query.filter_by(is_active=True).order_by(
        Room.display_order, Room.name
    )
    if request.method == "POST":
        checkin = _parse_date(request.form.get("checkin_date"))
        checkout = _parse_date(request.form.get("checkout_date"))
        guest_name = request.form.get("guest_name", "").strip()
        guest_phone = request.form.get("guest_phone", "")
        if len(guest_name) < 2:
            flash("Nama penuh diperlukan.", "error")
        elif not valid_phone(guest_phone):
            flash("Nombor telefon tidak sah.", "error")
        else:
            try:
                booking = create_booking(
                    {
                        "room_id": request.form.get("room_id"),
                        "guest_name": guest_name,
                        "guest_phone": guest_phone,
                        "guest_email": request.form.get("guest_email"),
                        "checkin_date": checkin,
                        "checkout_date": checkout,
                        "adults": request.form.get("adults", 1),
                        "children": request.form.get("children", 0),
                        "payment_option": request.form.get(
                            "payment_option", "DEPOSIT"
                        ),
                        "notes": request.form.get("notes"),
                    },
                    customer=g.current_user
                    if g.current_user and g.current_user.role == "CUSTOMER"
                    else None,
                )
                recent = session.get("recent_booking_refs", [])
                session["recent_booking_refs"] = ([booking.reference] + recent)[:5]
                return redirect(
                    url_for("public.booking_success", reference=booking.reference)
                )
            except (TypeError, ValueError) as exc:
                flash(str(exc), "error")
    return render_template(
        "public/booking_form.html",
        rooms=rooms,
        selected_room_id=selected_room_id,
        deposit_percent=get_setting("booking.deposit_percent", 30),
    )


@public_bp.get("/tempahan/<reference>")
def booking_success(reference):
    booking = Booking.query.filter_by(reference=reference).first_or_404()
    allowed = reference in session.get("recent_booking_refs", [])
    if g.current_user:
        allowed = allowed or booking.customer_id == g.current_user.id
        allowed = allowed or g.current_user.is_staff
    if not allowed:
        flash("Sila login untuk melihat tempahan tersebut.", "error")
        return redirect(url_for("auth.login"))
    whatsapp = get_setting("contact.whatsapp", "60194241064")
    return render_template(
        "public/booking_success.html", booking=booking, whatsapp=whatsapp
    )
