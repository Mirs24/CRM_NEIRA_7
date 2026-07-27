from functools import wraps

from flask import flash, redirect, url_for
from flask_login import current_user

from app.models import Cliente


def role_required(*roles):
    """
    Decorador para limitar el acceso a rutas web basado en los roles del usuario.
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            if current_user.rol not in roles:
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
