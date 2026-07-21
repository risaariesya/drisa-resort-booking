from datetime import date, datetime

from flask import (
    Blueprint,
    abort,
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
from drims.services.customer_content import (
    ANNOUNCEMENT_SETTING_KEYS,
    BASE_SITE_SETTING_KEYS,
    FAQ_SETTING_KEYS,
    GALLERY_SETTING_KEYS,
    HOME_SETTING_KEYS,
    RESORT_MAP_SETTING_KEYS,
    ROOM_PAGE_SETTING_KEYS,
    gallery_categories,
    get_customer_content,
    paginate_gallery,
)
from drims.services.features import customer_booking_enabled
from drims.services.rate_limit import rate_limit
from drims.services.settings import get_setting


public_bp = Blueprint("public", __name__)


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _coming_soon():
    content = get_customer_content(BASE_SITE_SETTING_KEYS)
    return render_template("public/coming_soon.html", site=content.site())


@public_bp.get("/")
def home():
    content = get_customer_content(HOME_SETTING_KEYS)
    rooms = content.rooms()
    facilities = content.facilities()
    gallery = content.gallery_items(rooms)
    return render_template(
        "public/home.html",
        site=content.site(room_count=len(rooms)),
        rooms=rooms,
        featured_rooms=content.featured_rooms(rooms),
        facilities=facilities,
        home_stats=content.home_stats(len(rooms), len(facilities)),
        gallery_preview=gallery[:6],
        faq_preview=content.faq_entries(limit=3),
        announcement=content.announcement(),
        map_markers=content.map_markers(),
        room_by_code={room["code"]: room for room in rooms},
        google_maps=content.google_maps(),
        whatsapp=content.whatsapp(),
    )


@public_bp.get("/bilik")
def room_listing():
    content = get_customer_content(ROOM_PAGE_SETTING_KEYS)
    rooms = content.rooms()
    room_type = request.args.get("jenis", "").strip()
    room_types = sorted({room["room_type"] for room in rooms})
    visible_rooms = (
        [room for room in rooms if room["room_type"] == room_type]
        if room_type in room_types
        else rooms
    )
    return render_template(
        "public/rooms.html",
        site=content.site(room_count=len(rooms)),
        rooms=visible_rooms,
        total_rooms=len(rooms),
        room_types=room_types,
        active_room_type=room_type if room_type in room_types else "",
        whatsapp=content.whatsapp(),
    )


@public_bp.get("/bilik/<uuid:room_id>")
def room_detail(room_id):
    content = get_customer_content(ROOM_PAGE_SETTING_KEYS)
    room = content.room(room_id)
    if room is None:
        abort(404)
    return render_template(
        "public/room_detail.html",
        site=content.site(),
        room=room,
        gallery=room["images"],
        whatsapp=content.whatsapp(),
    )


@public_bp.get("/galeri")
def gallery():
    content = get_customer_content(GALLERY_SETTING_KEYS)
    rooms = content.rooms()
    items = content.gallery_items(rooms)
    categories = gallery_categories(items)
    selected = request.args.get("kategori", "").strip().lower()
    if selected not in categories:
        selected = ""
    visible_items = (
        [item for item in items if item["category"] == selected]
        if selected
        else items
    )
    pagination = paginate_gallery(
        visible_items, request.args.get("page", 1, type=int)
    )
    return render_template(
        "public/gallery.html",
        site=content.site(room_count=len(rooms)),
        gallery_items=pagination["items"],
        pagination=pagination,
        categories=categories,
        active_category=selected,
    )


@public_bp.get("/peta-resort")
def resort_map():
    content = get_customer_content(RESORT_MAP_SETTING_KEYS)
    rooms = content.rooms()
    return render_template(
        "public/resort_map.html",
        site=content.site(room_count=len(rooms)),
        map_markers=content.map_markers(),
        room_by_code={room["code"]: room for room in rooms},
    )


@public_bp.get("/faq")
def faq():
    content = get_customer_content(FAQ_SETTING_KEYS)
    return render_template(
        "public/faq.html",
        site=content.site(),
        faq_entries=content.faq_entries(),
        whatsapp=content.whatsapp(),
    )


@public_bp.get("/pengumuman")
def announcements():
    content = get_customer_content(ANNOUNCEMENT_SETTING_KEYS)
    return render_template(
        "public/announcements.html",
        site=content.site(),
        announcement=content.announcement(),
    )


@public_bp.route("/api/availability", methods=["GET", "POST"])
@rate_limit("availability", default_limit=60)
def availability_api():
    if not customer_booking_enabled():
        return jsonify({"error": "Tempahan dalam talian belum dibuka."}), 404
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
@rate_limit("customer_booking", default_limit=30)
def booking_form():
    if not customer_booking_enabled():
        if request.method == "POST":
            abort(403, "Tempahan dalam talian belum dibuka.")
        return _coming_soon()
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
@rate_limit("customer_booking_status", default_limit=60)
def booking_success(reference):
    if not customer_booking_enabled():
        return _coming_soon()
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
