from datetime import date, timedelta

from drims.models import MaintenanceBlock, Room, RoomAllocation


BLOCKING_ALLOCATION_STATUSES = ("ACTIVE", "CHECKED_IN")


def validate_stay_dates(checkin_date, checkout_date, allow_past=False):
    if not checkin_date or not checkout_date:
        return "Tarikh masuk dan keluar diperlukan."
    if checkout_date <= checkin_date:
        return "Tarikh keluar mestilah selepas tarikh masuk."
    if not allow_past and checkin_date < date.today():
        return "Tarikh masuk tidak boleh sebelum hari ini."
    return None


def _allocation_overlap(room_id, checkin_date, checkout_date, exclude_booking_id=None):
    query = RoomAllocation.query.filter(
        RoomAllocation.room_id == room_id,
        RoomAllocation.status.in_(BLOCKING_ALLOCATION_STATUSES),
        RoomAllocation.start_date < checkout_date,
        RoomAllocation.end_date > checkin_date,
    )
    if exclude_booking_id:
        query = query.filter(RoomAllocation.booking_id != exclude_booking_id)
    return query


def _maintenance_overlap(room_id, checkin_date, checkout_date):
    return MaintenanceBlock.query.filter(
        MaintenanceBlock.room_id == room_id,
        MaintenanceBlock.status == "ACTIVE",
        MaintenanceBlock.start_date < checkout_date,
        MaintenanceBlock.end_date > checkin_date,
    )


def available_rooms(checkin_date, checkout_date):
    allocation_overlap = RoomAllocation.query.filter(
        RoomAllocation.room_id == Room.id,
        RoomAllocation.status.in_(BLOCKING_ALLOCATION_STATUSES),
        RoomAllocation.start_date < checkout_date,
        RoomAllocation.end_date > checkin_date,
    ).exists()
    maintenance_overlap = MaintenanceBlock.query.filter(
        MaintenanceBlock.room_id == Room.id,
        MaintenanceBlock.status == "ACTIVE",
        MaintenanceBlock.start_date < checkout_date,
        MaintenanceBlock.end_date > checkin_date,
    ).exists()
    return (
        Room.query.filter(
            Room.is_active.is_(True),
            Room.deleted_at.is_(None),
            ~allocation_overlap,
            ~maintenance_overlap,
        )
        .order_by(Room.display_order, Room.name)
        .all()
    )


def room_is_available(room_id, checkin_date, checkout_date, exclude_booking_id=None):
    return not _allocation_overlap(
        room_id, checkin_date, checkout_date, exclude_booking_id
    ).first() and not _maintenance_overlap(room_id, checkin_date, checkout_date).first()


def month_days(year, month):
    current = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    while current < end:
        yield current
        current += timedelta(days=1)


def calendar_matrix(year, month):
    days = list(month_days(year, month))
    rooms = Room.query.filter(
        Room.is_active.is_(True), Room.deleted_at.is_(None)
    ).order_by(Room.display_order, Room.name)
    rows = []
    for room in rooms:
        cells = []
        for day in days:
            next_day = day + timedelta(days=1)
            block = _maintenance_overlap(room.id, day, next_day).first()
            allocation = _allocation_overlap(room.id, day, next_day).first()
            if block:
                cells.append({"status": "MAINTENANCE", "label": block.reason})
            elif allocation:
                cells.append(
                    {
                        "status": "OCCUPIED"
                        if allocation.status == "CHECKED_IN"
                        else "RESERVED",
                        "label": allocation.booking.reference,
                        "booking": allocation.booking,
                    }
                )
            else:
                cells.append({"status": "AVAILABLE", "label": "Tersedia"})
        rows.append({"room": room, "cells": cells})
    return days, rows
