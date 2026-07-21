class PermissionDenied(PermissionError):
    pass


def require_permission(actor, permission):
    if actor is None or not actor.is_active or not actor.has_permission(permission):
        raise PermissionDenied("Anda tidak mempunyai permission: {}".format(permission))
