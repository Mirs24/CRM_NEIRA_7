import hashlib
import logging
import secrets
from datetime import datetime, timezone

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app.models import (
    AvisoSistema,
    ConfiguracionAutomatizacionEmpresa,
    Empresa,
    PermisoSeccion,
    Usuario,
    db,
)
from app.utils.auditoria import registrar_auditoria
from app.utils.avisos import avisos_locales_habilitados
from app.utils.permisos_secciones import (
    SECCIONES_PERMISOS,
    eliminar_override_seccion,
    guardar_override_seccion,
    obtener_capacidades_seccion,
)
from app.utils.permissions import (
    permission_required,
    role_required,
    user_has_permission,
)
from app.utils.seguimientos_acceso import (
    POLITICAS_SEGUIMIENTOS,
    obtener_politica_global,
)

logger = logging.getLogger(__name__)

billing_bp = Blueprint("billing", __name__, url_prefix="/billing")
AVISO_MAX_CARACTERES = 300
AVISO_DURACIONES = {0, 5, 10}
ESTRATEGIAS_ASIGNACION = {
    "menos_pendientes": "Asignar a quien tenga menos tareas pendientes",
    "rotacion": "Rotar entre los usuarios de la empresa",
}


@billing_bp.route("/gestion")
@login_required
@role_required("admin")
def centro_gestion_empresa():
    empresa_id = current_user.empresa_id
    if not empresa_id:
        abort(403)
    if not any(
        user_has_permission(current_user, permiso)
        for permiso in (
            "company.manage",
            "access.manage",
            "automation.manage",
            "activity.manage",
            "company.audit",
        )
    ):
        abort(403)

    grupos = {
        "Empresa": {
            "descripcion": "Plan y herramientas de integración",
            "categoria": "empresa",
            "acciones": [],
        },
        "Acceso y equipo": {
            "descripcion": "Permisos y políticas de acceso para tu personal",
            "categoria": "acceso",
            "acciones": [],
        },
        "Automatización": {
            "descripcion": "Reglas para distribuir automáticamente nuevas tareas",
            "categoria": "automatizacion",
            "acciones": [],
        },
        "Actividad": {
            "descripcion": "Avisos internos para el personal",
            "categoria": "actividad",
            "acciones": [],
        },
        "Auditoría": {
            "descripcion": "Registro de las acciones realizadas en tu empresa",
            "categoria": "auditoria",
            "acciones": [],
        },
    }

    acciones = [
        (
            "billing.manage",
            "Empresa",
            "Suscripción y plan",
            "Consulta o administra el plan y los límites de tu empresa.",
            "⚙️",
            url_for("billing.gestionar_plan"),
            "Administrar plan",
        ),
        (
            "api.manage",
            "Empresa",
            "Configuración API",
            "Gestiona el acceso de tu empresa a la API REST.",
            "🔑",
            url_for("billing.api_panel"),
            "Configurar API",
        ),
        (
            "access.manage",
            "Acceso y equipo",
            "Acceso a seguimientos",
            "Define quién puede consultar y gestionar seguimientos de tu empresa.",
            "🔎",
            url_for("billing.configurar_acceso_seguimientos"),
            "Configurar acceso",
        ),
        (
            "access.manage",
            "Acceso y equipo",
            "Permisos por sección",
            "Administra permisos del equipo y ajustes individuales de usuarios.",
            "🛡️",
            url_for("billing.configurar_permisos_secciones"),
            "Administrar permisos",
        ),
        (
            "automation.manage",
            "Automatización",
            "Asignación automática",
            "Elige cómo distribuir las nuevas tareas sin responsable entre usuarios de tu empresa.",
            "⚖️",
            url_for("billing.configurar_asignacion_automatica"),
            "Configurar asignación",
        ),
        (
            "activity.manage",
            "Actividad",
            "Aviso al personal",
            "Publica y administra mensajes internos para el personal de tu empresa.",
            "📣",
            url_for("billing.avisos_empresa"),
            "Administrar avisos",
        ),
        (
            "company.audit",
            "Auditoría",
            "Auditoría de empresa",
            "Consulta las acciones registradas para tu organización.",
            "📜",
            url_for("dashboard.auditoria"),
            "Ver auditoría",
        ),
    ]

    for permiso, grupo, titulo, descripcion, icono, enlace, etiqueta in acciones:
        if permiso and not user_has_permission(current_user, permiso):
            continue
        if titulo == "Aviso al personal" and not avisos_locales_habilitados(empresa_id):
            continue
        grupos[grupo]["acciones"].append(
            {
                "titulo": titulo,
                "descripcion": descripcion,
                "icono": icono,
                "categoria": grupos[grupo]["categoria"],
                "url": enlace,
                "accion": etiqueta,
            }
        )

    secciones = [
        {"titulo": titulo, **grupo}
        for titulo, grupo in grupos.items()
        if grupo["acciones"]
    ]
    return render_template(
        "billing/centro_gestion_empresa.html",
        secciones=secciones,
        empresa=current_user.empresa,
    )


