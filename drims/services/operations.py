from datetime import date, timedelta

from drims.extensions import db
from drims.models import (
    CleaningTask,
    MaintenanceBlock,
    RoomAllocation,
    RoomStatusEvent,
    Stay,
)
from drims.models.mixins import utcnow
from drims.services.audit import audit
from drims.services.availability import BLOCKING_ALLOCATION_STATUSES
from drims.services.booking import (
    _lock_room,
    _record_transition,
    verify_checkin_code,
)
from drims.services.permissions import require_permission
from drims.services.settings import get_setting


ROOM_TRANSITIONS = {
    "AVAILABLE": {"RESERVED", "MAINTENANCE"},
    "RESERVED": {"AVAILABLE", "OCCUPIED", "MAINTENANCE"},
    "OCCUPIED": {"CLEANING"},
    "CLEANING": {"AVAILABLE", "RESERVED", "MAINTENANCE"},
    "MAINTENANCE": {"AVAILABLE", "RESERVED"},
}


def transition_room_status(room, new_status, actor, booking=None, reason=None):
    require_permission(actor, "room.status.manage")
    old_status = room.status
    if old_status == new_status:
        return
    if new_status not in ROOM_TRANSITIONS.get(old_status, set()):
        raise ValueError(
            "Transition bilik {} ke {} tidak dibenarkan.".format(old_status, new_status)
        )
    room.status = new_status
    db.session.add(
        RoomStatusEvent(
            room=room,
            booking_id=booking.id if booking else None,
            from_status=old_status,
            to_status=new_status,
            reason=reason,
            changed_by_id=actor.id,
        )
    )
    audit(
        "room.status_changed",
        actor=actor,
        entity_type="room",
        entity_id=room.id,
        details={"from": old_status, "to": new_status, "reason": reason},
    )


def check_in_booking(booking, actor, raw_code):
    require_permission(actor, "checkin.manage")
    if booking.status != "CONFIRMED":
        raise ValueError("Hanya tempahan Confirmed boleh check-in.")
    if not verify_checkin_code(booking, raw_code):
        raise ValueError("Kod check-in tidak sah atau telah dikunci.")

    now = utcnow()
    for item in booking.items:
        allocation = item.allocation
        if not allocation or allocation.status != "ACTIVE":
            raise ValueError("Allocation bilik tidak aktif.")
        allocation.status = "CHECKED_IN"
        db.session.add(
            Stay(
                booking=booking,
                booking_item=item,
                room=item.room,
                status="CHECKED_IN",
                checked_in_at=now,
                checked_in_by_id=actor.id,
            )
        )
        transition_room_status(
            item.room,
            "OCCUPIED",
            actor,
            booking=booking,
            reason="Pelanggan check-in.",
        )
    booking.credential.used_at = now
    booking.credential.used_by_id = actor.id
    _record_transition(booking, "CHECKED_IN", actor, "Check-in disahkan.")
    audit(
        "stay.checked_in",
        actor=actor,
        entity_type="booking",
        entity_id=booking.id,
    )
    return booking


def _cleaning_duration_mode():
    value = str(get_setting("operations.cleaning_duration", "12")).upper()
    return value if value in {"6", "12", "24", "48", "MANUAL"} else "12"


def check_out_booking(booking, actor):
    require_permission(actor, "checkout.manage")
    if booking.status != "CHECKED_IN":
        raise ValueError("Hanya tempahan Checked-in boleh check-out.")
    now = utcnow()
    duration_mode = _cleaning_duration_mode()
    for item in booking.items:
        stay = Stay.query.filter_by(booking_item_id=item.id).one_or_none()
        if not stay or stay.status != "CHECKED_IN":
            raise ValueError("Rekod penginapan aktif tidak ditemui.")
        stay.status = "CHECKED_OUT"
        stay.checked_out_at = now
        stay.checked_out_by_id = actor.id
        item.allocation.status = "COMPLETED"
        transition_room_status(
            item.room,
            "CLEANING",
            actor,
            booking=booking,
            reason="Pelanggan check-out; menunggu pembersihan.",
        )
        expected = (
            None
            if duration_mode == "MANUAL"
            else now + timedelta(hours=int(duration_mode))
        )
        db.session.add(
            CleaningTask(
                room=item.room,
                stay=stay,
                status="PENDING",
                duration_mode=duration_mode,
                scheduled_at=now,
                expected_complete_at=expected,
            )
        )
    _record_transition(booking, "CHECKED_OUT", actor, "Check-out disahkan.")
    audit(
        "stay.checked_out",
        actor=actor,
        entity_type="booking",
        entity_id=booking.id,
    )
    return booking


def complete_cleaning(task, actor, notes=None):
    require_permission(actor, "cleaning.manage")
    if task.status not in {"PENDING", "IN_PROGRESS"}:
        raise ValueError("Tugasan cleaning ini tidak aktif.")
    task.status = "COMPLETED"
    task.completed_at = utcnow()
    task.completed_by_id = actor.id
    task.notes = notes or task.notes

    today = date.today()
    maintenance = MaintenanceBlock.query.filter(
        MaintenanceBlock.room_id == task.room_id,
        MaintenanceBlock.status == "ACTIVE",
        MaintenanceBlock.start_date <= today,
        MaintenanceBlock.end_date > today,
    ).first()
    allocation = RoomAllocation.query.filter(
        RoomAllocation.room_id == task.room_id,
        RoomAllocation.status.in_(BLOCKING_ALLOCATION_STATUSES),
    ).first()
    target = "MAINTENANCE" if maintenance else "RESERVED" if allocation else "AVAILABLE"
    transition_room_status(
        task.room,
        target,
        actor,
        reason="Pembersihan selesai lebih awal atau mengikut jadual.",
    )
    audit(
        "cleaning.completed",
        actor=actor,
        entity_type="cleaning_task",
        entity_id=task.id,
    )
    return task


def create_maintenance_block(room, start_date, end_date, reason, actor):
    require_permission(actor, "room.status.manage")
    if not start_date or not end_date or end_date <= start_date:
        raise ValueError("Julat tarikh maintenance tidak sah.")
    _lock_room(room.id)
    overlap = RoomAllocation.query.filter(
        RoomAllocation.room_id == room.id,
        RoomAllocation.status.in_(BLOCKING_ALLOCATION_STATUSES),
        RoomAllocation.start_date < end_date,
        RoomAllocation.end_date > start_date,
    ).first()
    if overlap:
        raise ValueError("Maintenance bertindih dengan tempahan aktif.")
    block = MaintenanceBlock(
        room=room,
        start_date=start_date,
        end_date=end_date,
        status="ACTIVE",
        reason=reason or "Maintenance",
        created_by_id=actor.id,
    )
    db.session.add(block)
    db.session.flush()
    today = date.today()
    if start_date <= today < end_date and room.status != "MAINTENANCE":
        transition_room_status(
            room, "MAINTENANCE", actor, reason="Maintenance aktif."
        )
    audit(
        "maintenance.created",
        actor=actor,
        entity_type="maintenance_block",
        entity_id=block.id,
        details={"room_id": str(room.id), "start": start_date, "end": end_date},
    )
    return block
