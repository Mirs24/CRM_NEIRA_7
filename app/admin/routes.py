import logging

from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   url_for)
from flask_login import login_required

from app.models import Auditoria, Empresa, db
from app.utils.auditoria import registrar_auditoria
from app.utils.permissions import role_required

logger = logging.getLogger(__name__)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/empresas")
@login_required
@role_required("superadmin")
def listar_empresas():
    """
    Lista global de todas las empresas (solo para Superadmin).
    """
    empresas = Empresa.query.order_by(Empresa.nombre).all()
    return render_template("admin/empresas.html", empresas=empresas)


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
    pagination = Auditoria.query.order_by(Auditoria.timestamp.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return render_template(
        "admin/auditoria.html", pagination=pagination, logs=pagination.items
    )