@billing_bp.route("/automatizacion/asignacion", methods=["GET", "POST"])
@login_required
@role_required("admin")
@permission_required("automation.manage")
def configurar_asignacion_automatica():
    empresa_id = current_user.empresa_id
    if not empresa_id:
        abort(403)

    configuracion = db.session.get(ConfiguracionAutomatizacionEmpresa, empresa_id)
    estrategia_actual = (
        configuracion.estrategia_asignacion if configuracion else "menos_pendientes"
    )
    if request.method == "POST":
        estrategia = request.form.get("estrategia_asignacion", "")
        if estrategia not in ESTRATEGIAS_ASIGNACION:
            flash("Selecciona una estrategia de asignación válida.", "danger")
            return redirect(url_for("billing.configurar_asignacion_automatica"))

        if configuracion is None:
            configuracion = ConfiguracionAutomatizacionEmpresa(
                empresa_id=empresa_id,
                estrategia_asignacion=estrategia,
            )
            db.session.add(configuracion)
        else:
            configuracion.estrategia_asignacion = estrategia
        configuracion.actualizado_en = datetime.now(timezone.utc)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception(
                "No se pudo actualizar la estrategia de asignación para empresa %s",
                empresa_id,
            )
            flash("No se pudo guardar la estrategia de asignación.", "danger")
            return redirect(url_for("billing.configurar_asignacion_automatica"))

        registrar_auditoria(
            f"Configuró asignación automática de tareas: {estrategia}",
            empresa_id=empresa_id,
        )
        flash("Estrategia de asignación automática actualizada.", "success")
        return redirect(url_for("billing.configurar_asignacion_automatica"))

    return render_template(
        "billing/asignacion_automatica.html",
        empresa=current_user.empresa,
        estrategia_actual=estrategia_actual,
        estrategias=ESTRATEGIAS_ASIGNACION,
    )


@billing_bp.route("/avisos", methods=["GET", "POST"])
@login_required
@role_required("admin")
@permission_required("activity.manage")
def avisos_empresa():
    empresa_id = current_user.empresa_id
    if not empresa_id or not avisos_locales_habilitados(empresa_id):
        abort(403)

    if request.method == "POST":
        mensaje = request.form.get("mensaje", "", type=str).strip()
        duracion = request.form.get("duracion_segundos", type=int)
        if not mensaje or len(mensaje) > AVISO_MAX_CARACTERES:
            flash("El mensaje debe tener entre 1 y 300 caracteres.", "danger")
            return redirect(url_for("billing.avisos_empresa"))
        if duracion not in AVISO_DURACIONES:
            flash("Selecciona 5 segundos, 10 segundos o permanente.", "danger")
            return redirect(url_for("billing.avisos_empresa"))

        try:
            AvisoSistema.query.filter_by(
                audiencia="empresa", empresa_id=empresa_id, activo=True
            ).update({"activo": False}, synchronize_session=False)
            aviso = AvisoSistema(
                audiencia="empresa",
                empresa_id=empresa_id,
                mensaje=mensaje,
                duracion_segundos=duracion,
                creado_por_id=current_user.id,
            )
            db.session.add(aviso)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception(
                "No se pudo publicar aviso local para empresa %s", empresa_id
            )
            flash("No se pudo publicar el aviso para tu empresa.", "danger")
            return redirect(url_for("billing.avisos_empresa"))
        registrar_auditoria(
            "Publicó un aviso interno para su empresa", empresa_id=empresa_id
        )
        flash("Aviso publicado para el personal de tu empresa.", "success")
        return redirect(url_for("billing.avisos_empresa"))

    aviso_activo = (
        AvisoSistema.query.filter_by(
            audiencia="empresa", empresa_id=empresa_id, activo=True
        )
        .order_by(AvisoSistema.fecha_creacion.desc())
        .first()
    )
    return render_template(
        "admin/avisos.html",
        aviso_activo=aviso_activo,
        audiencia="empresa",
        accion=url_for("billing.avisos_empresa"),
    )


