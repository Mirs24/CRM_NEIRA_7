import hashlib
import logging
import secrets

from flask import (Blueprint, flash, redirect, render_template, request,
                   session, url_for)
from flask_login import current_user, login_required

from app.models import db
from app.utils.auditoria import registrar_auditoria
from app.utils.permissions import role_required

logger = logging.getLogger(__name__)

billing_bp = Blueprint("billing", __name__, url_prefix="/billing")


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
        if nuevo_plan in ["free", "pro", "enterprise"]:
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
