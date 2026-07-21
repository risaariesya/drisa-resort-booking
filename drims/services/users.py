from drims.extensions import db
from drims.models import Role, UserRole
from drims.models.mixins import utcnow
from drims.services.audit import audit
from drims.services.auth import RECEPTION_PERMISSIONS
from drims.services.permissions import require_permission


def assign_role(user, role_code, actor):
    require_permission(actor, "staff.manage")
    role = Role.query.filter_by(code=role_code).one_or_none()
    if role is None or not role.is_assignable:
        raise ValueError("Role tidak sah atau belum tersedia.")
    assignment = db.session.get(UserRole, (user.id, role.id))
    if assignment is None:
        assignment = UserRole(user=user, role=role, assigned_by_id=actor.id)
        db.session.add(assignment)
    else:
        assignment.revoked_at = None
        assignment.assigned_by_id = actor.id
    audit(
        "user.role_assigned",
        actor=actor,
        entity_type="user",
        entity_id=user.id,
        details={"role": role_code},
    )
    return assignment


def revoke_role(user, role_code, actor):
    require_permission(actor, "staff.manage")
    role = Role.query.filter_by(code=role_code).one_or_none()
    if role is None:
        raise ValueError("Role tidak ditemui.")
    assignment = db.session.get(UserRole, (user.id, role.id))
    if assignment is None or assignment.revoked_at is not None:
        return
    if role_code == "OWNER":
        active_owners = UserRole.query.filter_by(role_id=role.id, revoked_at=None).count()
        if active_owners <= 1:
            raise ValueError("Owner aktif terakhir tidak boleh dibuang.")
    assignment.revoked_at = utcnow()
    audit(
        "user.role_revoked",
        actor=actor,
        entity_type="user",
        entity_id=user.id,
        details={"role": role_code},
    )


def set_reception_permissions(permissions, actor):
    require_permission(actor, "staff.permissions.manage")
    allowed = set(RECEPTION_PERMISSIONS)
    requested = set(permissions or ())
    if not requested <= allowed:
        raise ValueError("Terdapat permission Reception yang tidak dikenali.")
    role = Role.query.filter_by(code="RECEPTION").one()
    role.permissions_json = sorted(requested)
    audit(
        "role.permissions_updated",
        actor=actor,
        entity_type="role",
        entity_id=role.id,
        details={"permissions": role.permissions_json},
    )
    return role
