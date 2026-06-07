# Paquete admin
from flask import Blueprint

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
from . import routes  # Importa las rutas para registrar los endpoints
