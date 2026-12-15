import csv
import io
import logging
from datetime import datetime, timezone

from flask import (
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    stream_with_context,
    url_for,
)
from flask_login import current_user, login_required  # type: ignore
from sqlalchemy import or_
from sqlalchemy.orm import selectinload
from werkzeug.exceptions import HTTPException

from ..extensions import db
from ..models import (
    Cliente,
    Empresa,
)
from ..utils.auditoria import registrar_auditoria
from ..utils.empresa_selector import buscar_empresas_para_selector
from ..utils.permissions import user_has_permission, verificar_limite_clientes
from .comun import _cliente_del_tenant_o_404, _empresa_id_segura, crm_bp

logger = logging.getLogger(__name__)


@crm_bp.route("/clientes")
@login_required
def listar_clientes():
    """
    Lista clientes de la empresa seleccionada o del tenant actual.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    page = request.args.get("page", 1, type=int)
    per_page = 20
    q = request.args.get("q", "", type=str).strip()
    estado = request.args.get("estado", "", type=str).strip().lower()
    if estado not in {"activo", "prospecto", "inactivo"}:
        estado = ""
    empresa_id = _empresa_id_segura()
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    empresas = (
        buscar_empresas_para_selector(empresa_q, empresa_id)
        if current_user.rol == "superadmin"
        else []
    )
    empresa = db.session.get(Empresa, empresa_id) if empresa_id else None

    if current_user.rol == "superadmin" and empresa_id is None:
        pagination = None
        clientes = []
        total_eliminados = 0
    else:
        query = Cliente.query.filter_by(deleted_at=None, empresa_id=empresa_id)
        if q:
            patron = f"%{q}%"
            query = query.filter(
                or_(
                    Cliente.nombre.ilike(patron),
                    Cliente.email.ilike(patron),
                    Cliente.telefono.ilike(patron),
                )
            )
        if estado:
            query = query.filter_by(estado=estado)

        pagination = query.order_by(Cliente.fecha_creacion.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        clientes = pagination.items
        total_eliminados = (
            Cliente.query.filter_by(empresa_id=empresa_id)
            .filter(Cliente.deleted_at.isnot(None))
            .count()
        )

    return render_template(
        "crm/listar_clientes.html",
        clientes=clientes,
        pagination=pagination,
        total_eliminados=total_eliminados,
        q=q,
        estado=estado,
        empresa=empresa,
        empresa_id=empresa_id,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@crm_bp.route("/clientes/nuevo", methods=["GET", "POST"])
@login_required
def crear_cliente():
    """
    Registra un nuevo cliente validando que el inquilino no supere el límite de su plan.
    """
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    # Superadmins no tienen límite de inquilinos
    if current_user.rol != "superadmin" and not verificar_limite_clientes(
        current_user.empresa
    ):
        flash(
            f"Límite alcanzado: Tu plan ({current_user.empresa.plan.upper()}) tiene un límite de "
            f"{current_user.empresa.limite_clientes} clientes. Adquiere un plan Pro o Enterprise para agregar más.",
            "danger",
        )
        return redirect(url_for("crm.listar_clientes"))

    if request.method == "POST":
        nombre = request.form.get("nombre")
        email = request.form.get("email")
        telefono = request.form.get("telefono")
        estado = request.form.get("estado") or "prospecto"
        empresa_id = current_user.empresa_id

        # El Superadmin puede asociar el cliente a cualquier empresa
        if current_user.rol == "superadmin":
            emp_id_form = request.form.get("empresa_id")
            if not emp_id_form:
                flash(
                    "Debes seleccionar una empresa para asociar este cliente.", "danger"
                )
                return redirect(url_for("crm.crear_cliente"))
            empresa_id = int(emp_id_form)

        if not nombre:
            flash("El campo nombre es de carácter obligatorio.", "danger")
            return redirect(url_for("crm.crear_cliente"))

        try:
            nuevo_cliente = Cliente(
                nombre=nombre,
                email=email,
                telefono=telefono,
                estado=estado,
                empresa_id=empresa_id,
            )
            db.session.add(nuevo_cliente)
            db.session.commit()

            registrar_auditoria(f"Registró cliente: {nombre}", empresa_id=empresa_id)
            flash("Cliente registrado con éxito.", "success")
            return redirect(url_for("crm.listar_clientes", empresa_id=empresa_id))
        except Exception:
            db.session.rollback()
            logger.error("Error al registrar cliente '%s'", nombre)
            flash("Error al registrar cliente en la base de datos.", "danger")
            return redirect(url_for("crm.crear_cliente"))

    empresas = []
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    empresa_seleccionada_id = request.args.get("empresa_id", type=int)
    if current_user.rol == "superadmin":
        empresas = buscar_empresas_para_selector(empresa_q, empresa_seleccionada_id)

    return render_template(
        "crm/crear_cliente.html",
        empresas=empresas,
        empresa_q=empresa_q,
        empresa_seleccionada_id=empresa_seleccionada_id,
    )


@crm_bp.route("/clientes/editar/<int:id>", methods=["GET", "POST"])
@login_required
def editar_cliente(id):
    """
    Edita la información del cliente validando pertenencia al inquilino.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)

    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado: Este cliente pertenece a otra organización.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    required_permission = (
        "clients.manage_own" if request.method == "POST" else "clients.view_own"
    )
    if not user_has_permission(current_user, required_permission):
        abort(403)

    if request.method == "POST":
        cliente.nombre = request.form.get("nombre")
        cliente.email = request.form.get("email")
        cliente.telefono = request.form.get("telefono")
        cliente.estado = request.form.get("estado") or "prospecto"

        if current_user.rol == "superadmin":
            emp_id_form = request.form.get("empresa_id")
            if emp_id_form:
                cliente.empresa_id = int(emp_id_form)

        try:
            db.session.commit()
            registrar_auditoria(
                f"Actualizó cliente ID {cliente.id}: {cliente.nombre}",
                empresa_id=cliente.empresa_id,
            )
            flash("Cliente actualizado con éxito.", "success")
            return redirect(
                url_for("crm.listar_clientes", empresa_id=cliente.empresa_id)
            )
        except Exception:
            db.session.rollback()
            flash("Ocurrió un error al actualizar los datos.", "danger")
            return redirect(url_for("crm.editar_cliente", id=id))

    empresas = []
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    if current_user.rol == "superadmin":
        empresas = buscar_empresas_para_selector(empresa_q, cliente.empresa_id)

    return render_template(
        "crm/editar_cliente.html",
        cliente=cliente,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@crm_bp.route("/clientes/eliminar/<int:id>", methods=["POST"])
@login_required
def eliminar_cliente(id):
    """
    Elimina lógicamente un cliente (Soft Delete).
    Fix #10: Usa datetime.now(timezone.utc) en lugar del deprecated utcnow().
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)

    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    try:
        nombre = cliente.nombre
        emp_id = cliente.empresa_id
        cliente.deleted_at = datetime.now(timezone.utc)  # Fix #10
        db.session.commit()
        registrar_auditoria(f"Eliminó lógicamente cliente: {nombre}", empresa_id=emp_id)
        flash("Cliente enviado a la papelera con éxito.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error al eliminar cliente {id}: {e}")
        flash("Error al intentar eliminar el cliente.", "danger")

    return redirect(url_for("crm.listar_clientes", empresa_id=emp_id))


@crm_bp.route("/clientes/papelera")
@login_required
def papelera():
    """
    Muestra la papelera de reciclaje con los clientes eliminados lógicamente.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    empresa_id = _empresa_id_segura()
    if current_user.rol == "superadmin" and empresa_id is None:
        return redirect(url_for("crm.listar_clientes"))
    page = max(request.args.get("page", 1, type=int), 1)
    query = Cliente.query.filter(Cliente.deleted_at.isnot(None))
    if current_user.rol == "superadmin":
        query = query.options(selectinload(Cliente.empresa))
    query = query.filter_by(empresa_id=empresa_id)
    pagination = query.order_by(Cliente.deleted_at.desc(), Cliente.id.desc()).paginate(
        page=page, per_page=50, error_out=False
    )
    return render_template(
        "crm/papelera.html",
        clientes=pagination.items,
        pagination=pagination,
        empresa_id=empresa_id,
    )


@crm_bp.route("/clientes/restaurar/<int:id>", methods=["POST"])
@login_required
def restaurar_cliente(id):
    """
    Restaura un cliente eliminado lógicamente.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)
    if (
        cliente.deleted_at is not None
        and current_user.rol != "superadmin"
        and not verificar_limite_clientes(cliente.empresa)
    ):
        flash("No puedes restaurar: alcanzaste el límite de tu plan.", "danger")
        return redirect(url_for("crm.papelera"))
    try:
        cliente.deleted_at = None
        db.session.commit()
        registrar_auditoria(
            f"Restauró cliente: {cliente.nombre}", empresa_id=cliente.empresa_id
        )
        flash("Cliente restaurado con éxito.", "success")
    except Exception:
        db.session.rollback()
        flash("Error al intentar restaurar el cliente.", "danger")
    return redirect(url_for("crm.papelera", empresa_id=cliente.empresa_id))


@crm_bp.route("/clientes/eliminar_permanente/<int:id>", methods=["POST"])
@login_required
def eliminar_permanente(id):
    """
    Elimina un cliente de forma definitiva de la base de datos.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)
    try:
        nombre = cliente.nombre
        emp_id = cliente.empresa_id
        if cliente.cotizaciones:
            flash("No se puede borrar: el cliente tiene cotizaciones.", "warning")
            return redirect(url_for("crm.papelera", empresa_id=emp_id))
        db.session.delete(cliente)
        db.session.commit()
        registrar_auditoria(
            f"Eliminó permanentemente cliente: {nombre}", empresa_id=emp_id
        )
        flash("Cliente eliminado definitivamente.", "success")
    except Exception:
        db.session.rollback()
        flash("Error al eliminar el cliente de forma permanente.", "danger")
    return redirect(url_for("crm.papelera", empresa_id=emp_id))


