import json
import os
import re
from pathlib import Path

import click
from flask import current_app
from sqlalchemy import inspect

from drims.extensions import db
from drims.models import (
    Amenity,
    Resort,
    Role,
    Room,
    RoomAmenity,
    RoomType,
    Setting,
    User,
    UserRole,
)
from drims.services.auth import RECEPTION_PERMISSIONS, hash_pin, normalize_phone, valid_pin
from drims.services.settings import set_setting


DEFAULT_SETTINGS = (
    ("Booking", "booking.deposit_percent", 30, "integer", False),
    (
        "Booking",
        "booking.policy",
        "Tempahan tertakluk pada polisi pembatalan dan operasi D'Risa yang berkuat kuasa semasa tempahan.",
        "string",
        False,
    ),
    ("Operations", "operations.cleaning_duration", "12", "string", False),
    ("Contact", "contact.whatsapp", "60194241064", "string", False),
    (
        "Contact",
        "contact.whatsapp_message",
        "Assalamualaikum, saya ingin bertanya tentang D'Risa Impiana Resort.",
        "string",
        False,
    ),
    ("Contact", "contact.google_maps_embed_url", "", "url", False),
    ("Contact", "contact.google_maps_url", "", "url", False),
    (
        "Website",
        "website.hero_image",
        "/public/images/gallery/placeholder.svg",
        "path",
        False,
    ),
    (
        "Website",
        "website.map_image",
        "/public/images/facilities/placeholder.svg",
        "path",
        False,
    ),
    (
        "Content",
        "content.hero_headline",
        "Percutian impian dalam suasana kampung damai",
        "string",
        False,
    ),
    (
        "Content",
        "content.hero_subtitle",
        "Terokai {room_count} bilik rasmi dan kemudahan mesra keluarga.",
        "string",
        False,
    ),
    (
        "Content",
        "content.resort_intro_title",
        "Percutian keluarga dalam suasana damai",
        "string",
        False,
    ),
    (
        "Content",
        "content.resort_intro_body",
        "D'Risa Impiana menghimpunkan penginapan keluarga, ruang santai dan kemudahan resort dalam suasana yang ringkas dan mesra.",
        "string",
        False,
    ),
    (
        "Content",
        "content.footer_description",
        "Penginapan mesra keluarga dalam suasana yang ringkas dan damai.",
        "string",
        False,
    ),
    (
        "Content",
        "content.whatsapp_cta_title",
        "Hubungi D'Risa melalui WhatsApp",
        "string",
        False,
    ),
    (
        "Content",
        "content.whatsapp_cta_body",
        "Dapatkan maklumat resort terus daripada pasukan kami.",
        "string",
        False,
    ),
    (
        "Content",
        "content.featured_room_codes",
        ["RISA-1", "RISA-2", "RISA-3", "RISA-4"],
        "json",
        False,
    ),
    (
        "Content",
        "content.home_stats",
        [
            {"source": "room_count", "label": "Bilik rasmi"},
            {"source": "facility_count", "label": "Kemudahan utama"},
            {"value": "100%", "label": "Mesra keluarga"},
        ],
        "json",
        False,
    ),
    (
        "Content",
        "content.facilities",
        [
            {
                "code": "POOL",
                "name": "Kolam Mandi",
                "description": "Ruang riadah air untuk keluarga.",
                "icon": "≈",
                "active": True,
            },
            {
                "code": "RIVER",
                "name": "Tepi Sungai",
                "description": "Suasana sungai yang menjadi identiti kawasan resort.",
                "icon": "⌁",
                "active": True,
            },
            {
                "code": "CAFE_GAZEBO",
                "name": "Cafe & Gazebo",
                "description": "Ruang santai dan berkumpul bersama keluarga.",
                "icon": "☕",
                "active": True,
            },
            {
                "code": "FLYING_FOX",
                "name": "Aktiviti Lasak",
                "description": "Kawasan aktiviti untuk pengalaman yang lebih mencabar.",
                "icon": "↗",
                "active": True,
            },
            {
                "code": "SURAU",
                "name": "Surau",
                "description": "Kemudahan ibadah di dalam kawasan resort.",
                "icon": "◈",
                "active": True,
            },
            {
                "code": "KELULUT",
                "name": "Madu Kelulut",
                "description": "Kawasan madu kelulut dalam persekitaran resort.",
                "icon": "✦",
                "active": True,
            },
        ],
        "json",
        False,
    ),
    ("Content", "content.gallery", [], "json", False),
    ("Content", "content.faq", [], "json", False),
    (
        "Content",
        "content.announcement",
        {"active": False, "title": "", "message": "", "level": "info"},
        "json",
        False,
    ),
    ("Resort", "resort.map_markers", [], "json", False),
)


def _code(value):
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


