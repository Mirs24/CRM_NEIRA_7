from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Cotizacion, OrdenTrabajo, Usuario
from .comun import crm_bp
from .cotizaciones import _exigir, _propia


def _orden(orden_id):
    return (
        OrdenTrabajo.query.join(Cotizacion)
        .filter(
            OrdenTrabajo.id == orden_id,
            OrdenTrabajo.empresa_id == current_user.empresa_id,
            Cotizacion.empresa_id == current_user.empresa_id,
        )
        .first_or_404()
    )


def _tecnicos():
    return (
        Usuario.query.filter_by(empresa_id=current_user.empresa_id)
        .order_by(Usuario.email)
        .all()
    )


@crm_bp.route("/cotizaciones/<int:cotizacion_id>/orden", methods=["POST"])
@login_required
def crear_orden(cotizacion_id):
    _exigir("clients.manage_own")
    cotizacion = _propia(cotizacion_id)
    if cotizacion.estado != "aprobada":
        flash("La cotización debe estar aprobada.", "warning")
        return redirect(url_for("crm.ver_cotizacion", cotizacion_id=cotizacion.id))

    orden = cotizacion.orden
    if orden is None:
        orden = OrdenTrabajo(empresa_id=current_user.empresa_id, cotizacion=cotizacion)
        db.session.add(orden)
        db.session.commit()
    return redirect(url_for("crm.ver_orden", orden_id=orden.id))


@crm_bp.route("/ordenes")
@login_required
def listar_ordenes():
    _exigir("clients.view_own")
    query = OrdenTrabajo.query.filter_by(empresa_id=current_user.empresa_id)
    tecnicos = _tecnicos()

    estado = request.args.get("estado", "")
    if estado and estado not in OrdenTrabajo.ESTADOS:
        abort(400)
    if estado:
        query = query.filter_by(estado=estado)

    raw_tecnico_id = request.args.get("tecnico_id", "").strip()
    try:
        tecnico_id = int(raw_tecnico_id) if raw_tecnico_id else None
    except ValueError:
        abort(400)
    if tecnico_id is not None:
        if tecnico_id not in {tecnico.id for tecnico in tecnicos}:
            abort(400)
        query = query.filter_by(tecnico_id=tecnico_id)

    pagina = query.order_by(OrdenTrabajo.id.desc()).paginate(
        page=max(request.args.get("page", 1, type=int), 1),
        per_page=20,
        error_out=False,
    )
    return render_template(
        "crm/ordenes.html",
        pagina=pagina,
        tecnicos=tecnicos,
        estados=OrdenTrabajo.ESTADOS,
        estado=estado,
        tecnico_id=tecnico_id,
    )


@crm_bp.route("/ordenes/<int:orden_id>", methods=["GET", "POST"])
@login_required
def ver_orden(orden_id):
    _exigir("clients.view_own")
    orden = _orden(orden_id)
    tecnicos = _tecnicos()
    if request.method == "POST":
        _exigir("clients.manage_own")
        estado = request.form.get("estado")
        raw_tecnico_id = request.form.get("tecnico_id", "").strip()
        try:
            tecnico_id = int(raw_tecnico_id) if raw_tecnico_id else None
        except ValueError:
            abort(400)

        if estado not in OrdenTrabajo.ESTADOS or (
            tecnico_id is not None
            and tecnico_id not in {tecnico.id for tecnico in tecnicos}
        ):
            abort(400)
        try:
            fecha = request.form.get("fecha_programada")
            orden.fecha_programada = date.fromisoformat(fecha) if fecha else None
        except ValueError:
            abort(400)

        orden.estado = estado
        orden.tecnico_id = tecnico_id
        orden.direccion = request.form.get("direccion", "").strip()[:250]
        db.session.commit()
        flash("Orden actualizada.", "success")
        return redirect(url_for("crm.ver_orden", orden_id=orden.id))
    return render_template("crm/orden.html", o=orden, tecnicos=tecnicos)