@billing_bp.route("/avisos/desactivar", methods=["POST"])
@login_required
@role_required("admin")
@permission_required("activity.manage")
def desactivar_aviso_empresa():
    empresa_id = current_user.empresa_id
    if not empresa_id or not avisos_locales_habilitados(empresa_id):
        abort(403)

    aviso = AvisoSistema.query.filter_by(
        audiencia="empresa", empresa_id=empresa_id, activo=True
    ).first()
    if aviso:
        aviso.activo = False
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception(
                "No se pudo desactivar aviso local para empresa %s", empresa_id
            )
            flash("No se pudo desactivar el aviso de tu empresa.", "danger")
            return redirect(url_for("billing.avisos_empresa"))
        registrar_auditoria(
            "Desactivó el aviso interno de su empresa", empresa_id=empresa_id
        )
        flash("Aviso de empresa desactivado.", "success")
    else:
        flash("No hay un aviso local activo.", "info")
    return redirect(url_for("billing.avisos_empresa"))


@billing_bp.route("/avisos/reenviar", methods=["POST"])
@login_required
@role_required("admin")
@permission_required("activity.manage")
def reenviar_aviso_empresa():
    empresa_id = current_user.empresa_id
    if not empresa_id or not avisos_locales_habilitados(empresa_id):
        abort(403)

    actual = (
        AvisoSistema.query.filter_by(
            audiencia="empresa", empresa_id=empresa_id, activo=True
        )
        .order_by(AvisoSistema.fecha_creacion.desc())
        .first()
    )
    if not actual:
        flash("No hay un aviso local activo para volver a enviar.", "info")
        return redirect(url_for("billing.avisos_empresa"))

    try:
        actual.activo = False
        db.session.add(
            AvisoSistema(
                audiencia="empresa",
                empresa_id=empresa_id,
                mensaje=actual.mensaje,
                duracion_segundos=actual.duracion_segundos,
                creado_por_id=current_user.id,
            )
        )
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("No se pudo reenviar aviso local para empresa %s", empresa_id)
        flash("No se pudo reenviar el aviso de tu empresa.", "danger")
        return redirect(url_for("billing.avisos_empresa"))
    registrar_auditoria("Reenvió el aviso interno a su empresa", empresa_id=empresa_id)
    flash("Aviso enviado nuevamente al personal de tu empresa.", "success")
    return redirect(url_for("billing.avisos_empresa"))