def _seed_resort():
    resort = Resort.query.filter_by(code="DRISA").first()
    if resort is None:
        resort = Resort(
            code="DRISA",
            name="D'Risa Impiana Resort",
            tagline="Resort & Santuari Damai",
            timezone="Asia/Kuala_Lumpur",
            currency="MYR",
            is_active=True,
        )
        db.session.add(resort)
        db.session.flush()
    return resort


def _seed_roles():
    definitions = (
        ("OWNER", "Owner", ["*"], True),
        (
            "RECEPTION",
            "Reception",
            list(RECEPTION_PERMISSIONS),
            True,
        ),
        ("CUSTOMER", "Customer", [], False),
    )
    roles = {}
    for code, name, permissions, assignable in definitions:
        role = Role.query.filter_by(code=code).first()
        if role is None:
            role = Role(
                code=code,
                name=name,
                permissions_json=permissions,
                is_system=True,
                is_assignable=assignable,
            )
            db.session.add(role)
        roles[code] = role
    db.session.flush()
    return roles


def _seed_rooms(resort):
    config_path = Path(current_app.root_path) / "data" / "rooms.json"
    room_configs = json.loads(config_path.read_text(encoding="utf-8"))
    for order, item in enumerate(room_configs, start=1):
        type_code = _code(item["room_type"])
        room_type = RoomType.query.filter_by(
            resort_id=resort.id, code=type_code
        ).first()
        if room_type is None:
            room_type = RoomType(
                resort_id=resort.id,
                code=type_code,
                name=item["room_type"],
                max_adults=item["max_adults"],
                max_children=item.get("max_children", 0),
                display_order=order,
            )
            db.session.add(room_type)
            db.session.flush()

        room = Room.query.filter_by(resort_id=resort.id, code=item["code"]).first()
        if room is None:
            room = Room(
                resort_id=resort.id,
                type_rel=room_type,
                code=item["code"],
                name=item["name"],
                nightly_rate_cents=item["nightly_rate_cents"],
                currency=resort.currency,
                beds=item["beds"],
                toilet_type=item["toilet_type"],
                max_adults=item["max_adults"],
                max_children=item.get("max_children", 0),
                data_conflict=item.get("data_conflict", False),
                conflict_note=item.get("conflict_note"),
                source_reference=item.get("source_reference"),
                display_order=order,
                is_active=True,
            )
            db.session.add(room)
            db.session.flush()

        for feature in item.get("features", []):
            amenity_code = _code(feature)
            amenity = Amenity.query.filter_by(
                resort_id=resort.id, code=amenity_code
            ).first()
            if amenity is None:
                amenity = Amenity(
                    resort_id=resort.id, code=amenity_code, name=feature
                )
                db.session.add(amenity)
                db.session.flush()
            if db.session.get(RoomAmenity, (room.id, amenity.id)) is None:
                db.session.add(RoomAmenity(room=room, amenity=amenity))


def _seed_settings(resort):
    for section, key, value, value_type, is_secret in DEFAULT_SETTINGS:
        if Setting.query.filter_by(resort_id=resort.id, key=key).first() is None:
            set_setting(section, key, value, value_type, is_secret)


def _seed_owner(owner_role):
    phone = normalize_phone(os.environ.get("ADMIN_PHONE", "0194241064"))
    pin = os.environ.get("ADMIN_PIN", "123456")
    if not valid_pin(pin):
        raise click.ClickException("ADMIN_PIN mesti mengandungi 4 hingga 12 digit.")
    owner = User.query.filter_by(phone=phone).first()
    if owner is None:
        owner = User(
            name=os.environ.get("ADMIN_NAME", "Owner D'Risa"),
            phone=phone,
            email=os.environ.get("ADMIN_EMAIL") or None,
            pin_hash=hash_pin(pin),
        )
        db.session.add(owner)
        db.session.flush()
        click.echo("Akaun Owner pertama dicipta untuk telefon {}.".format(phone))
    assignment = db.session.get(UserRole, (owner.id, owner_role.id))
    if assignment is None:
        db.session.add(UserRole(user=owner, role=owner_role))
    return owner


def seed_core_data():
    if not inspect(db.engine).has_table("resorts"):
        raise click.ClickException(
            "Skema belum tersedia. Jalankan `flask db upgrade` sebelum seed."
        )
    resort = _seed_resort()
    roles = _seed_roles()
    _seed_settings(resort)
    _seed_rooms(resort)
    _seed_owner(roles["OWNER"])
    db.session.commit()


def register_commands(app):
    @app.cli.command("init-db")
    def init_db_command():
        """Explain the migration-only schema workflow."""
        raise click.ClickException(
            "db.create_all() tidak digunakan. Jalankan `flask db upgrade`."
        )

    @app.cli.command("seed")
    def seed_command():
        """Insert missing official core data without overwriting Owner changes."""
        seed_core_data()
        click.echo("Data asas DRIMS telah dimasukkan tanpa menimpa data sedia ada.")
