import re
from urllib.parse import quote, urlparse

from flask import g, has_request_context
from sqlalchemy.orm import selectinload

from drims.models import Room, RoomAmenity
from drims.services.resorts import get_default_resort
from drims.services.settings import get_settings


ROOM_PLACEHOLDER = "/public/images/rooms/placeholder.svg"
GALLERY_PLACEHOLDER = "/public/images/gallery/placeholder.svg"
GALLERY_PAGE_SIZE = 8

BASE_SITE_SETTING_KEYS = (
    "content.footer_description",
)
CONTACT_SETTING_KEYS = (
    "contact.whatsapp",
    "contact.whatsapp_message",
)
GOOGLE_MAP_SETTING_KEYS = (
    "contact.google_maps_embed_url",
    "contact.google_maps_url",
)
HOME_SETTING_KEYS = BASE_SITE_SETTING_KEYS + CONTACT_SETTING_KEYS + GOOGLE_MAP_SETTING_KEYS + (
    "website.hero_image",
    "content.hero_headline",
    "content.hero_subtitle",
    "content.resort_intro_title",
    "content.resort_intro_body",
    "content.whatsapp_cta_title",
    "content.whatsapp_cta_body",
    "content.featured_room_codes",
    "content.home_stats",
    "content.facilities",
    "content.gallery",
    "content.faq",
    "content.announcement",
    "resort.map_markers",
)
ROOM_PAGE_SETTING_KEYS = BASE_SITE_SETTING_KEYS + CONTACT_SETTING_KEYS
GALLERY_SETTING_KEYS = BASE_SITE_SETTING_KEYS + ("content.gallery",)
RESORT_MAP_SETTING_KEYS = BASE_SITE_SETTING_KEYS + ("resort.map_markers",)
FAQ_SETTING_KEYS = BASE_SITE_SETTING_KEYS + CONTACT_SETTING_KEYS + ("content.faq",)
ANNOUNCEMENT_SETTING_KEYS = BASE_SITE_SETTING_KEYS + ("content.announcement",)

_IMAGE_LABELS = {
    "front": "Hadapan bilik",
    "bed": "Katil",
    "toilet": "Tandas",
    "room": "Ruang bilik",
}


def _text(value, default=""):
    return str(value if value is not None else default).strip()


def _image(path, *, alt, category="room", label="Gambar bilik"):
    return {
        "path": _text(path) or ROOM_PLACEHOLDER,
        "alt": _text(alt) or "Gambar penginapan",
        "category": category,
        "label": label,
        "width": 800,
        "height": 520,
        "fallback": ROOM_PLACEHOLDER,
        "srcset": "",
    }


def _room_images(room):
    images = []
    seen_paths = set()
    for source in room.images:
        path = _text(source.path) or ROOM_PLACEHOLDER
        # Four compatibility image columns currently point at the same placeholder.
        # Render it once until distinct media is supplied by the resort.
        if path in seen_paths:
            continue
        seen_paths.add(path)
        label = _IMAGE_LABELS.get(source.category, "Gambar bilik")
        images.append(
            _image(
                path,
                alt="{} — {}".format(room.name, label),
                category=source.category,
                label=label,
            )
        )
    return images or [
        _image(
            ROOM_PLACEHOLDER,
            alt="Gambar {} akan dikemas kini".format(room.name),
        )
    ]


def public_room_view(room):
    """Return the explicit public contract; internal model fields never cross it."""
    images = _room_images(room)
    child_text = (
        " dan sehingga {} kanak-kanak".format(room.max_children)
        if room.max_children
        else ""
    )
    description = _text(room.description) or (
        "{} ialah {} dengan {}, sesuai untuk sehingga {} dewasa{}."
    ).format(room.name, room.room_type, room.beds, room.max_adults, child_text)
    return {
        "id": str(room.id),
        "code": room.code,
        "name": room.name,
        "room_type": room.room_type,
        "nightly_rate_cents": room.nightly_rate_cents,
        "currency": room.currency,
        "beds": room.beds,
        "toilet_type": room.toilet_type,
        "max_adults": room.max_adults,
        "max_children": room.max_children,
        "description": description,
        "features": list(room.features),
        "images": images,
        "primary_image": images[0],
    }


