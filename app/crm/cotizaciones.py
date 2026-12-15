from decimal import Decimal, InvalidOperation

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import MultiDict

from ..extensions import db
from ..models import Cliente, Cotizacion, CotizacionItem, Servicio
from ..utils.permissions import user_has_permission
from .comun import crm_bp

MAX_ITEMS = 500


def _exigir(permiso):
    if not current_user.empresa_id or not user_has_permission(current_user, permiso):
        abort(403)


def _propia(cotizacion_id):
    return Cotizacion.query.filter_by(
        id=cotizacion_id, empresa_id=current_user.empresa_id
    ).first_or_404()


def _catalogo():
    return (
        Servicio.query.filter_by(empresa_id=current_user.empresa_id)
        .order_by(Servicio.nombre)
        .all()
    )


def _leer_items(form):
    descripciones = form.getlist("descripcion")
    cantidades = form.getlist("cantidad")
    precios = form.getlist("precio")
    if not (len(descripciones) == len(cantidades) == len(precios) <= MAX_ITEMS):
        return None

    items = []
    for descripcion, cantidad, precio in zip(descripciones, cantidades, precios):
        descripcion = descripcion.strip()
        if not descripcion:
            continue
        try:
            cantidad_decimal = Decimal(cantidad)
            precio_decimal = Decimal(precio)
        except (InvalidOperation, TypeError, ValueError):
            return None
        if not (cantidad_decimal.is_finite() and precio_decimal.is_finite()):
            return None
        if not (0 < cantidad_decimal <= 100000 and 0 <= precio_decimal <= 10000000):
            return None
        items.append(
            CotizacionItem(
                descripcion=descripcion[:250],
                cantidad=cantidad_decimal,
                precio=precio_decimal,
            )
        )
    return items


@crm_bp.route("/cotizaciones")
@login_required
def listar_cotizaciones():
    _exigir("quotes.view")
    pagina = (
        Cotizacion.query.filter_by(empresa_id=current_user.empresa_id)
        .order_by(Cotizacion.numero.desc())
        .paginate(
            page=max(request.args.get("page", 1, type=int), 1),
            per_page=20,
            error_out=False,
        )
    )
    return render_template("crm/cotizaciones.html", pagina=pagina)


@crm_bp.route("/cotizaciones/nueva", methods=["GET", "POST"])
@login_required
def crear_cotizacion():
    _exigir("quotes.manage")
    clientes = Cliente.query.filter_by(
        empresa_id=current_user.empresa_id, deleted_at=None
    ).order_by(Cliente.nombre)
    if request.method == "POST":
        cliente = clientes.filter(
            Cliente.id == request.form.get("cliente_id", type=int)
        ).first()
        items = _leer_items(request.form)
        if not cliente or not items:
            flash("Elige un cliente y completa al menos un servicio válido.", "danger")
        else:
            for _ in range(5):
                ultimo = (
                    db.session.query(func.max(Cotizacion.numero))
                    .filter_by(empresa_id=current_user.empresa_id)
                    .scalar()
                )
                numero = (ultimo or 0) + 1
                cotizacion = Cotizacion(
                    empresa_id=current_user.empresa_id,
                    cliente_id=cliente.id,
                    numero=numero,
                    notas=request.form.get("notas", "").strip()[:2000],
                    items=_leer_items(request.form),
                )
                db.session.add(cotizacion)
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    existe_numero = Cotizacion.query.filter_by(
                        empresa_id=current_user.empresa_id, numero=numero
                    ).first()
                    if existe_numero is None:
                        raise
                    continue
                return redirect(
                    url_for("crm.ver_cotizacion", cotizacion_id=cotizacion.id)
                )
            flash("No se pudo guardar. Inténtalo otra vez.", "danger")
    return render_template(
        "crm/cotizacion_nueva.html", catalogo=_catalogo(), clientes=clientes.all()
    )


@crm_bp.route("/cotizaciones/<int:cotizacion_id>/editar", methods=["GET", "POST"])
@login_required
def editar_cotizacion(cotizacion_id):
    _exigir("quotes.manage")
    cotizacion = _propia(cotizacion_id)
    if cotizacion.estado != "borrador":
        flash("Solo se pueden editar cotizaciones en borrador.", "warning")
        return redirect(url_for("crm.ver_cotizacion", cotizacion_id=cotizacion.id))
    if request.method == "POST":
        items = _leer_items(request.form)
        if not items:
            flash("Completa al menos un servicio válido.", "danger")
        else:
            cotizacion.items = items
            cotizacion.notas = request.form.get("notas", "").strip()[:2000]
            db.session.commit()
            return redirect(url_for("crm.ver_cotizacion", cotizacion_id=cotizacion.id))
    return render_template(
        "crm/cotizacion_nueva.html",
        c=cotizacion,
        catalogo=_catalogo(),
        clientes=[cotizacion.cliente],
    )


@crm_bp.route("/cotizaciones/<int:cotizacion_id>", methods=["GET", "POST"])
@login_required
def ver_cotizacion(cotizacion_id):
    _exigir("quotes.view")
    cotizacion = _propia(cotizacion_id)
    if request.method == "POST":
        _exigir("quotes.manage")
        estado = request.form.get("estado")
        if estado not in Cotizacion.ESTADOS:
            abort(400)
        if cotizacion.orden:
            flash("Tiene una orden de trabajo; ya no puede cambiar.", "warning")
            return redirect(url_for("crm.ver_cotizacion", cotizacion_id=cotizacion.id))
        cotizacion.estado = estado
        db.session.commit()
        return redirect(url_for("crm.ver_cotizacion", cotizacion_id=cotizacion.id))

    numero = "".join(
        caracter
        for caracter in (cotizacion.cliente.telefono or "")
        if caracter.isdigit()
    )
    if len(numero) == 9:
        numero = "51" + numero
    return render_template(
        "crm/cotizacion.html",
        c=cotizacion,
        whatsapp=numero if len(numero) >= 11 else None,
    )


@crm_bp.route("/servicios", methods=["GET", "POST"])
@login_required
def catalogo_servicios():
    _exigir("quotes.view")
    if request.method == "POST":
        _exigir("quotes.manage")
        items = _leer_items(
            MultiDict(
                {
                    "descripcion": request.form.get("nombre", ""),
                    "cantidad": "1",
                    "precio": request.form.get("precio", ""),
                }
            )
        )
        if not items:
            flash("Escribe un nombre y un precio válido.", "danger")
        else:
            servicio = Servicio.query.filter_by(
                empresa_id=current_user.empresa_id, nombre=items[0].descripcion
            ).first()
            if servicio is None:
                servicio = Servicio(
                    empresa_id=current_user.empresa_id,
                    nombre=items[0].descripcion,
                    precio=items[0].precio,
                )
            else:
                servicio.precio = items[0].precio
            db.session.add(servicio)
            db.session.commit()
        return redirect(url_for("crm.catalogo_servicios"))
    return render_template("crm/servicios.html", servicios=_catalogo())


@crm_bp.route("/servicios/<int:servicio_id>/eliminar", methods=["POST"])
@login_required
def eliminar_servicio(servicio_id):
    _exigir("quotes.manage")
    servicio = Servicio.query.filter_by(
        id=servicio_id, empresa_id=current_user.empresa_id
    ).first_or_404()
    db.session.delete(servicio)
    db.session.commit()
    return redirect(url_for("crm.catalogo_servicios"))
