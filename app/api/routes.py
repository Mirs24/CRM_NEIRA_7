import logging
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from app.models import Cliente, db
from app.utils.api_auth import token_required
from app.utils.auditoria import registrar_auditoria
from app.utils.permissions import user_has_permission, verificar_limite_clientes

logger = logging.getLogger(__name__)

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


def _validar(data):
    """Devuelve un mensaje de error si los datos no son válidos."""
    if not isinstance(data, dict):
        return "El cuerpo debe ser un objeto JSON"
    for campo, maximo in (("nombre", 150), ("email", 150), ("telefono", 50)):
        valor = data.get(campo)
        if valor is not None and (not isinstance(valor, str) or len(valor) > maximo):
            return f"El campo '{campo}' debe ser texto de máximo {maximo} caracteres"
    if data.get("estado") not in (None, "", "prospecto", "activo", "inactivo"):
        return "El estado debe ser prospecto, activo o inactivo"
    return None


def _sin_permiso_de_escritura():
    return g.api_user.rol != "superadmin" and not user_has_permission(
        g.api_user, "clients.manage_own"
    )


@api_bp.before_request
def _limitar_tamano():
    if (request.content_length or 0) > 64 * 1024:
        return jsonify({"status": "error", "message": "Petición demasiado grande"}), 413


