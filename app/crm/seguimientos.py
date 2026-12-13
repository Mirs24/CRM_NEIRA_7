import logging
from datetime import date, datetime, timezone

from flask import (
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required  # type: ignore
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import (
    Cliente,
    ConfiguracionAutomatizacionEmpresa,
    Empresa,
    SeguimientoCliente,
    Usuario,
)
from ..utils.auditoria import registrar_auditoria
from ..utils.empresa_selector import buscar_empresas_para_selector
from ..utils.permisos_secciones import obtener_capacidades_seccion
from ..utils.permissions import user_has_permission
from ..utils.seguimientos_acceso import (
    POLITICAS_SEGUIMIENTOS,
    aplicar_acceso_seguimientos,
    obtener_politica_empresa,
    usuario_pertenece_a_empresa,
)
from .comun import (
    ESTRATEGIAS_ASIGNACION,
    _cliente_del_tenant_o_404,
    _empresa_id_segura,
    _telefono_llamada,
    crm_bp,
)

logger = logging.getLogger(__name__)


def _seleccionar_responsable_automatico(empresa_id):
    role_principal = type(
        "EmpresaAdminPrincipal",
        (),
        {"rol": "admin", "id": 0, "empresa_id": empresa_id},
    )()
    if not obtener_capacidades_seccion(role_principal, "automatizacion")["manage"]:
        return None

    usuarios = Usuario.query.filter_by(empresa_id=empresa_id).order_by(Usuario.id).all()
    if not usuarios:
        return None

    configuracion = (
        ConfiguracionAutomatizacionEmpresa.query.filter_by(empresa_id=empresa_id)
        .with_for_update()
        .first()
    )
    estrategia = (
        configuracion.estrategia_asignacion
        if configuracion
        and configuracion.estrategia_asignacion in ESTRATEGIAS_ASIGNACION
        else "menos_pendientes"
    )
    if estrategia == "rotacion" and configuracion:
        ultimo_id = configuracion.ultimo_responsable_auto_id or 0
        responsable = next(
            (usuario for usuario in usuarios if usuario.id > ultimo_id), usuarios[0]
        )
        configuracion.ultimo_responsable_auto_id = responsable.id
        configuracion.actualizado_en = datetime.now(timezone.utc)
        return responsable.id

    cargas = dict(
        db.session.query(
            SeguimientoCliente.responsable_id, func.count(SeguimientoCliente.id)
        )
        .join(Cliente, Cliente.id == SeguimientoCliente.cliente_id)
        .filter(
            SeguimientoCliente.empresa_id == empresa_id,
            Cliente.empresa_id == SeguimientoCliente.empresa_id,
            Cliente.deleted_at.is_(None),
            SeguimientoCliente.estado == "pendiente",
            SeguimientoCliente.responsable_id.isnot(None),
        )
        .group_by(SeguimientoCliente.responsable_id)
        .all()
    )
    return min(usuarios, key=lambda usuario: (cargas.get(usuario.id, 0), usuario.id)).id


@crm_bp.route("/seguimientos")
@login_required
def listar_seguimientos():
    if not user_has_permission(current_user, "followups.view"):
        abort(403)
    page = max(request.args.get("page", 1, type=int), 1)
    estado = request.args.get("estado", "pendiente", type=str)
    if estado not in {"pendiente", "completada", "todos"}:
        estado = "pendiente"

    query = (
        SeguimientoCliente.query.join(Cliente)
        .filter(Cliente.deleted_at.is_(None))
        .filter(Cliente.empresa_id == SeguimientoCliente.empresa_id)
        .options(
            selectinload(SeguimientoCliente.cliente),
            selectinload(SeguimientoCliente.responsable),
            selectinload(SeguimientoCliente.empresa),
        )
    )
    empresa_id = _empresa_id_segura()
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    empresas = (
        buscar_empresas_para_selector(empresa_q, empresa_id)
        if current_user.rol == "superadmin"
        else []
    )
    if current_user.rol == "superadmin" and empresa_id is None:
        pagination = None
    else:
        query = query.filter(SeguimientoCliente.empresa_id == empresa_id)
        query = aplicar_acceso_seguimientos(query, current_user, empresa_id)
        if estado != "todos":
            query = query.filter(SeguimientoCliente.estado == estado)

        pagination = query.order_by(
            SeguimientoCliente.fecha_vencimiento.asc().nullslast(),
            SeguimientoCliente.fecha_creacion.desc(),
        ).paginate(page=page, per_page=20, error_out=False)
    return render_template(
        "crm/seguimientos.html",
        pagination=pagination,
        estado=estado,
        hoy=date.today(),
        empresa_id=empresa_id,
        empresa=db.session.get(Empresa, empresa_id) if empresa_id else None,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@crm_bp.route("/clientes/<int:id>/seguimientos", methods=["GET", "POST"])
@login_required
def seguimientos_cliente(id):
    cliente = db.session.get(Cliente, id)
    if not cliente or cliente.deleted_at is not None:
        abort(404)
    _cliente_del_tenant_o_404(cliente)
    required_permission = (
        "followups.manage" if request.method == "POST" else "followups.view"
    )
    if not user_has_permission(current_user, required_permission):
        abort(403)
    politica_acceso = obtener_politica_empresa(cliente.empresa_id)
    puede_asignar = current_user.rol in {"admin", "superadmin"}

    if request.method == "POST":
        tipo = request.form.get("tipo", "", type=str)
        titulo = request.form.get("titulo", "", type=str).strip()
        descripcion = request.form.get("descripcion", "", type=str).strip()
        fecha_texto = request.form.get("fecha_vencimiento", "", type=str).strip()
        if tipo not in {"tarea", "llamada", "reunion", "correo", "nota"}:
            flash("Selecciona un tipo de seguimiento válido.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))
        if not titulo:
            flash("El título es obligatorio.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))
        if len(titulo) > 200 or len(descripcion) > 4000:
            flash("El título o los detalles superan el máximo permitido.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))

        fecha_vencimiento = None
        if fecha_texto:
            try:
                fecha_vencimiento = date.fromisoformat(fecha_texto)
            except ValueError:
                flash("La fecha de vencimiento no es válida.", "danger")
                return redirect(url_for("crm.seguimientos_cliente", id=id))
        if tipo == "tarea" and not fecha_vencimiento:
            flash("Las tareas necesitan una fecha de vencimiento.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))

        responsable_texto = (
            request.form.get("responsable_id", "", type=str).strip()
            if puede_asignar
            else ""
        )
        responsable_id = None
        if responsable_texto:
            try:
                responsable_id = int(responsable_texto)
            except ValueError:
                flash("Selecciona un responsable válido.", "danger")
                return redirect(url_for("crm.seguimientos_cliente", id=id))
            if not usuario_pertenece_a_empresa(responsable_id, cliente.empresa_id):
                flash(
                    "El responsable debe pertenecer a la empresa del cliente.", "danger"
                )
                return redirect(url_for("crm.seguimientos_cliente", id=id))
        elif tipo == "tarea":
            responsable_id = _seleccionar_responsable_automatico(cliente.empresa_id)
        elif current_user.empresa_id == cliente.empresa_id:
            responsable_id = current_user.id

        usuarios_compartidos_ids = set()
        if puede_asignar and politica_acceso == "usuarios_seleccionados":
            usuarios_texto = request.form.getlist("usuarios_compartidos")
            if len(usuarios_texto) > 50:
                flash(
                    "Puedes compartir un seguimiento con hasta 50 usuarios.", "danger"
                )
                return redirect(url_for("crm.seguimientos_cliente", id=id))
            for usuario_texto in usuarios_texto:
                try:
                    usuario_id = int(usuario_texto)
                except ValueError:
                    flash("La lista de usuarios compartidos no es válida.", "danger")
                    return redirect(url_for("crm.seguimientos_cliente", id=id))
                if not usuario_pertenece_a_empresa(usuario_id, cliente.empresa_id):
                    flash(
                        "Solo puedes compartir con usuarios de la misma empresa.",
                        "danger",
                    )
                    return redirect(url_for("crm.seguimientos_cliente", id=id))
                usuarios_compartidos_ids.add(usuario_id)
            miembros_validos = {
                usuario_id
                for (usuario_id,) in db.session.query(Usuario.id)
                .filter(
                    Usuario.id.in_(usuarios_compartidos_ids),
                    Usuario.empresa_id == cliente.empresa_id,
                )
                .all()
            }
            if miembros_validos != usuarios_compartidos_ids:
                flash(
                    "Solo puedes compartir con usuarios de la misma empresa.", "danger"
                )
                return redirect(url_for("crm.seguimientos_cliente", id=id))

        ahora = datetime.now(timezone.utc)
        seguimiento = SeguimientoCliente(
            empresa_id=cliente.empresa_id,
            cliente_id=cliente.id,
            creado_por_id=current_user.id,
            responsable_id=responsable_id,
            tipo=tipo,
            titulo=titulo,
            descripcion=descripcion or None,
            estado="pendiente" if tipo == "tarea" else "completada",
            fecha_vencimiento=fecha_vencimiento,
            completado_en=ahora if tipo != "tarea" else None,
        )
        if usuarios_compartidos_ids:
            seguimiento.usuarios_compartidos = Usuario.query.filter(
                Usuario.id.in_(usuarios_compartidos_ids),
                Usuario.empresa_id == cliente.empresa_id,
            ).all()
        db.session.add(seguimiento)
        try:
            db.session.commit()
            registrar_auditoria(
                f"Registró seguimiento para cliente '{cliente.nombre}': {titulo}",
                empresa_id=cliente.empresa_id,
            )
            flash("Seguimiento registrado.", "success")
        except Exception:
            db.session.rollback()
            logger.exception("No se pudo registrar seguimiento para cliente %s", id)
            flash("No se pudo guardar el seguimiento.", "danger")
        return redirect(url_for("crm.seguimientos_cliente", id=id))

    page = max(request.args.get("page", 1, type=int), 1)
    query = (
        SeguimientoCliente.query.filter_by(
            empresa_id=cliente.empresa_id, cliente_id=cliente.id
        )
        .join(Cliente)
        .filter(Cliente.empresa_id == SeguimientoCliente.empresa_id)
    )
    query = aplicar_acceso_seguimientos(query, current_user, cliente.empresa_id)
    usuarios_q = (
        request.args.get("usuario_q", "", type=str).strip() if puede_asignar else ""
    )
    usuarios = []
    if puede_asignar:
        usuarios_query = Usuario.query.filter_by(empresa_id=cliente.empresa_id)
        if usuarios_q:
            usuarios_query = usuarios_query.filter(
                Usuario.email.ilike(f"%{usuarios_q}%")
            )
        usuarios = usuarios_query.order_by(Usuario.email).limit(50).all()
        if current_user.empresa_id == cliente.empresa_id and all(
            usuario.id != current_user.id for usuario in usuarios
        ):
            usuarios.append(current_user._get_current_object())
    pagination = (
        query.options(
            selectinload(SeguimientoCliente.responsable),
            selectinload(SeguimientoCliente.creador),
        )
        .order_by(
            SeguimientoCliente.fecha_creacion.desc(), SeguimientoCliente.id.desc()
        )
        .paginate(page=page, per_page=20, error_out=False)
    )
    return render_template(
        "crm/seguimiento_cliente.html",
        cliente=cliente,
        telefono_llamada=_telefono_llamada(cliente.telefono),
        pagination=pagination,
        hoy=date.today(),
        usuarios=usuarios,
        usuarios_q=usuarios_q,
        politica_acceso=politica_acceso,
        politica_etiqueta=POLITICAS_SEGUIMIENTOS[politica_acceso],
        puede_asignar=puede_asignar,
    )


@crm_bp.route("/seguimientos/<int:id>/completar", methods=["POST"])
@login_required
def completar_seguimiento(id):
    if not user_has_permission(current_user, "followups.manage"):
        abort(403)
    query = (
        SeguimientoCliente.query.join(Cliente)
        .filter(SeguimientoCliente.id == id)
        .filter(Cliente.deleted_at.is_(None))
        .filter(Cliente.empresa_id == SeguimientoCliente.empresa_id)
    )
    empresa_id = _empresa_id_segura()
    if empresa_id is not None:
        query = query.filter_by(empresa_id=empresa_id)
        query = aplicar_acceso_seguimientos(query, current_user, empresa_id)
    seguimiento = query.first_or_404()
    if seguimiento.tipo != "tarea":
        abort(400)

    seguimiento.estado = "completada"
    seguimiento.completado_en = datetime.now(timezone.utc)
    db.session.commit()
    registrar_auditoria(
        f"Completó seguimiento '{seguimiento.titulo}' para cliente '{seguimiento.cliente.nombre}'",
        empresa_id=seguimiento.empresa_id,
    )
    flash("Tarea marcada como completada.", "success")
    return redirect(url_for("crm.seguimientos_cliente", id=seguimiento.cliente_id))
