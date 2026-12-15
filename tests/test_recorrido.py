"""Comprueba que las rutas GET no produzcan errores 500 para cada rol."""

import pytest

from app.extensions import db
from app.models import Usuario


@pytest.mark.parametrize("rol", ["admin", "usuario", "superadmin"])
def test_ninguna_ruta_get_falla_con_error_500(app, client, rol):
    app.config["WTF_CSRF_ENABLED"] = False
    datos = {
        "nombre_empresa": "Acme",
        "email": "jefe@example.com",
        "password": "ClaveSegura123",
        "confirm_password": "ClaveSegura123",
    }
    client.post("/auth/registro", data=datos)
    with app.app_context():
        usuario = Usuario.query.filter_by(email=datos["email"]).one()
        usuario.rol = rol
        if rol == "superadmin":
            usuario.empresa_id = None
        db.session.commit()
    client.post("/auth/login", data=datos)

    fallos = []
    for regla in app.url_map.iter_rules():
        url = str(regla.rule)
        if "static" in url or "logout" in url:
            continue
        for convertidor in ("<int:id>", "<int:cotizacion_id>", "<int:orden_id>"):
            url = url.replace(convertidor, "999")
        if "<" in url or "GET" not in regla.methods:
            continue
        if client.get(url).status_code >= 500:
            fallos.append(url)

    assert not fallos