@api_bp.route("/clientes", methods=["GET"])
@token_required
def get_clientes():
    """
    Obtiene una página de clientes pertenecientes al tenant autenticado.
    Si es Superadmin, consulta todos los clientes del sistema.
    """
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 50, type=int), 1), 100)
    query = Cliente.query.filter_by(deleted_at=None)
    if g.api_user.rol != "superadmin":
        query = query.filter_by(empresa_id=g.api_empresa.id)
    pagination = query.order_by(Cliente.id.asc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    res = []
    for c in pagination.items:
        res.append(
            {
                "id": c.id,
                "nombre": c.nombre,
                "email": c.email,
                "telefono": c.telefono,
                "estado": c.estado,
            }
        )
    return jsonify(
        {
            "status": "success",
            "data": res,
            "pagination": {
                "page": pagination.page,
                "per_page": pagination.per_page,
                "total": pagination.total,
                "pages": pagination.pages,
                "has_next": pagination.has_next,
                "has_prev": pagination.has_prev,
            },
        }
    )


@api_bp.route("/clientes", methods=["POST"])
@token_required
def create_cliente():
    """
    Crea un nuevo cliente para el tenant autenticado, validando los límites de su plan.
    Si es Superadmin, se debe especificar la 'empresa_id' en el cuerpo.
    """
    if _sin_permiso_de_escritura():
        return jsonify({"status": "error", "message": "Sin permiso"}), 403
    data = request.get_json(silent=True) or {}
    error = _validar(data)
    if error:
        return jsonify({"status": "error", "message": error}), 400
    nombre = data.get("nombre")
    email = data.get("email")
    telefono = data.get("telefono")
    estado = data.get("estado") or "prospecto"

    if not nombre:
        return (
            jsonify({"status": "error", "message": "El campo 'nombre' es obligatorio"}),
            400,
        )

    if g.api_user.rol == "superadmin":
        empresa_id_form = data.get("empresa_id")
        if not empresa_id_form:
            return (
                jsonify(
                    {
                        "status": "error",
                        "message": "El campo 'empresa_id' es obligatorio para el Superadmin",
                    }
                ),
                400,
            )
        empresa_id = int(empresa_id_form)
    else:
        if not verificar_limite_clientes(g.api_empresa):
            return (
                jsonify(
                    {
                        "status": "error",
                        "message": f"Límite excedido: Tu plan actual ({g.api_empresa.plan.capitalize()}) no permite registrar más clientes (Límite: {g.api_empresa.limite_clientes}).",
                    }
                ),
                403,
            )
        empresa_id = g.api_empresa.id

    nuevo_cliente = Cliente(
        nombre=nombre,
        email=email,
        telefono=telefono,
        estado=estado,
        empresa_id=empresa_id,
    )
    db.session.add(nuevo_cliente)
    db.session.commit()

    registrar_auditoria(
        f"Cliente '{nombre}' creado vía API REST", empresa_id=empresa_id
    )

    return (
        jsonify(
            {
                "status": "success",
                "message": "Cliente creado correctamente",
                "data": {
                    "id": nuevo_cliente.id,
                    "nombre": nuevo_cliente.nombre,
                    "email": nuevo_cliente.email,
                    "telefono": nuevo_cliente.telefono,
                    "estado": nuevo_cliente.estado,
                },
            }
        ),
        201,
    )


@api_bp.route("/clientes/<int:id>", methods=["GET"])
@token_required
def get_cliente_detail(id):
    """
    Obtiene el detalle de un cliente específico, garantizando aislamiento de tenant.
    """
    if g.api_user.rol == "superadmin":
        cliente = Cliente.query.filter_by(id=id, deleted_at=None).first()
    else:
        cliente = Cliente.query.filter_by(
            id=id, empresa_id=g.api_empresa.id, deleted_at=None
        ).first()

    if not cliente:
        return jsonify({"status": "error", "message": "Cliente no encontrado"}), 404

    return jsonify(
        {
            "status": "success",
            "data": {
                "id": cliente.id,
                "nombre": cliente.nombre,
                "email": cliente.email,
                "telefono": cliente.telefono,
                "estado": cliente.estado,
            },
        }
    )


@api_bp.route("/clientes/<int:id>", methods=["PUT"])
@token_required
def update_cliente(id):
    """
    Actualiza la información de un cliente específico, con validación de tenant.
    """
    if g.api_user.rol == "superadmin":
        cliente = Cliente.query.filter_by(id=id, deleted_at=None).first()
    else:
        cliente = Cliente.query.filter_by(
            id=id, empresa_id=g.api_empresa.id, deleted_at=None
        ).first()

    if not cliente:
        return jsonify({"status": "error", "message": "Cliente no encontrado"}), 404

    if _sin_permiso_de_escritura():
        return jsonify({"status": "error", "message": "Sin permiso"}), 403
    data = request.get_json(silent=True) or {}
    error = _validar(data)
    if error:
        return jsonify({"status": "error", "message": error}), 400
    cliente.nombre = data.get("nombre") or cliente.nombre
    cliente.email = data.get("email") if "email" in data else cliente.email
    cliente.telefono = data.get("telefono") if "telefono" in data else cliente.telefono
    cliente.estado = data.get("estado") or cliente.estado

    if g.api_user.rol == "superadmin" and "empresa_id" in data:
        cliente.empresa_id = int(data.get("empresa_id"))

    db.session.commit()
    registrar_auditoria(
        f"Cliente '{cliente.nombre}' modificado vía API REST",
        empresa_id=cliente.empresa_id,
    )

    return jsonify(
        {
            "status": "success",
            "message": "Cliente actualizado correctamente",
            "data": {
                "id": cliente.id,
                "nombre": cliente.nombre,
                "email": cliente.email,
                "telefono": cliente.telefono,
                "estado": cliente.estado,
            },
        }
    )


@api_bp.route("/clientes/<int:id>", methods=["DELETE"])
@token_required
def delete_cliente(id):
    """
    Elimina un cliente específico (Soft Delete).
    """
    if g.api_user.rol == "superadmin":
        cliente = Cliente.query.filter_by(id=id, deleted_at=None).first()
    else:
        cliente = Cliente.query.filter_by(
            id=id, empresa_id=g.api_empresa.id, deleted_at=None
        ).first()

    if not cliente:
        return jsonify({"status": "error", "message": "Cliente no encontrado"}), 404

    if _sin_permiso_de_escritura():
        return jsonify({"status": "error", "message": "Sin permiso"}), 403
    nombre = cliente.nombre
    cliente.deleted_at = datetime.now(timezone.utc)  # Fix #10
    db.session.commit()
    registrar_auditoria(
        f"Cliente '{nombre}' eliminado (Soft Delete) vía API REST",
        empresa_id=cliente.empresa_id,
    )

    return jsonify(
        {"status": "success", "message": f"Cliente '{nombre}' eliminado correctamente."}
    )
