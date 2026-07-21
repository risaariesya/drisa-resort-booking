import os
import subprocess
import sys
import threading
import uuid
from datetime import date, timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.engine import make_url

from drims.cli import seed_core_data
from drims.extensions import db
from drims.models import (
    Booking,
    BookingItem,
    BookingStatusHistory,
    CleaningTask,
    MaintenanceBlock,
    PaymentTransaction,
    Resort,
    Room,
    RoomAllocation,
    Role,
    User,
)
from drims.services.availability import room_is_available
from drims.services.booking import change_booking_status, create_booking, find_booking
from drims.services.operations import (
    check_in_booking,
    check_out_booking,
    complete_cleaning,
    create_maintenance_block,
)
from drims.services.payments import record_transaction
from drims.services.permissions import PermissionDenied

from conftest import TEST_DATABASE_URL, _psycopg_url


CORE_TABLES = {
    "resorts",
    "settings",
    "users",
    "roles",
    "user_roles",
    "rooms",
    "room_types",
    "amenities",
    "room_amenities",
    "bookings",
    "booking_items",
    "booking_status_history",
    "room_allocations",
    "payment_transactions",
    "payment_status_history",
    "checkin_credentials",
    "stays",
    "room_status_events",
    "cleaning_tasks",
    "maintenance_blocks",
    "audit_logs",
}


def booking_data(room, start=None, nights=2, phone="0123456789"):
    start = start or date.today() + timedelta(days=10)
    return {
        "room_id": str(room.id),
        "guest_name": "Keluarga Ahmad",
        "guest_phone": phone,
        "guest_email": "ahmad@example.test",
        "checkin_date": start,
        "checkout_date": start + timedelta(days=nights),
        "adults": 2,
        "children": 0,
        "payment_option": "DEPOSIT",
    }


def test_empty_database_migrates_to_head():
    base = psycopg.conninfo.conninfo_to_dict(_psycopg_url(TEST_DATABASE_URL))
    database_name = "drims_migration_{}".format(uuid.uuid4().hex[:12])
    admin_options = dict(base)
    admin_options["dbname"] = "postgres"
    with psycopg.connect(autocommit=True, **admin_options) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
    migrated = dict(base)
    migrated["dbname"] = database_name
    migration_url = make_url(TEST_DATABASE_URL).set(
        database=database_name
    ).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["DATABASE_URL"] = migration_url
    result = subprocess.run(
        [sys.executable, "-m", "flask", "--app", "run.py", "db", "upgrade"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    try:
        assert result.returncode == 0, result.stdout + result.stderr
        with psycopg.connect(_psycopg_url(migration_url)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                )
            }
            assert CORE_TABLES <= tables
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "24392c63210d"
    finally:
        with psycopg.connect(autocommit=True, **admin_options) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                    sql.Identifier(database_name)
                )
            )


def test_catalog_seed_and_risa3_conflict(app):
    with app.app_context():
        assert Room.query.count() == 13
        assert {table.name for table in db.metadata.sorted_tables} == CORE_TABLES
        risa3 = Room.query.filter_by(code="RISA-3").one()
        assert risa3.data_conflict is True
        assert risa3.max_adults == 5
        assert "halaman 2" in risa3.conflict_note


def test_seed_does_not_overwrite_owner_changes(app):
    with app.app_context():
        room = Room.query.filter_by(code="RISA-1").one()
        owner = User.query.filter_by(phone="60194241064").one()
        room.nightly_rate_cents = 99900
        room.name = "Nama Pilihan Owner"
        original_hash = owner.pin_hash
        db.session.commit()
        seed_core_data()
        db.session.expire_all()
        room = Room.query.filter_by(code="RISA-1").one()
        assert room.nightly_rate_cents == 99900
        assert room.name == "Nama Pilihan Owner"
        assert User.query.filter_by(phone="60194241064").one().pin_hash == original_hash


def test_booking_snapshot_is_immutable_from_room_changes(app):
    with app.app_context():
        room = Room.query.filter_by(code="RISA-2").one()
        booking = create_booking(booking_data(room, nights=3))
        assert booking.total_cents == 48000
        room.name = "Nama Baharu"
        room.nightly_rate_cents = 77700
        db.session.commit()
        db.session.refresh(booking)
        assert booking.items[0].room_name_snapshot == "Risa 2"
        assert booking.items[0].nightly_rate_cents == 16000
        assert booking.deposit_percent_snapshot == 30
        assert booking.policy_snapshot
        assert booking.total_cents == 48000


