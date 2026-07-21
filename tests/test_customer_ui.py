from drims.extensions import db
from drims.models import Room
from drims.services.settings import set_setting


def test_customer_home_and_room_pages_use_database_content(app, client):
    with app.app_context():
        room = Room.query.filter_by(code="RISA-1").one()
        room_id = room.id
        room_name = room.name
        room_rate = "RM {:,.2f}".format(room.nightly_rate_cents / 100)

    home = client.get("/")
    assert home.status_code == 200
    assert room_name.encode() in home.data
    assert b"13 bilik rasmi" in home.data
    assert b"https://wa.me/60194241064" in home.data
    assert b'href="/tempahan' not in home.data
    assert b'href="/login' not in home.data
    assert b'href="/register' not in home.data

    listing = client.get("/bilik")
    assert listing.status_code == 200
    assert listing.data.count(b'class="room-card customer-room-card"') == 13
    assert b"Semua (13)" in listing.data
    assert b"Placeholder 3B" not in listing.data

    detail = client.get("/bilik/{}".format(room_id))
    assert detail.status_code == 200
    assert room_name.encode() in detail.data
    assert room_rate.encode() in detail.data
    assert "Tempahan dalam talian akan dibuka tidak lama lagi".encode() in detail.data
    assert b"disabled" in detail.data
    assert b'href="/tempahan' not in detail.data


def test_customer_content_is_driven_by_settings(app, client):
    with app.app_context():
        set_setting(
            "Content",
            "content.faq",
            [
                {
                    "question": "Adakah kolam dibuka setiap hari?",
                    "answer": "Waktu operasi tertakluk pada makluman resort.",
                    "active": True,
                }
            ],
            value_type="json",
        )
        set_setting(
            "Content",
            "content.announcement",
            {
                "title": "Makluman ujian",
                "message": "Kawasan sungai ditutup sementara.",
                "level": "warning",
                "active": True,
            },
            value_type="json",
        )
        set_setting(
            "Content",
            "content.gallery",
            [
                {
                    "title": "Kolam keluarga",
                    "caption": "Kawasan rekreasi",
                    "category": "facilities",
                    "category_label": "Kemudahan",
                    "path": "/public/images/facilities/placeholder.svg",
                    "active": True,
                }
            ],
            value_type="json",
        )
        set_setting(
            "Resort",
            "resort.map_markers",
            [
                {
                    "id": "risa-1",
                    "x": 23.5,
                    "y": 44.25,
                    "label": "Risa 1",
                    "type": "room",
                    "room_code": "RISA-1",
                    "active": True,
                },
                {
                    "id": "pool",
                    "x": 60,
                    "y": 72,
                    "label": "Kolam Mandi",
                    "type": "facility",
                    "active": True,
                },
            ],
            value_type="json",
        )
        set_setting(
            "Contact",
            "contact.google_maps_embed_url",
            "https://www.google.com/maps/embed?pb=test",
            value_type="url",
        )
        set_setting(
            "Contact",
            "contact.google_maps_url",
            "https://www.google.com/maps/place/test",
            value_type="url",
        )
        db.session.commit()

    faq = client.get("/faq")
    assert faq.status_code == 200
    assert "Adakah kolam dibuka setiap hari?".encode() in faq.data

    announcement = client.get("/pengumuman")
    assert announcement.status_code == 200
    assert "Makluman ujian".encode() in announcement.data
    assert "Kawasan sungai ditutup sementara.".encode() in announcement.data

    gallery = client.get("/galeri?kategori=facilities")
    assert gallery.status_code == 200
    assert "Kolam keluarga".encode() in gallery.data
    assert b"Risa 1" not in gallery.data

    resort_map = client.get("/peta-resort")
    assert resort_map.status_code == 200
    assert b'transform="translate(23.5 44.25)"' in resort_map.data
    assert b"Kolam Mandi" in resort_map.data

    home = client.get("/")
    assert home.status_code == 200
    assert "Makluman ujian".encode() in home.data
    assert b"https://www.google.com/maps/embed?pb=test" in home.data


def test_customer_pages_handle_unconfigured_optional_content(app, client):
    for path, expected in (
        ("/galeri", b"Risa 1"),
        ("/peta-resort", b"Marker peta belum dikonfigurasi"),
        ("/faq", b"FAQ belum diterbitkan"),
        ("/pengumuman", b"Tiada pengumuman aktif"),
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert expected in response.data


def test_room_listing_filter_and_missing_room(app, client):
    listing = client.get("/bilik?jenis=Standard%20Room")
    assert listing.status_code == 200
    assert b"Standard Room" in listing.data
    assert listing.data.count(b'class="room-card customer-room-card"') > 0

    missing = client.get("/bilik/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
