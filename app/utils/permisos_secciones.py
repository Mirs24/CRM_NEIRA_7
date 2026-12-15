from flask import g, has_app_context, has_request_context

from app.extensions import db
from app.models import PermisoSeccion

SECCIONES_PERMISOS = {
    "dashboard": "Dashboard",
    "clientes": "Clientes",
    "seguimientos": "Seguimientos",
    "cotizaciones": "Cotizaciones y catálogo",
    "ordenes": "Órdenes de trabajo",
    "usuarios": "Usuarios",
    "reportes": "Reportes",
    "empresa": "Empresa",
    "acceso": "Acceso y equipo",
    "automatizacion": "Automatización",
    "actividad": "Actividad",
    "auditoria": "Auditoría",
}

MODULOS_POR_EMPRESA = ("cotizaciones", "ordenes")

PERMISOS_POR_CAPACIDAD = {
    "dashboard": {"view": {"dashboard.view"}, "manage": set()},
    "clientes": {
        "view": {"clients.view_own", "clients.view_all"},
        "manage": {"clients.manage_own"},
    },
    "seguimientos": {
        "view": {"followups.view"},
        "manage": {"followups.manage"},
    },
    "cotizaciones": {"view": {"quotes.view"}, "manage": {"quotes.manage"}},
    "ordenes": {"view": {"orders.view"}, "manage": {"orders.manage"}},
    "usuarios": {
        "view": {"users.view"},
        "manage": {"users.manage", "users.create", "users.edit", "users.delete"},
    },
    "reportes": {"view": {"reports.view"}, "manage": set()},
    "empresa": {
        "view": {"company.view", "billing.view", "api.view"},
        "manage": {"company.manage", "billing.manage", "api.manage"},
    },
    "acceso": {
        "view": {"access.view"},
        "manage": {"access.manage"},
    },
    "automatizacion": {
        "view": {"automation.view"},
        "manage": {"automation.manage"},
    },
    "actividad": {
        "view": {"activity.view"},
        "manage": {"activity.manage"},
    },
    "auditoria": {"view": {"company.audit"}, "manage": set()},
}

DEFAULTS_POR_ROL = {
    "superadmin": {
        section: {"view": True, "manage": True} for section in SECCIONES_PERMISOS
    },
    "admin": {
        "dashboard": {"view": True, "manage": False},
        "clientes": {"view": True, "manage": True},
        "seguimientos": {"view": True, "manage": True},
        "cotizaciones": {"view": True, "manage": True},
        "ordenes": {"view": True, "manage": True},
        "usuarios": {"view": True, "manage": True},
        "reportes": {"view": True, "manage": False},
        "empresa": {"view": True, "manage": True},
        "acceso": {"view": True, "manage": True},
        "automatizacion": {"view": True, "manage": True},
        "actividad": {"view": True, "manage": True},
        "auditoria": {"view": True, "manage": False},
    },
    "usuario": {
        "dashboard": {"view": True, "manage": False},
        "clientes": {"view": True, "manage": False},
        "seguimientos": {"view": True, "manage": False},
        "cotizaciones": {"view": True, "manage": False},
        "ordenes": {"view": True, "manage": False},
        "usuarios": {"view": False, "manage": False},
        "reportes": {"view": True, "manage": False},
        "empresa": {"view": False, "manage": False},
        "acceso": {"view": False, "manage": False},
        "automatizacion": {"view": False, "manage": False},
        "actividad": {"view": False, "manage": False},
        "auditoria": {"view": False, "manage": False},
    },
}


def _buscar_override(nivel, scope_id, rol, seccion):
    return PermisoSeccion.query.filter_by(
        nivel=nivel,
        scope_id=scope_id,
        rol=rol,
        seccion=seccion,
    ).first()


def obtener_capacidades_seccion(usuario, seccion):
    if seccion not in SECCIONES_PERMISOS:
        return {"view": False, "manage": False}
    defaults = DEFAULTS_POR_ROL.get(usuario.rol, DEFAULTS_POR_ROL["usuario"]).get(
        seccion, {"view": False, "manage": False}
    )
    if usuario.rol == "superadmin":
        return {"view": True, "manage": True}
    if not has_app_context():
        return dict(defaults)

    cache_key = (usuario.id, usuario.empresa_id, usuario.rol, seccion)
    cache = None
    if has_request_context():
        cache = getattr(g, "_capacidades_secciones", None)
        if cache is None:
            cache = g._capacidades_secciones = {}
        if cache_key in cache:
            return dict(cache[cache_key])

    if usuario.empresa_id:
        module_rule = _buscar_override("modulo", usuario.empresa_id, "", seccion)
        if module_rule is not None and module_rule.puede_ver is False:
            result = {"view": False, "manage": False}
            if cache is not None:
                cache[cache_key] = dict(result)
            return result

    global_rule = _buscar_override("global", 0, usuario.rol, seccion)
    company_rule = None
    if usuario.empresa_id:
        company_rule = _buscar_override(
            "empresa", usuario.empresa_id, usuario.rol, seccion
        )
    user_rule = None
    if usuario.empresa_id:
        user_rule = _buscar_override("usuario", usuario.id, "", seccion)

    result = {}
    for capability, attribute in (
        ("view", "puede_ver"),
        ("manage", "puede_gestionar"),
    ):
        global_value = (
            getattr(global_rule, attribute) if global_rule is not None else None
        )
        if global_rule is not None and global_rule.puede_ver is False:
            result["view"] = False
            result["manage"] = False
            continue
        if global_value is False:
            result[capability] = False
            continue

        value = None
        for rule in (user_rule, company_rule, global_rule):
            if rule is not None:
                configured = getattr(rule, attribute)
                if configured is not None:
                    value = configured
                    break
        result[capability] = defaults[capability] if value is None else value

    if result["manage"]:
        result["view"] = True
    if cache is not None:
        cache[cache_key] = dict(result)
    return result


def guardar_override_seccion(nivel, scope_id, rol, seccion, puede_ver, puede_gestionar):
    if puede_gestionar is True:
        puede_ver = True
    permiso = _buscar_override(nivel, scope_id, rol, seccion)
    if permiso is None:
        permiso = PermisoSeccion(
            nivel=nivel,
            scope_id=scope_id,
            rol=rol,
            seccion=seccion,
        )
        db.session.add(permiso)
    permiso.puede_ver = puede_ver
    permiso.puede_gestionar = puede_gestionar
    _invalidar_cache_permisos()
    return permiso


def eliminar_override_seccion(nivel, scope_id, rol, seccion):
    permiso = _buscar_override(nivel, scope_id, rol, seccion)
    if permiso:
        db.session.delete(permiso)
        _invalidar_cache_permisos()


def _invalidar_cache_permisos():
    if has_request_context():
        cache = getattr(g, "_capacidades_secciones", None)
        if cache is not None:
            cache.clear()
