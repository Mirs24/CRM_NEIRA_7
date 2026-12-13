import logging
import re
import unicodedata

from flask import (
    Blueprint,
    abort,
    request,
)
from flask_login import current_user  # type: ignore

from ..extensions import db
from ..models import (
    Empresa,
)

logger = logging.getLogger(__name__)

crm_bp = Blueprint("crm", __name__, url_prefix="/crm")
ESTRATEGIAS_ASIGNACION = {"menos_pendientes", "rotacion"}


def _empresa_id_segura():
    if current_user.rol == "superadmin":
        empresa_id = request.args.get("empresa_id", type=int)
        if empresa_id is not None and db.session.get(Empresa, empresa_id) is None:
            abort(404)
        return empresa_id
    if not current_user.empresa_id:
        abort(403)
    return current_user.empresa_id


def _cliente_del_tenant_o_404(cliente):
    if current_user.rol == "superadmin":
        return cliente
    if not current_user.empresa_id or cliente.empresa_id != current_user.empresa_id:
        abort(404)
    return cliente


def _telefono_llamada(telefono):
    if not telefono:
        return None
    telefono = str(telefono).strip()
    digitos = re.sub(r"[^0-9]", "", telefono)
    if not digitos:
        return None
    return ("+" if telefono.startswith("+") else "") + digitos


def _normalizar_cabecera_csv(valor):
    sin_acentos = unicodedata.normalize("NFKD", (valor or "").strip().casefold())
    return "".join(
        caracter for caracter in sin_acentos if not unicodedata.combining(caracter)
    )
