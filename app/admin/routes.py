import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.models import (
    Auditoria,
    AvisoSistema,
    ConfiguracionAvisosEmpresa,
    ConfiguracionSistema,
    Empresa,
    PermisoSeccion,
    db,
)
from app.utils.auditoria import registrar_auditoria
from app.utils.permisos_secciones import (
    MODULOS_POR_EMPRESA,
    SECCIONES_PERMISOS,
    guardar_override_seccion,
    obtener_capacidades_seccion,
)
from app.utils.permissions import role_required
from app.utils.seguimientos_acceso import (
    POLITICA_SEGUIMIENTOS_PREDETERMINADA,
    POLITICAS_SEGUIMIENTOS,
)

logger = logging.getLogger(__name__)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
AVISO_MAX_CARACTERES = 300
AVISO_DURACIONES = {0, 5, 10}

FONDOS_PERMITIDOS = {
    ".jpg": ("imagen", "image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("imagen", "image/jpeg", b"\xff\xd8\xff"),
    ".png": ("imagen", "image/png", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("imagen", "image/webp", b"RIFF"),
    ".gif": ("imagen", "image/gif", (b"GIF87a", b"GIF89a")),
    ".mp4": ("video", "video/mp4", None),
    ".webm": ("video", "video/webm", b"\x1a\x45\xdf\xa3"),
}
FONDO_MAX_BYTES = 50 * 1024 * 1024
FONDO_FILENAME_PATTERN = re.compile(r"^[0-9a-f]{32}\.(jpg|jpeg|png|webp|gif|mp4|webm)$")


def _firma_fondo_valida(extension, cabecera):
    _, _, firma = FONDOS_PERMITIDOS[extension]
    if extension == ".webp":
        return cabecera.startswith(b"RIFF") and cabecera[8:12] == b"WEBP"
    if extension == ".mp4":
        return len(cabecera) >= 12 and cabecera[4:8] == b"ftyp"
    if isinstance(firma, tuple):
        return any(cabecera.startswith(item) for item in firma)
    return firma is not None and cabecera.startswith(firma)


def _eliminar_archivo_fondo(filename):
    if not filename or not FONDO_FILENAME_PATTERN.fullmatch(filename):
        return
    ruta = Path(current_app.config["SYSTEM_BACKGROUND_UPLOAD_DIR"]) / filename
    try:
        ruta.unlink(missing_ok=True)
    except OSError:
        logger.exception("No se pudo eliminar el fondo del sistema %s", filename)


@admin_bp.route("/configuracion/fondo", methods=["GET", "POST"])
@login_required
@role_required("superadmin")
def configurar_fondo_sistema():
    configuracion = db.session.get(ConfiguracionSistema, 1)
    if request.method == "POST":
        request.max_content_length = FONDO_MAX_BYTES + 1024 * 1024
        archivo = request.files.get("fondo")
        if archivo is None or not archivo.filename:
            flash("Selecciona una imagen o video para el fondo.", "warning")
            return redirect(url_for("admin.configurar_fondo_sistema"))

        extension = Path(archivo.filename).suffix.lower()
        if extension not in FONDOS_PERMITIDOS:
            flash(
                "Formato no permitido. Usa JPG, PNG, WEBP, GIF, MP4 o WEBM.", "danger"
            )
            return redirect(url_for("admin.configurar_fondo_sistema"))
        if (
            request.content_length
            and request.content_length > FONDO_MAX_BYTES + 1024 * 1024
        ):
            flash("El archivo supera el límite de 50 MB.", "danger")
            return redirect(url_for("admin.configurar_fondo_sistema"))

        temporary_name = f"{uuid.uuid4().hex}.tmp"
        upload_dir = Path(current_app.config["SYSTEM_BACKGROUND_UPLOAD_DIR"])
        temporary_path = upload_dir / temporary_name
        cabecera = b""
        total_bytes = 0
        try:
            upload_dir.mkdir(parents=True, exist_ok=True)
            with temporary_path.open("wb") as destino:
                while True:
                    bloque = archivo.stream.read(1024 * 1024)
                    if not bloque:
                        break
                    total_bytes += len(bloque)
                    if total_bytes > FONDO_MAX_BYTES:
                        raise ValueError("El archivo supera el límite de 50 MB.")
                    if len(cabecera) < 16:
                        cabecera += bloque[: 16 - len(cabecera)]
                    destino.write(bloque)

            if not total_bytes or not _firma_fondo_valida(extension, cabecera):
                raise ValueError(
                    "El contenido no coincide con el formato de archivo seleccionado."
                )

            nuevo_nombre = f"{uuid.uuid4().hex}{extension}"
            os.replace(temporary_path, upload_dir / nuevo_nombre)
            archivo_anterior = configuracion.fondo_archivo if configuracion else None
            if configuracion is None:
                configuracion = ConfiguracionSistema(id=1)
                db.session.add(configuracion)
            configuracion.fondo_archivo = nuevo_nombre
            configuracion.fondo_tipo = FONDOS_PERMITIDOS[extension][0]
            db.session.commit()
        except ValueError as error:
            temporary_path.unlink(missing_ok=True)
            flash(str(error), "danger")
            return redirect(url_for("admin.configurar_fondo_sistema"))
        except OSError:
            temporary_path.unlink(missing_ok=True)
            db.session.rollback()
            logger.exception("No se pudo guardar el fondo del sistema")
            flash(
                "No se pudo guardar el archivo. Revisa el almacenamiento del servidor.",
                "danger",
            )
            return redirect(url_for("admin.configurar_fondo_sistema"))
        except Exception:
            temporary_path.unlink(missing_ok=True)
            db.session.rollback()
            if "nuevo_nombre" in locals():
                _eliminar_archivo_fondo(nuevo_nombre)
            logger.exception("No se pudo actualizar la configuración del fondo")
            flash("No se pudo actualizar el fondo del sistema.", "danger")
            return redirect(url_for("admin.configurar_fondo_sistema"))

        _eliminar_archivo_fondo(archivo_anterior)
        registrar_auditoria(
            f"Actualizó el fondo visual del sistema ({configuracion.fondo_tipo})"
        )
        flash("Fondo del sistema actualizado correctamente.", "success")
        return redirect(url_for("admin.configurar_fondo_sistema"))

    return render_template(
        "admin/fondo_sistema.html",
        configuracion=configuracion,
    )


@admin_bp.route("/gestion")
@login_required
@role_required("superadmin")
def centro_gestion_global():
    secciones = [
        {
            "titulo": "Organizaciones",
            "descripcion": "Administra empresas, personas y datos por organización.",
            "acciones": [
                {
                    "titulo": "Gestionar empresas",
                    "descripcion": "Consulta las organizaciones y actualiza sus planes y límites.",
                    "icono": "🏢",
                    "categoria": "organizaciones",
                    "url": url_for("admin.listar_empresas"),
                    "accion": "Administrar empresas",
                },
                {
                    "titulo": "Usuarios y roles",
                    "descripcion": "Consulta las cuentas del sistema y revisa su nivel de acceso.",
                    "icono": "👥",
                    "categoria": "organizaciones",
                    "url": url_for("dashboard.listar_usuarios"),
                    "accion": "Ver usuarios",
                },
                {
                    "titulo": "Clientes por empresa",
                    "descripcion": "Selecciona una empresa para consultar su cartera sin mezclar datos.",
                    "icono": "🧾",
                    "categoria": "organizaciones",
                    "url": url_for("crm.listar_clientes"),
                    "accion": "Seleccionar empresa",
                },
                {
                    "titulo": "Auditoría global",
                    "descripcion": "Revisa las acciones registradas en todo el sistema.",
                    "icono": "📜",
                    "categoria": "organizaciones",
                    "url": url_for("admin.ver_auditoria"),
                    "accion": "Ver auditoría",
                },
            ],
        },
        {
            "titulo": "Acceso y permisos",
            "descripcion": "Controla qué funciones están disponibles y quién puede usarlas.",
            "acciones": [
                {
                    "titulo": "Acceso a seguimientos",
                    "descripcion": "Define la política global para consultar y gestionar seguimientos.",
                    "icono": "🔐",
                    "categoria": "acceso",
                    "url": url_for("admin.configurar_acceso_seguimientos"),
                    "accion": "Configurar acceso",
                },
                {
                    "titulo": "Permisos por sección",
                    "descripcion": "Controla las capacidades disponibles por rol y empresa.",
                    "icono": "🛡️",
                    "categoria": "acceso",
                    "url": url_for("admin.configurar_permisos_secciones"),
                    "accion": "Administrar permisos",
                },
            ],
        },
        {
            "titulo": "Experiencia del sistema",
            "descripcion": "Personaliza la interfaz y comunica avisos a todas las empresas.",
            "acciones": [
                {
                    "titulo": "Fondo visual",
                    "descripcion": "Actualiza el fondo que se muestra en el sistema.",
                    "icono": "🖼️",
                    "categoria": "experiencia",
                    "url": url_for("admin.configurar_fondo_sistema"),
                    "accion": "Configurar fondo",
                },
                {
                    "titulo": "Aviso global",
                    "descripcion": "Publica o administra mensajes dirigidos a todas las empresas.",
                    "icono": "📣",
                    "categoria": "experiencia",
                    "url": url_for("admin.avisos_globales"),
                    "accion": "Administrar avisos",
                },
            ],
        },
    ]
    return render_template("admin/centro_gestion_global.html", secciones=secciones)


@admin_bp.route("/fondo-sistema/<string:filename>")
def servir_fondo_sistema(filename):
    if not FONDO_FILENAME_PATTERN.fullmatch(filename):
        abort(404)
    configuracion = db.session.get(ConfiguracionSistema, 1)
    if not configuracion or configuracion.fondo_archivo != filename:
        abort(404)
    extension = Path(filename).suffix.lower()
    _, mimetype, _ = FONDOS_PERMITIDOS[extension]
    response = send_from_directory(
        current_app.config["SYSTEM_BACKGROUND_UPLOAD_DIR"],
        filename,
        mimetype=mimetype,
        conditional=True,
        max_age=3600,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@admin_bp.route("/avisos", methods=["GET", "POST"])
@login_required
@role_required("superadmin")
def avisos_globales():
    if request.method == "POST":
        mensaje = request.form.get("mensaje", "", type=str).strip()
        duracion = request.form.get("duracion_segundos", type=int)
        if not mensaje or len(mensaje) > AVISO_MAX_CARACTERES:
            flash("El mensaje debe tener entre 1 y 300 caracteres.", "danger")
            return redirect(url_for("admin.avisos_globales"))
        if duracion not in AVISO_DURACIONES:
            flash("Selecciona 5 segundos, 10 segundos o permanente.", "danger")
            return redirect(url_for("admin.avisos_globales"))

        try:
            AvisoSistema.query.filter_by(
                audiencia="global", empresa_id=None, activo=True
            ).update({"activo": False}, synchronize_session=False)
            aviso = AvisoSistema(
                audiencia="global",
                mensaje=mensaje,
                duracion_segundos=duracion,
                creado_por_id=current_user.id,
            )
            db.session.add(aviso)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("No se pudo publicar el aviso global")
            flash("No se pudo publicar el aviso global.", "danger")
            return redirect(url_for("admin.avisos_globales"))
        registrar_auditoria("Publicó un aviso global para todas las empresas")
        flash("Aviso global publicado para todas las empresas.", "success")
        return redirect(url_for("admin.avisos_globales"))

    aviso_activo = (
        AvisoSistema.query.filter_by(audiencia="global", empresa_id=None, activo=True)
        .order_by(AvisoSistema.fecha_creacion.desc())
        .first()
    )
    return render_template(
        "admin/avisos.html",
        aviso_activo=aviso_activo,
        audiencia="global",
        accion=url_for("admin.avisos_globales"),
    )


@admin_bp.route("/avisos/desactivar", methods=["POST"])
@login_required
@role_required("superadmin")
def desactivar_aviso_global():
    aviso = AvisoSistema.query.filter_by(
        audiencia="global", empresa_id=None, activo=True
    ).first()
    if aviso:
        aviso.activo = False
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("No se pudo desactivar el aviso global")
            flash("No se pudo desactivar el aviso global.", "danger")
            return redirect(url_for("admin.avisos_globales"))
        registrar_auditoria("Desactivó el aviso global")
        flash("Aviso global desactivado.", "success")
    else:
        flash("No hay un aviso global activo.", "info")
    return redirect(url_for("admin.avisos_globales"))


@admin_bp.route("/avisos/reenviar", methods=["POST"])
@login_required
@role_required("superadmin")
def reenviar_aviso_global():
    actual = (
        AvisoSistema.query.filter_by(audiencia="global", empresa_id=None, activo=True)
        .order_by(AvisoSistema.fecha_creacion.desc())
        .first()
    )
    if not actual:
        flash("No hay un aviso global activo para volver a enviar.", "info")
        return redirect(url_for("admin.avisos_globales"))

    try:
        actual.activo = False
        db.session.add(
            AvisoSistema(
                audiencia="global",
                mensaje=actual.mensaje,
                duracion_segundos=actual.duracion_segundos,
                creado_por_id=current_user.id,
            )
        )
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("No se pudo reenviar el aviso global")
        flash("No se pudo reenviar el aviso global.", "danger")
        return redirect(url_for("admin.avisos_globales"))
    registrar_auditoria("Reenvió el aviso global a todas las empresas")
    flash("Aviso global enviado nuevamente.", "success")
    return redirect(url_for("admin.avisos_globales"))


@admin_bp.route("/configuracion/fondo/eliminar", methods=["POST"])
@login_required
@role_required("superadmin")
def eliminar_fondo_sistema():
    configuracion = db.session.get(ConfiguracionSistema, 1)
    if configuracion and configuracion.fondo_archivo:
        filename = configuracion.fondo_archivo
        configuracion.fondo_archivo = None
        configuracion.fondo_tipo = None
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("No se pudo restablecer el fondo del sistema")
            flash("No se pudo restablecer el fondo del sistema.", "danger")
            return redirect(url_for("admin.configurar_fondo_sistema"))
        _eliminar_archivo_fondo(filename)
        registrar_auditoria("Restableció el fondo visual predeterminado del sistema")
        flash("Se restableció el fondo predeterminado.", "success")
    else:
        flash("No hay un fondo personalizado para quitar.", "info")
    return redirect(url_for("admin.configurar_fondo_sistema"))


@admin_bp.route("/permisos-secciones", methods=["GET", "POST"])
@login_required
@role_required("superadmin")
def configurar_permisos_secciones():
    if request.method == "POST" and request.form.get("modo") == "avisos_empresas":
        empresas = Empresa.query.order_by(Empresa.nombre).all()
        try:
            for empresa in empresas:
                habilitado = request.form.get(f"avisos_{empresa.id}") == "on"
                configuracion = db.session.get(ConfiguracionAvisosEmpresa, empresa.id)
                if configuracion is None:
                    configuracion = ConfiguracionAvisosEmpresa(
                        empresa_id=empresa.id,
                        habilitado=habilitado,
                    )
                    db.session.add(configuracion)
                else:
                    configuracion.habilitado = habilitado
                configuracion.actualizado_en = datetime.now(timezone.utc)
                if not habilitado:
                    AvisoSistema.query.filter_by(
                        audiencia="empresa",
                        empresa_id=empresa.id,
                        activo=True,
                    ).update({"activo": False}, synchronize_session=False)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("No se pudieron actualizar permisos de avisos locales")
            flash("No se pudieron actualizar los permisos de avisos.", "danger")
            return redirect(url_for("admin.configurar_permisos_secciones"))
        registrar_auditoria("Actualizó las empresas habilitadas para avisos locales")
        flash("Permisos de avisos por empresa actualizados.", "success")
        return redirect(url_for("admin.configurar_permisos_secciones"))

    if request.method == "POST" and request.form.get("modo") == "modulos_empresas":
        try:
            for empresa in Empresa.query.all():
                for seccion in MODULOS_POR_EMPRESA:
                    activo = request.form.get(f"mod_{seccion}_{empresa.id}") == "on"
                    guardar_override_seccion(
                        "modulo", empresa.id, "", seccion, activo, None
                    )
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("No se pudieron actualizar los módulos por empresa")
            flash("No se pudieron actualizar los módulos.", "danger")
            return redirect(url_for("admin.configurar_permisos_secciones"))
        registrar_auditoria("Actualizó los módulos habilitados por empresa")
        flash("Módulos por empresa actualizados.", "success")
        return redirect(url_for("admin.configurar_permisos_secciones"))

    rol = request.values.get("rol", "admin", type=str)
    if rol not in {"admin", "usuario"}:
        abort(400)

    if request.method == "POST":
        for seccion in SECCIONES_PERMISOS:
            puede_ver = request.form.get(f"ver_{seccion}") == "on"
            puede_gestionar = (
                puede_ver and request.form.get(f"gestionar_{seccion}") == "on"
            )
            guardar_override_seccion(
                "global", 0, rol, seccion, puede_ver, puede_gestionar
            )
        db.session.commit()
        registrar_auditoria(f"Actualizó permisos globales por sección para rol '{rol}'")
        flash("Permisos globales actualizados.", "success")
        return redirect(url_for("admin.configurar_permisos_secciones", rol=rol))

    capacidades = {
        seccion: obtener_capacidades_seccion(
            type("RolePrincipal", (), {"rol": rol, "id": 0, "empresa_id": None})(),
            seccion,
        )
        for seccion in SECCIONES_PERMISOS
    }
    empresas = Empresa.query.order_by(Empresa.nombre).all()
    avisos_habilitados = (
        {
            configuracion.empresa_id: configuracion.habilitado
            for configuracion in ConfiguracionAvisosEmpresa.query.filter(
                ConfiguracionAvisosEmpresa.empresa_id.in_(
                    [empresa.id for empresa in empresas]
                )
            ).all()
        }
        if empresas
        else {}
    )
    return render_template(
        "admin/permisos_secciones.html",
        rol=rol,
        capacidades=capacidades,
        secciones=SECCIONES_PERMISOS,
        empresas=empresas,
        avisos_habilitados=avisos_habilitados,
        modulos=MODULOS_POR_EMPRESA,
        apagados={
            (permiso.scope_id, permiso.seccion)
            for permiso in PermisoSeccion.query.filter_by(
                nivel="modulo", puede_ver=False
            )
        },
    )


@admin_bp.route("/configuracion/seguimientos", methods=["GET", "POST"])
@login_required
@role_required("superadmin")
def configurar_acceso_seguimientos():
    configuracion = db.session.get(ConfiguracionSistema, 1)
    politica_actual = (
        configuracion.politica_acceso_seguimientos
        if configuracion
        else POLITICA_SEGUIMIENTOS_PREDETERMINADA
    )

    if request.method == "POST":
        politica = request.form.get("politica_acceso_seguimientos", "")
        if politica not in POLITICAS_SEGUIMIENTOS:
            flash("Selecciona una política de acceso válida.", "danger")
            return redirect(url_for("admin.configurar_acceso_seguimientos"))
        if configuracion is None:
            configuracion = ConfiguracionSistema(id=1)
            db.session.add(configuracion)
        configuracion.politica_acceso_seguimientos = politica
        db.session.commit()
        registrar_auditoria(f"Cambió la política global de seguimiento a '{politica}'")
        flash("Política global de seguimientos actualizada.", "success")
        return redirect(url_for("admin.configurar_acceso_seguimientos"))

    return render_template(
        "admin/configuracion_seguimientos.html",
        politica_actual=politica_actual,
        politicas=POLITICAS_SEGUIMIENTOS,
    )


@admin_bp.route("/empresas")
@login_required
@role_required("superadmin")
def listar_empresas():
    """
    Lista global de todas las empresas (solo para Superadmin).
    """
    page = max(request.args.get("page", 1, type=int), 1)
    pagination = Empresa.query.order_by(Empresa.nombre).paginate(
        page=page, per_page=25, error_out=False
    )
    return render_template(
        "admin/empresas.html", empresas=pagination.items, pagination=pagination
    )


@admin_bp.route("/empresas/editar/<int:id>", methods=["POST"])
@login_required
@role_required("superadmin")
def editar_empresa(id):
    """
    Edita configuraciones del plan y límites de una empresa específica.
    """
    empresa = db.session.get(Empresa, id)
    if not empresa:
        abort(404)
    nombre = request.form.get("nombre")
    plan = request.form.get("plan")

    # Asignar límites estándar según el plan
    limites = {"free": 5, "pro": 100, "enterprise": 999999}
    limite = limites.get(plan, empresa.limite_clientes)

    # Permitir sobreescribir con un límite personalizado si se define
    limite_personalizado = request.form.get("limite_clientes")
    if limite_personalizado:
        try:
            limite = int(limite_personalizado)
        except ValueError:
            flash("El límite personalizado debe ser un número entero.", "warning")

    empresa.nombre = nombre or empresa.nombre
    empresa.plan = plan or empresa.plan
    empresa.limite_clientes = limite

    db.session.commit()
    registrar_auditoria(
        f"Actualizó Empresa '{empresa.nombre}' (Plan: {empresa.plan.upper()}, Límite: {empresa.limite_clientes})"
    )
    flash(f"Empresa '{empresa.nombre}' actualizada con éxito.", "success")
    return redirect(url_for("admin.listar_empresas"))


@admin_bp.route("/auditoria")
@login_required
@role_required("superadmin")
def ver_auditoria():
    """
    Historial global de auditoría con paginación (Fix #13).
    """
    page = request.args.get("page", 1, type=int)
    per_page = 50
    query = Auditoria.query.options(
        selectinload(Auditoria.empresa), selectinload(Auditoria.usuario)
    )
    pagination = query.order_by(Auditoria.timestamp.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return render_template(
        "admin/auditoria.html", pagination=pagination, logs=pagination.items
    )
