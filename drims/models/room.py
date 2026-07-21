from types import SimpleNamespace

from sqlalchemy.dialects.postgresql import JSONB

from drims.extensions import db
from drims.models.enums import ROOM_STATUSES
from drims.models.mixins import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class RoomType(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "room_types"

    resort_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("resorts.id"), nullable=False, index=True
    )
    code = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    max_adults = db.Column(db.SmallInteger, nullable=False, default=2)
    max_children = db.Column(db.SmallInteger, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)

    rooms = db.relationship("Room", back_populates="type_rel")

    __table_args__ = (
        db.UniqueConstraint("resort_id", "code", name="uq_room_types_resort_code"),
        db.CheckConstraint("max_adults > 0", name="ck_room_types_positive_adults"),
        db.CheckConstraint(
            "max_children >= 0", name="ck_room_types_nonnegative_children"
        ),
    )


class Room(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "rooms"

    resort_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("resorts.id"), nullable=False, index=True
    )
    room_type_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("room_types.id"), nullable=False, index=True
    )
    code = db.Column(db.String(32), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    nightly_rate_cents = db.Column(db.BigInteger, nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="MYR")
    beds = db.Column(db.String(255), nullable=False)
    toilet_type = db.Column(db.String(40), nullable=False)
    max_adults = db.Column(db.SmallInteger, nullable=False)
    max_children = db.Column(db.SmallInteger, nullable=False, default=0)
    description = db.Column(db.Text)
    status = db.Column(
        db.String(20), nullable=False, default="AVAILABLE", index=True
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    data_conflict = db.Column(db.Boolean, nullable=False, default=False)
    conflict_note = db.Column(db.Text)
    source_reference = db.Column(db.String(255))
    image_front_path = db.Column(
        db.String(500),
        nullable=False,
        default="/public/images/rooms/placeholder.svg",
    )
    image_side_path = db.Column(
        db.String(500),
        nullable=False,
        default="/public/images/rooms/placeholder.svg",
    )
    image_back_path = db.Column(
        db.String(500),
        nullable=False,
        default="/public/images/rooms/placeholder.svg",
    )
    image_toilet_path = db.Column(
        db.String(500),
        nullable=False,
        default="/public/images/rooms/placeholder.svg",
    )

    type_rel = db.relationship("RoomType", back_populates="rooms")
    amenity_links = db.relationship(
        "RoomAmenity", back_populates="room", cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint("resort_id", "code", name="uq_rooms_resort_code"),
        db.CheckConstraint(
            f"status IN {ROOM_STATUSES}", name="ck_rooms_valid_status"
        ),
        db.CheckConstraint(
            "nightly_rate_cents >= 0", name="ck_rooms_nonnegative_rate"
        ),
        db.CheckConstraint("max_adults > 0", name="ck_rooms_positive_adults"),
        db.CheckConstraint(
            "max_children >= 0", name="ck_rooms_nonnegative_children"
        ),
    )

    @property
    def nightly_rate(self):
        return self.nightly_rate_cents / 100

    @property
    def room_type(self):
        return self.type_rel.name if self.type_rel else ""

    @property
    def features(self):
        return [link.amenity.name for link in self.amenity_links if link.amenity]

    @property
    def images(self):
        """Compatibility view until room/gallery media is introduced in a later phase."""
        paths = (
            ("front", self.image_front_path),
            ("bed", self.image_side_path),
            ("toilet", self.image_toilet_path),
            ("room", self.image_back_path),
        )
        return [
            SimpleNamespace(
                category=category,
                path=path,
                alt_text=f"{self.name} - {category}",
                is_active=True,
            )
            for category, path in paths
            if path
        ]


class Amenity(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "amenities"

    resort_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("resorts.id"), nullable=False, index=True
    )
    code = db.Column(db.String(60), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    icon = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    room_links = db.relationship(
        "RoomAmenity", back_populates="amenity", cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint("resort_id", "code", name="uq_amenities_resort_code"),
    )


class RoomAmenity(db.Model):
    __tablename__ = "room_amenities"

    room_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True
    )
    amenity_id = db.Column(
        db.Uuid(as_uuid=True),
        db.ForeignKey("amenities.id", ondelete="CASCADE"),
        primary_key=True,
    )
    details_json = db.Column(JSONB, nullable=False, default=dict)

    room = db.relationship("Room", back_populates="amenity_links")
    amenity = db.relationship("Amenity", back_populates="room_links")
