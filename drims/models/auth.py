from sqlalchemy.dialects.postgresql import JSONB
from drims.extensions import db
from drims.models.mixins import (
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    utcnow,
)


class User(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "users"

    name = db.Column(db.String(160), nullable=False)
    phone = db.Column(db.String(32), nullable=False)
    email = db.Column(db.String(255), nullable=True)
    pin_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    failed_login_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True), nullable=True)
    recovery_available = db.Column(db.Boolean, nullable=False, default=False)
    pin_changed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    role_assignments = db.relationship(
        "UserRole",
        foreign_keys="UserRole.user_id",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        db.Index(
            "uq_users_phone_active",
            "phone",
            unique=True,
            postgresql_where=db.text("deleted_at IS NULL"),
        ),
        db.Index(
            "uq_users_email_active",
            db.func.lower(email),
            unique=True,
            postgresql_where=db.text("email IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    @property
    def role_codes(self):
        return {
            assignment.role.code
            for assignment in self.role_assignments
            if assignment.revoked_at is None
        }

    @property
    def role(self):
        if "OWNER" in self.role_codes:
            return "OWNER"
        if "RECEPTION" in self.role_codes:
            return "RECEPTION"
        return "CUSTOMER"

    @property
    def is_owner(self):
        return "OWNER" in self.role_codes

    @property
    def is_admin(self):
        # Compatibility with current templates: Fasa 2 has no ADMIN role.
        return self.is_owner

    @property
    def is_staff(self):
        return bool(self.role_codes & {"OWNER", "RECEPTION"})

    def has_permission(self, permission):
        if self.is_owner:
            return True
        return any(
            assignment.role.has_permission(permission)
            for assignment in self.role_assignments
            if assignment.revoked_at is None
        )


class Role(UUIDPrimaryKeyMixin, TimestampMixin, db.Model):
    __tablename__ = "roles"

    code = db.Column(db.String(32), nullable=False, unique=True)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    permissions_json = db.Column(JSONB, nullable=False, default=list)
    is_system = db.Column(db.Boolean, nullable=False, default=True)
    is_assignable = db.Column(db.Boolean, nullable=False, default=True)

    assignments = db.relationship("UserRole", back_populates="role")

    def has_permission(self, permission):
        permissions = self.permissions_json or []
        return "*" in permissions or permission in permissions


class UserRole(TimestampMixin, db.Model):
    __tablename__ = "user_roles"

    user_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("roles.id", ondelete="RESTRICT"), primary_key=True
    )
    assigned_by_id = db.Column(
        db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    revoked_at = db.Column(db.DateTime(timezone=True), nullable=True)

    user = db.relationship("User", foreign_keys=[user_id], back_populates="role_assignments")
    role = db.relationship("Role", back_populates="assignments")
    assigned_by = db.relationship("User", foreign_keys=[assigned_by_id])

    __table_args__ = (db.Index("ix_user_roles_role_active", "role_id", "revoked_at"),)