def test_database_prevents_double_booking_and_checkout_is_exclusive(app):
    with app.app_context():
        room = Room.query.filter_by(code="RISA-4").one()
        start = date.today() + timedelta(days=20)
        first = create_booking(booking_data(room, start=start, nights=2))
        with pytest.raises(ValueError, match="baru sahaja ditempah"):
            create_booking(booking_data(room, start=start + timedelta(days=1), nights=2, phone="0133333333"))

        adjacent = create_booking(
            booking_data(room, start=first.checkout_date, nights=1, phone="0144444444")
        )
        assert adjacent.checkin_date == first.checkout_date

        resort = Resort.query.one()
        direct = Booking(
            resort_id=resort.id,
            reference="DIRECT-OVERLAP",
            customer_name_snapshot="Direct SQL",
            customer_phone_snapshot="60155555555",
            checkin_date=start,
            checkout_date=start + timedelta(days=1),
            adults=1,
            children=0,
            status="PENDING",
            payment_status="PENDING",
            payment_option="DEPOSIT",
            deposit_percent_snapshot=30,
            policy_snapshot="Snapshot",
            currency="MYR",
            total_cents=room.nightly_rate_cents,
        )
        item = BookingItem(
            booking=direct,
            room=room,
            room_name_snapshot=room.name,
            nightly_rate_cents=room.nightly_rate_cents,
            checkin_date=start,
            checkout_date=start + timedelta(days=1),
            nights=1,
            subtotal_cents=room.nightly_rate_cents,
        )
        allocation = RoomAllocation(
            booking=direct,
            booking_item=item,
            room=room,
            start_date=start,
            end_date=start + timedelta(days=1),
            status="ACTIVE",
        )
        db.session.add_all([direct, item, allocation])
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_concurrent_booking_allows_exactly_one(app):
    with app.app_context():
        room_id = Room.query.filter_by(code="RISA-5").one().id
    barrier = threading.Barrier(2)
    results = []

    def attempt(phone):
        with app.app_context():
            room = db.session.get(Room, room_id)
            barrier.wait(timeout=5)
            try:
                booking = create_booking(booking_data(room, phone=phone))
                results.append(("ok", booking.reference))
            except ValueError as exc:
                results.append(("blocked", str(exc)))
            finally:
                db.session.remove()

    threads = [
        threading.Thread(target=attempt, args=("0161111111",)),
        threading.Thread(target=attempt, args=("0162222222",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)
    assert [result[0] for result in results].count("ok") == 1
    assert [result[0] for result in results].count("blocked") == 1


def test_booking_state_machine_and_checkin_code(app, owner):
    with app.app_context():
        owner = db.session.get(User, owner)
        room = Room.query.filter_by(code="RISA-6").one()
        booking = create_booking(booking_data(room))
        with pytest.raises(ValueError, match="aliran check-in"):
            change_booking_status(booking, "CHECKED_IN", owner)
        raw_code = change_booking_status(booking, "CONFIRMED", owner)
        db.session.commit()
        assert raw_code and raw_code not in booking.credential.code_hash
        assert booking.credential.code_hint == raw_code[-4:]
        assert find_booking(raw_code) == [booking]
        assert find_booking("Keluarga Ahmad")[0] == booking
        change_booking_status(booking, "CANCELLED", owner)
        db.session.commit()
        assert room.status == "AVAILABLE"
        with pytest.raises(ValueError, match="tidak dibenarkan"):
            change_booking_status(booking, "CONFIRMED", owner)


def test_payment_deposit_full_and_refund_ledger(app, reception):
    with app.app_context():
        reception = db.session.get(User, reception)
        room = Room.query.filter_by(code="RISA-7").one()
        booking = create_booking(booking_data(room, nights=1))
        record_transaction(booking, booking.deposit_due_cents, reception)
        db.session.commit()
        assert booking.payment_status == "DEPOSIT_PAID"
        record_transaction(
            booking, booking.total_cents - booking.paid_cents, reception
        )
        db.session.commit()
        assert booking.payment_status == "FULLY_PAID"
        payment_count = PaymentTransaction.query.filter_by(booking_id=booking.id).count()
        record_transaction(booking, 1000, reception, transaction_type="REFUND")
        db.session.commit()
        assert booking.payment_status == "REFUNDED"
        assert booking.paid_cents == booking.total_cents - 1000
        assert PaymentTransaction.query.filter_by(booking_id=booking.id).count() == payment_count + 1
        transaction = booking.payments[0]
        transaction.notes = "Cubaan overwrite"
        with pytest.raises(DBAPIError):
            db.session.commit()
        db.session.rollback()


def test_owner_and_reception_permissions(app, owner, reception, customer):
    with app.app_context():
        owner = db.session.get(User, owner)
        reception = db.session.get(User, reception)
        customer = db.session.get(User, customer)
        assert owner.has_permission("security.manage")
        assert owner.has_permission("backup.restore")
        assert reception.has_permission("booking.manage")
        assert reception.has_permission("payment.record")
        assert not reception.has_permission("security.manage")
        assert not reception.has_permission("staff.manage")
        assert not reception.has_permission("room.price.manage")
        room = Room.query.filter_by(code="RISA-8").one()
        booking = create_booking(booking_data(room))
        with pytest.raises(PermissionDenied):
            record_transaction(booking, 1000, customer)


def test_checkin_checkout_and_cleaning_flow(app, reception):
    with app.app_context():
        reception = db.session.get(User, reception)
        room = Room.query.filter_by(code="RISA-9").one()
        booking = create_booking(
            booking_data(room, start=date.today(), nights=1)
        )
        code = change_booking_status(booking, "CONFIRMED", reception)
        db.session.commit()
        with pytest.raises(ValueError, match="Kod check-in"):
            check_in_booking(booking, reception, "SALAH")
        db.session.rollback()
        booking = Booking.query.filter_by(reference=booking.reference).one()
        check_in_booking(booking, reception, code)
        db.session.commit()
        assert booking.status == "CHECKED_IN"
        assert room.status == "OCCUPIED"
        assert booking.items[0].allocation.status == "CHECKED_IN"

        check_out_booking(booking, reception)
        db.session.commit()
        task = CleaningTask.query.filter_by(room_id=room.id).one()
        assert booking.status == "CHECKED_OUT"
        assert room.status == "CLEANING"
        assert task.duration_mode == "12"
        assert 11.9 <= (task.expected_complete_at - task.scheduled_at).total_seconds() / 3600 <= 12.1
        complete_cleaning(task, reception, "Selesai awal")
        db.session.commit()
        assert task.status == "COMPLETED"
        assert room.status == "AVAILABLE"


def test_maintenance_blocks_availability_and_database_overlap(app, reception):
    with app.app_context():
        reception = db.session.get(User, reception)
        room = Room.query.filter_by(code="RISA-10").one()
        start = date.today() + timedelta(days=30)
        create_maintenance_block(room, start, start + timedelta(days=3), "Cat semula", reception)
        db.session.commit()
        assert not room_is_available(room.id, start, start + timedelta(days=1))
        with pytest.raises(ValueError, match="baru sahaja ditempah"):
            create_booking(booking_data(room, start=start, nights=1))

        booking = create_booking(
            booking_data(room, start=start + timedelta(days=3), nights=1)
        )
        conflicting = MaintenanceBlock(
            room=room,
            start_date=booking.checkin_date,
            end_date=booking.checkout_date,
            status="ACTIVE",
            reason="Direct overlap",
            created_by_id=reception.id,
        )
        db.session.add(conflicting)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_public_and_owner_routes_still_run(app, client, admin_client):
    assert client.get("/").status_code == 200
    assert client.get("/tempahan").status_code == 200
    assert admin_client.get("/admin/").status_code == 200
    assert admin_client.get("/admin/rooms").status_code == 200
    assert admin_client.get("/admin/calendar").status_code == 200
    assert admin_client.get("/admin/bookings").status_code == 200
    assert admin_client.get("/admin/users").status_code == 200
    assert admin_client.get("/admin/settings").status_code == 200
