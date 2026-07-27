import csv
import io
import logging
from datetime import datetime, timezone

from flask import (Blueprint, Response, abort, flash, jsonify, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required  # type: ignore

from ..extensions import db
from ..models import Cliente
from ..utils.auditoria import registrar_auditoria
from ..utils.permissions import verificar_limite_clientes

logger = logging.getLogger(__name__)


crm_bp = Blueprint("crm", __name__, url_prefix="/crm")


@crm_bp.route("/clientes")
@login_required
def listar_clientes():
    """
    Lista todos los clientes con paginación. Los Superadmins ven todo; administradores/usuarios ven los de su tenant.
    """
    page = request.args.get("page", 1, type=int)
    per_page = 20
    if current_user.rol == "superadmin":
        pagination = (
            Cliente.query.filter_by(deleted_at=None)
            .order_by(Cliente.fecha_creacion.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )
        total_eliminados = Cliente.query.filter(Cliente.deleted_at.isnot(None)).count()
    else:
        pagination = (
            Cliente.query.filter_by(empresa_id=current_user.empresa_id, deleted_at=None)
            .order_by(Cliente.fecha_creacion.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )
        total_eliminados = (
            Cliente.query.filter_by(empresa_id=current_user.empresa_id)
            .filter(Cliente.deleted_at.isnot(None))
            .count()
        )
    return render_template(
        "crm/listar_clientes.html",
        clientes=pagination.items,
        pagination=pagination,
        total_eliminados=total_eliminados,
    )


@crm_bp.route("/clientes/nuevo", methods=["GET", "POST"])
@login_required
def crear_cliente():
    """
    Registra un nuevo cliente validando que el inquilino no supere el límite de su plan.
    """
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
            return redirect(url_for("crm.listar_clientes"))
        except Exception:
            db.session.rollback()
            logger.error("Error al registrar cliente '%s'", nombre)
            flash("Error al registrar cliente en la base de datos.", "danger")
            return redirect(url_for("crm.crear_cliente"))

    from app.models import Empresa

    empresas = []
    if current_user.rol == "superadmin":
        empresas = Empresa.query.order_by(Empresa.nombre).all()

    return render_template("crm/crear_cliente.html", empresas=empresas)


@crm_bp.route("/clientes/editar/<int:id>", methods=["GET", "POST"])
@login_required
def editar_cliente(id):
    """
    Edita la información del cliente validando pertenencia al inquilino.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)

    # Validar permisos tenant
    if (
        current_user.rol != "superadmin"
        and cliente.empresa_id != current_user.empresa_id
    ):
        flash("Acceso denegado: Este cliente pertenece a otra organización.", "danger")
        return redirect(url_for("crm.listar_clientes"))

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
            return redirect(url_for("crm.listar_clientes"))
        except Exception:
            db.session.rollback()
            flash("Ocurrió un error al actualizar los datos.", "danger")
            return redirect(url_for("crm.editar_cliente", id=id))

    from app.models import Empresa

    empresas = []
    if current_user.rol == "superadmin":
        empresas = Empresa.query.order_by(Empresa.nombre).all()

    return render_template(
        "crm/editar_cliente.html", cliente=cliente, empresas=empresas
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

    if (
        current_user.rol != "superadmin"
        and cliente.empresa_id != current_user.empresa_id
    ):
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))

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

    return redirect(url_for("crm.listar_clientes"))


@crm_bp.route("/clientes/papelera")
@login_required
def papelera():
    """
    Muestra la papelera de reciclaje con los clientes eliminados lógicamente.
    """
    if current_user.rol == "superadmin":
        clientes = Cliente.query.filter(Cliente.deleted_at.isnot(None)).all()
    else:
        clientes = (
            Cliente.query.filter_by(empresa_id=current_user.empresa_id)
            .filter(Cliente.deleted_at.isnot(None))
            .all()
        )
    return render_template("crm/papelera.html", clientes=clientes)


@crm_bp.route("/clientes/restaurar/<int:id>", methods=["POST"])
@login_required
def restaurar_cliente(id):
    """
    Restaura un cliente eliminado lógicamente.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    if (
        current_user.rol != "superadmin"
        and cliente.empresa_id != current_user.empresa_id
    ):
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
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
    return redirect(url_for("crm.papelera"))


@crm_bp.route("/clientes/eliminar_permanente/<int:id>", methods=["POST"])
@login_required
def eliminar_permanente(id):
    """
    Elimina un cliente de forma definitiva de la base de datos.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    if (
        current_user.rol != "superadmin"
        and cliente.empresa_id != current_user.empresa_id
    ):
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    try:
        nombre = cliente.nombre
        emp_id = cliente.empresa_id
        db.session.delete(cliente)
        db.session.commit()
        registrar_auditoria(
            f"Eliminó permanentemente cliente: {nombre}", empresa_id=emp_id
        )
        flash("Cliente eliminado definitivamente.", "success")
    except Exception:
        db.session.rollback()
        flash("Error al eliminar el cliente de forma permanente.", "danger")
    return redirect(url_for("crm.papelera"))


@crm_bp.route("/clientes/kanban")
@login_required
def kanban():
    """
    Vista de pipeline visual (Tablero Kanban) de clientes.
    """
    if current_user.rol == "superadmin":
        clientes = Cliente.query.filter_by(deleted_at=None).all()
        total_eliminados = Cliente.query.filter(Cliente.deleted_at.isnot(None)).count()
    else:
        clientes = Cliente.query.filter_by(
            empresa_id=current_user.empresa_id, deleted_at=None
        ).all()
        total_eliminados = (
            Cliente.query.filter_by(empresa_id=current_user.empresa_id)
            .filter(Cliente.deleted_at.isnot(None))
            .count()
        )
    return render_template(
        "crm/kanban.html", clientes=clientes, total_eliminados=total_eliminados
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
    if (
        current_user.rol != "superadmin"
        and cliente.empresa_id != current_user.empresa_id
    ):
        return jsonify({"status": "error", "message": "Acceso denegado"}), 403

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
    if current_user.rol == "superadmin":
        clientes = Cliente.query.filter_by(deleted_at=None).all()
    else:
        clientes = Cliente.query.filter_by(
            empresa_id=current_user.empresa_id, deleted_at=None
        ).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["ID", "Nombre", "Email", "Teléfono", "Estado", "Fecha de Registro"]
    )
    for c in clientes:
        writer.writerow(
            [
                c.id,
                c.nombre,
                c.email or "",
                c.telefono or "",
                c.estado,
                c.fecha_creacion.strftime("%Y-%m-%d %H:%M") if c.fecha_creacion else "",
            ]
        )

    registrar_auditoria(
        "Exportó lista de clientes en CSV", empresa_id=current_user.empresa_id
    )

    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=clientes_export.csv"},
    )