@crm_bp.route("/clientes/kanban")
@login_required
def kanban():
    """
    Vista de pipeline visual (Tablero Kanban) de clientes.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    empresa_id = _empresa_id_segura()
    if current_user.rol == "superadmin" and empresa_id is None:
        return redirect(url_for("crm.listar_clientes"))
    per_page = 20

    def paginar_estado(estado):
        query = Cliente.query.options(selectinload(Cliente.empresa)).filter_by(
            estado=estado, deleted_at=None, empresa_id=empresa_id
        )
        page = max(request.args.get(f"{estado}_page", 1, type=int), 1)
        return query.order_by(
            Cliente.fecha_creacion.desc(), Cliente.id.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)

    prospectos = paginar_estado("prospecto")
    activos = paginar_estado("activo")
    inactivos = paginar_estado("inactivo")

    eliminados_query = Cliente.query.filter(Cliente.deleted_at.isnot(None))
    eliminados_query = eliminados_query.filter_by(empresa_id=empresa_id)
    total_eliminados = eliminados_query.count()
    return render_template(
        "crm/kanban.html",
        prospectos=prospectos,
        activos=activos,
        inactivos=inactivos,
        total_eliminados=total_eliminados,
        empresa_id=empresa_id,
    )


@crm_bp.route("/clientes/cambiar_estado/<int:id>", methods=["POST"])
@login_required
def cambiar_estado(id):
    """
    Actualiza el estado de un cliente vía AJAX (usado en el tablero Kanban).
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        return jsonify({"status": "error", "message": "Acceso denegado"}), 403
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    data = request.get_json() or {}
    nuevo_estado = data.get("estado")
    if nuevo_estado not in ["prospecto", "activo", "inactivo"]:
        return jsonify({"status": "error", "message": "Estado inválido"}), 400

    estado_anterior = cliente.estado
    cliente.estado = nuevo_estado
    try:
        db.session.commit()
        registrar_auditoria(
            f"Cambió estado de cliente '{cliente.nombre}' de '{estado_anterior}' a '{nuevo_estado}'",
            empresa_id=cliente.empresa_id,
        )
        return jsonify(
            {"status": "success", "message": "Estado actualizado correctamente"}
        )
    except Exception:
        db.session.rollback()
        return (
            jsonify(
                {"status": "error", "message": "Error al guardar en base de datos"}
            ),
            500,
        )