@billing_bp.route("/permisos-secciones", methods=["GET", "POST"])
@login_required
@role_required("admin")
@permission_required("access.manage")
def configurar_permisos_secciones():
    empresa = current_user.empresa
    if not empresa:
        abort(403)

    if request.method == "POST":
        modo = request.form.get("modo", "")
        if modo == "rol_usuario":
            if request.form.get("heredar") == "1":
                PermisoSeccion.query.filter_by(
                    nivel="empresa", scope_id=empresa.id, rol="usuario"
                ).delete(synchronize_session=False)
                flash(
                    "Los permisos del rol Usuario vuelven a heredar los globales.",
                    "success",
                )
            else:
                for seccion in SECCIONES_PERMISOS:
                    puede_gestionar = request.form.get(f"gestionar_{seccion}") == "on"
                    puede_ver = (
                        request.form.get(f"ver_{seccion}") == "on" or puede_gestionar
                    )
                    guardar_override_seccion(
                        "empresa",
                        empresa.id,
                        "usuario",
                        seccion,
                        puede_ver,
                        puede_gestionar,
                    )
                flash("Permisos base del rol Usuario actualizados.", "success")
            db.session.commit()
            return redirect(url_for("billing.configurar_permisos_secciones"))

        if modo == "usuario":
            usuario_id = request.form.get("usuario_id", type=int)
            usuario = Usuario.query.filter_by(
                id=usuario_id, empresa_id=empresa.id
            ).first()
            if not usuario:
                abort(404)
            if request.form.get("heredar") == "1":
                PermisoSeccion.query.filter_by(
                    nivel="usuario", scope_id=usuario.id, rol=""
                ).delete(synchronize_session=False)
                flash("El usuario vuelve a heredar los permisos del rol.", "success")
            else:
                for seccion in SECCIONES_PERMISOS:
                    ver = request.form.get(f"ver_{seccion}", "heredar")
                    gestionar = request.form.get(f"gestionar_{seccion}", "heredar")
                    if ver not in {
                        "heredar",
                        "permitir",
                        "denegar",
                    } or gestionar not in {"heredar", "permitir", "denegar"}:
                        abort(400)
                    if ver == "heredar" and gestionar == "heredar":
                        eliminar_override_seccion("usuario", usuario.id, "", seccion)
                        continue
                    puede_ver = None if ver == "heredar" else ver == "permitir"
                    puede_gestionar = (
                        None if gestionar == "heredar" else gestionar == "permitir"
                    )
                    guardar_override_seccion(
                        "usuario",
                        usuario.id,
                        "",
                        seccion,
                        puede_ver,
                        puede_gestionar,
                    )
            db.session.commit()
            return redirect(
                url_for("billing.configurar_permisos_secciones", usuario_id=usuario.id)
            )
        abort(400)

    usuarios_q = request.args.get("q", "", type=str).strip()
    usuarios_query = Usuario.query.filter_by(empresa_id=empresa.id)
    if usuarios_q:
        usuarios_query = usuarios_query.filter(Usuario.email.ilike(f"%{usuarios_q}%"))
    usuarios = usuarios_query.order_by(Usuario.email).limit(50).all()
    usuario_id = request.args.get("usuario_id", type=int)
    usuario_seleccionado = next(
        (usuario for usuario in usuarios if usuario.id == usuario_id), None
    )
    if usuario_id and not usuario_seleccionado:
        usuario_seleccionado = Usuario.query.filter_by(
            id=usuario_id, empresa_id=empresa.id
        ).first()
        if usuario_seleccionado:
            usuarios.insert(0, usuario_seleccionado)

    capacidades_rol = {
        seccion: obtener_capacidades_seccion(
            type(
                "RolePrincipal",
                (),
                {"rol": "usuario", "id": 0, "empresa_id": empresa.id},
            )(),
            seccion,
        )
        for seccion in SECCIONES_PERMISOS
    }
    overrides_usuario = {}
    if usuario_seleccionado:
        overrides_usuario = {
            permiso.seccion: permiso
            for permiso in PermisoSeccion.query.filter_by(
                nivel="usuario", scope_id=usuario_seleccionado.id, rol=""
            ).all()
        }
    return render_template(
        "billing/permisos_secciones.html",
        empresa=empresa,
        secciones=SECCIONES_PERMISOS,
        usuarios=usuarios,
        usuarios_q=usuarios_q,
        usuario_seleccionado=usuario_seleccionado,
        capacidades_rol=capacidades_rol,
        overrides_usuario=overrides_usuario,
    )


