from functools import wraps

from flask import abort, flash, redirect, url_for
from flask_login import current_user

from app.models import Cliente
from app.utils.permisos_secciones import (
    PERMISOS_POR_CAPACIDAD,
    obtener_capacidades_seccion,
)

ROLE_PERMISSIONS = {
    "superadmin": {
        "users.manage",
        "users.create",
        "users.edit",
        "users.delete",
        "company.manage",
        "company.audit",
        "global.manage_companies",
        "global.audit",
        "billing.manage",
        "api.manage",
        "reports.view",
        "clients.view_all",
    },
    "admin": {
        "users.manage",
        "users.create",
        "users.edit",
        "users.delete",
        "company.manage",
        "company.audit",
        "billing.manage",
        "api.manage",
        "access.view",
        "access.manage",
        "automation.view",
        "automation.manage",
        "activity.view",
        "activity.manage",
        "reports.view",
        "clients.view_own",
        "clients.manage_own",
    },
    "usuario": {
        "reports.view",
        "clients.view_own",
    },
}


def user_has_permission(user, permission_name):
    """Devuelve si el usuario tiene la capacidad solicitada según el rol."""
    if user is None:
        return False
    role = getattr(user, "rol", None)
    if role is None:
        return False
    if permission_name.startswith("global.") or permission_name == "clients.view_all":
        return permission_name in ROLE_PERMISSIONS.get(role, set())
    for section, capabilities in PERMISOS_POR_CAPACIDAD.items():
        for capability, permissions in capabilities.items():
            if permission_name in permissions:
                return obtener_capacidades_seccion(user, section)[capability]
    return permission_name in ROLE_PERMISSIONS.get(role, set())


def permission_required(permission_name):
    """Restringe una ruta a usuarios con capacidad efectiva en su tenant."""

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            if not user_has_permission(current_user, permission_name):
                abort(403)
            return f(*args, **kwargs)

        return decorated_function

    return decorator


def role_required(*roles):
    """
    Decorador para limitar el acceso a rutas web basado en los roles del usuario.
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            endpoint_permissions = {
                ("app.dashboard.routes", "crear_usuario"): "users.manage",
                ("app.dashboard.routes", "editar_usuario"): "users.manage",
                ("app.dashboard.routes", "eliminar_usuario"): "users.manage",
                ("app.dashboard.routes", "auditoria"): "company.audit",
                ("app.billing.routes", "gestionar_plan"): "billing.manage",
                ("app.billing.routes", "api_panel"): "api.manage",
            }
            required_permission = endpoint_permissions.get((f.__module__, f.__name__))
            allowed = current_user.rol in roles
            if required_permission:
                allowed = user_has_permission(current_user, required_permission)
            if not allowed:
                flash("Acceso denegado: No tienes permisos suficientes.", "danger")
                return redirect(url_for("dashboard.index"))
            return f(*args, **kwargs)

        return decorated_function

    return decorator


def verificar_limite_clientes(empresa):
    """
    Valida si la empresa puede crear un nuevo cliente basado en su plan y límite.
    Fix #5: Solo cuenta clientes activos (excluye los eliminados lógicamente con deleted_at).
    """
    if not empresa:
        return False
    # El plan enterprise es ilimitado
    if empresa.plan == "enterprise":
        return True

    # Solo cuenta clientes NO eliminados (soft-delete excluido)
    total_clientes = (
        Cliente.query.filter_by(empresa_id=empresa.id)
        .filter(Cliente.deleted_at.is_(None))
        .count()
    )
    return total_clientes < empresa.limite_clientes