@crm_bp.route("/clientes/exportar/csv")
@login_required
def exportar_csv():
    """
    Exporta la lista de clientes del tenant en formato CSV.
    Fix #17: Nueva funcionalidad de exportación.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    empresa_id = _empresa_id_segura()
    if current_user.rol == "superadmin" and empresa_id is None:
        return redirect(url_for("crm.listar_clientes"))
    query = Cliente.query.filter_by(deleted_at=None, empresa_id=empresa_id)

    registrar_auditoria("Exportó lista de clientes en CSV", empresa_id=empresa_id)

    def generar_csv():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["ID", "Nombre", "Email", "Teléfono", "Estado", "Fecha de Registro"]
        )
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for index, cliente in enumerate(
            query.order_by(Cliente.id.asc()).yield_per(500), start=1
        ):
            writer.writerow(
                [
                    cliente.id,
                    cliente.nombre,
                    cliente.email or "",
                    cliente.telefono or "",
                    cliente.estado,
                    (
                        cliente.fecha_creacion.strftime("%Y-%m-%d %H:%M")
                        if cliente.fecha_creacion
                        else ""
                    ),
                ]
            )
            if index % 500 == 0:
                yield output.getvalue()
                output.seek(0)
                output.truncate(0)

        if output.tell():
            yield output.getvalue()

    return Response(
        stream_with_context(generar_csv()),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=clientes_export.csv"},
    )