def _active_room_query():
    return (
        Room.query.options(
            selectinload(Room.type_rel),
            selectinload(Room.amenity_links).selectinload(RoomAmenity.amenity),
        )
        .filter(Room.is_active.is_(True), Room.deleted_at.is_(None))
        .order_by(Room.display_order, Room.name)
    )


def _safe_google_url(value):
    if not isinstance(value, str) or not value.strip():
        return ""
    value = value.strip()
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        return ""
    if host == "maps.app.goo.gl" or host == "google.com" or host.endswith(
        ".google.com"
    ):
        return value
    return ""


class CustomerContentReadModel:
    """Request-scoped, bulk-loaded public content for Phase 3A pages."""

    def __init__(self, setting_keys=BASE_SITE_SETTING_KEYS):
        self.resort = get_default_resort()
        self.settings = {}
        self.ensure_settings(setting_keys)
        self._rooms = None

    def ensure_settings(self, keys):
        self.settings.update(get_settings(keys, resort=self.resort))

    def _setting(self, key, default=None):
        return self.settings.get(key, default)

    def rooms(self):
        if self._rooms is None:
            self._rooms = [public_room_view(room) for room in _active_room_query().all()]
        return self._rooms

    def room(self, room_id):
        model = _active_room_query().filter(Room.id == room_id).first()
        return public_room_view(model) if model else None

    def site(self, *, room_count=None):
        if room_count is None:
            room_count = len(self._rooms) if self._rooms is not None else 0
        subtitle = _text(self._setting("content.hero_subtitle"))
        subtitle = subtitle.replace("{room_count}", str(room_count))
        return {
            "resort_name": self.resort.name,
            "tagline": _text(self.resort.tagline),
            "hero_headline": _text(self._setting("content.hero_headline")),
            "hero_subtitle": subtitle,
            "hero_image": _image(
                self._setting("website.hero_image", GALLERY_PLACEHOLDER),
                alt="Pemandangan {}".format(self.resort.name),
            ),
            "introduction": {
                "title": _text(self._setting("content.resort_intro_title")),
                "body": _text(self._setting("content.resort_intro_body")),
            },
            "footer_description": _text(
                self._setting("content.footer_description")
            ),
            "whatsapp_cta_title": _text(
                self._setting("content.whatsapp_cta_title")
            ),
            "whatsapp_cta_body": _text(
                self._setting("content.whatsapp_cta_body")
            ),
        }

    def featured_rooms(self, rooms, limit=4):
        configured = self._setting("content.featured_room_codes", [])
        if isinstance(configured, list):
            by_code = {room["code"]: room for room in rooms}
            chosen = [
                by_code[code]
                for code in configured
                if isinstance(code, str) and code in by_code
            ]
            if chosen:
                return chosen[:limit]
        return rooms[:limit]

    def facilities(self):
        configured = self._setting("content.facilities", [])
        if not isinstance(configured, list):
            return []
        facilities = []
        for item in configured:
            if not isinstance(item, dict) or item.get("active", True) is False:
                continue
            name = _text(item.get("name"))
            if name:
                facilities.append(
                    {
                        "code": _text(item.get("code"), name).upper(),
                        "name": name,
                        "description": _text(item.get("description")),
                        "icon": _text(item.get("icon"), "•"),
                    }
                )
        return facilities

    def home_stats(self, room_count, facility_count):
        configured = self._setting("content.home_stats", [])
        if not isinstance(configured, list):
            return []
        sources = {"room_count": room_count, "facility_count": facility_count}
        stats = []
        for item in configured:
            if not isinstance(item, dict):
                continue
            label = _text(item.get("label"))
            value = sources.get(item.get("source"), item.get("value"))
            if label and value is not None:
                stats.append({"label": label, "value": _text(value)})
        return stats

    def gallery_items(self, rooms):
        items = []
        for room in rooms:
            for position, image in enumerate(room["images"]):
                items.append(
                    {
                        "id": "{}-{}".format(room["code"].lower(), position),
                        "category": "rooms",
                        "category_label": "Bilik",
                        "title": room["name"],
                        "caption": image["label"],
                        "image": image,
                        "room_id": room["id"],
                    }
                )
        configured = self._setting("content.gallery", [])
        if not isinstance(configured, list):
            return items
        for position, item in enumerate(configured):
            if not isinstance(item, dict) or item.get("active", True) is False:
                continue
            title = _text(item.get("title"))
            category = re.sub(
                r"[^a-z0-9_-]", "", _text(item.get("category"), "resort").lower()
            )
            if not title or not category:
                continue
            image = _image(
                item.get("path") or GALLERY_PLACEHOLDER,
                alt=_text(item.get("alt"), title),
                category=category,
                label=_text(item.get("caption"), "Gambar resort"),
            )
            image["fallback"] = GALLERY_PLACEHOLDER
            items.append(
                {
                    "id": "setting-{}".format(position),
                    "category": category,
                    "category_label": _text(
                        item.get("category_label"), category.title()
                    ),
                    "title": title,
                    "caption": _text(item.get("caption")),
                    "image": image,
                    "room_id": None,
                }
            )
        return items

    def faq_entries(self, limit=None):
        configured = self._setting("content.faq", [])
        if not isinstance(configured, list):
            return []
        entries = []
        for item in configured:
            if not isinstance(item, dict) or item.get("active", True) is False:
                continue
            question = _text(item.get("question"))
            answer = _text(item.get("answer"))
            if question and answer:
                entries.append({"question": question, "answer": answer})
        return entries[:limit] if limit is not None else entries

    def announcement(self):
        configured = self._setting("content.announcement")
        if not isinstance(configured, dict):
            return None
        message = _text(configured.get("message"))
        if configured.get("active", False) and message:
            return {
                "title": _text(configured.get("title"), "Pengumuman"),
                "message": message,
                "level": _text(configured.get("level"), "info").lower(),
            }
        return None

    def map_markers(self):
        configured = self._setting("resort.map_markers", [])
        if not isinstance(configured, list):
            return []
        markers = []
        for position, marker in enumerate(configured):
            if not isinstance(marker, dict) or marker.get("active", True) is False:
                continue
            try:
                x = float(marker["x"])
                y = float(marker["y"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (0 <= x <= 100 and 0 <= y <= 140):
                continue
            label = _text(marker.get("label"))
            if not label:
                continue
            marker_type = _text(marker.get("type"), "facility").lower()
            if marker_type not in {"room", "facility", "entrance", "activity"}:
                marker_type = "facility"
            markers.append(
                {
                    "id": _text(marker.get("id"), "marker-{}".format(position)),
                    "x": x,
                    "y": y,
                    "label": label,
                    "type": marker_type,
                    "room_code": _text(marker.get("room_code")).upper(),
                    "description": _text(marker.get("description")),
                }
            )
        return markers

    def google_maps(self):
        return {
            "embed_url": _safe_google_url(
                self._setting("contact.google_maps_embed_url", "")
            ),
            "external_url": _safe_google_url(
                self._setting("contact.google_maps_url", "")
            ),
        }

    def whatsapp(self):
        number = re.sub(r"\D", "", _text(self._setting("contact.whatsapp")))
        if not number:
            return {"number": "", "url": ""}
        message = _text(self._setting("contact.whatsapp_message"))
        return {
            "number": number,
            "url": "https://wa.me/{}?text={}".format(number, quote(message)),
        }


def get_customer_content(setting_keys=BASE_SITE_SETTING_KEYS):
    if has_request_context():
        reader = getattr(g, "_drims_customer_content", None)
        if reader is None:
            reader = CustomerContentReadModel(setting_keys)
            g._drims_customer_content = reader
        else:
            reader.ensure_settings(setting_keys)
        return reader
    return CustomerContentReadModel(setting_keys)


def gallery_categories(items):
    categories = {}
    for item in items:
        categories.setdefault(item["category"], item["category_label"])
    return categories


def paginate_gallery(items, page, per_page=GALLERY_PAGE_SIZE):
    total = len(items)
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(max(page, 1), pages)
    start = (page - 1) * per_page
    return {
        "items": items[start : start + per_page],
        "page": page,
        "pages": pages,
        "total": total,
        "has_previous": page > 1,
        "has_next": page < pages,
    }