@billing_bp.route("/acceso-seguimientos", methods=["GET", "POST"])
@login_required
@role_required("admin")
@permission_required("access.manage")
def configurar_acceso_seguimientos():
    empresa = db.session.get(Empresa, current_user.empresa_id)
    if empresa is None:
        flash("Tu cuenta no está asociada a una empresa.", "danger")
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        politica = request.form.get("politica_acceso_seguimientos", "heredar")
        if politica != "heredar" and politica not in POLITICAS_SEGUIMIENTOS:
            flash("Selecciona una política de acceso válida.", "danger")
            return redirect(url_for("billing.configurar_acceso_seguimientos"))
        empresa.politica_acceso_seguimientos = (
            None if politica == "heredar" else politica
        )
        db.session.commit()
        registrar_auditoria(
            "Actualizó la política de acceso a seguimientos",
            empresa_id=empresa.id,
        )
        flash("Política de acceso actualizada.", "success")
        return redirect(url_for("billing.configurar_acceso_seguimientos"))

    politica_global = obtener_politica_global()
    politica_actual = empresa.politica_acceso_seguimientos or politica_global
    return render_template(
        "billing/acceso_seguimientos.html",
        empresa=empresa,
        politica_global=politica_global,
        politica_actual=politica_actual,
        politicas=POLITICAS_SEGUIMIENTOS,
    )


@billing_bp.route("/planes", methods=["GET", "POST"])
@login_required
@role_required("admin", "superadmin")
def gestionar_plan():
    """
    Gestiona el plan de suscripción de la empresa del administrador.
    Fix #6: El superadmin no tiene empresa asociada — se redirige al panel global.
    """
    # Fix #6: el superadmin no tiene empresa, se redirige a gestión de empresas
    if current_user.rol == "superadmin":
        flash(
            "Como Superadmin gestionas los planes desde el panel de Empresas.",
            "warning",
        )
        return redirect(url_for("admin.listar_empresas"))

    empresa = current_user.empresa
    if not empresa:
        flash("Tu cuenta no está asociada a ninguna empresa.", "danger")
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        nuevo_plan = request.form.get("plan")
        niveles = {"free": 0, "pro": 1, "enterprise": 2}
        if niveles.get(nuevo_plan, -1) > niveles.get(empresa.plan, 0):
            flash(
                "Para mejorar tu plan, solicita la activación al administrador "
                "del sistema tras confirmar el pago.",
                "warning",
            )
        elif nuevo_plan in niveles:
            empresa.plan = nuevo_plan
            # Actualizar límites según el plan estándar
            limites = {"free": 5, "pro": 100, "enterprise": 999999}
            empresa.limite_clientes = limites[nuevo_plan]

            db.session.commit()
            registrar_auditoria(
                f"Modificó plan de suscripción a {nuevo_plan.upper()}",
                empresa_id=empresa.id,
            )
            flash(f"Plan actualizado con éxito a {nuevo_plan.upper()}.", "success")
            return redirect(url_for("billing.gestionar_plan"))
        else:
            flash("Plan seleccionado no válido.", "danger")

    return render_template("billing/planes.html", empresa=empresa)


@billing_bp.route("/api", methods=["GET", "POST"])
@login_required
@role_required("admin", "superadmin")
def api_panel():
    """
    Panel para ver y regenerar el Bearer Token de API REST del usuario.
    Guarda los tokens de forma segura con hashing SHA-256 en la base de datos.
    """
    usuario = current_user

    if request.method == "POST":
        raw_token = "cn_" + secrets.token_hex(24)
        usuario.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.commit()
        registrar_auditoria(
            "Regeneró Token de acceso a API REST", empresa_id=usuario.empresa_id
        )
        flash("Se ha regenerado tu Token de API REST con éxito.", "success")

        session["one_time_token"] = raw_token
        return redirect(url_for("billing.api_panel"))

    # Extraer el token de un solo uso de la sesión para que no se quede guardado
    one_time_token = session.pop("one_time_token", None)

    return render_template(
        "billing/api_panel.html", usuario=usuario, one_time_token=one_time_token
    )
