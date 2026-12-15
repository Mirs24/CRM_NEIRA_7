from flask import g

from app.extensions import db
from app.models import Cliente, Cotizacion, PermisoSeccion, Usuario
from app.utils.permisos_secciones import guardar_override_seccion


def _registrar_y_crear_cotizacion(app, client):
    app.config["WTF_CSRF_ENABLED"] = False
    datos = {
        "nombre_empresa": "Acme",
        "email": "jefe@example.com",
        "password": "ClaveSegura123",
        "confirm_password": "ClaveSegura123",
    }
    client.post("/auth/registro", data=datos)
    client.post("/auth/login", data=datos)
    client.post("/crm/clientes/nuevo", data={"nombre": "Ana", "estado": "activo"})
    client.post(
        "/crm/cotizaciones/nueva",
        data={
            "cliente_id": 1,
            "descripcion": "Pintado",
            "cantidad": "2",
            "precio": "50",
        },
    )
    return datos


def test_modulo_desactivado_por_empresa_no_afecta_otro_modulo(app, client):
    datos = _registrar_y_crear_cotizacion(app, client)
    assert client.get("/crm/cotizaciones").status_code == 200
    with app.app_context():
        usuario = Usuario.query.filter_by(email=datos["email"]).one()
        guardar_override_seccion(
            "modulo", usuario.empresa_id, "", "cotizaciones", False, None
        )
        db.session.commit()
    g.pop("_capacidades_secciones", None)

    assert client.get("/crm/cotizaciones").status_code == 403
    assert client.get("/crm/ordenes").status_code == 200


def test_cliente_con_cotizacion_no_se_elimina_permanentemente(app, client):
    _registrar_y_crear_cotizacion(app, client)

    respuesta = client.post("/crm/clientes/eliminar_permanente/1")

    assert respuesta.status_code == 302
    with app.app_context():
        assert Cliente.query.count() == 1
        assert Cotizacion.query.count() == 1


def test_usuario_solo_lectura_no_ve_acciones_de_gestion(app, client):
    datos = _registrar_y_crear_cotizacion(app, client)
    client.post("/crm/cotizaciones/1", data={"estado": "aprobada"})
    client.post("/crm/cotizaciones/1/orden")
    with app.app_context():
        usuario = Usuario.query.filter_by(email=datos["email"]).one()
        usuario.rol = "usuario"
        db.session.commit()
    g.pop("_capacidades_secciones", None)

    cotizaciones = client.get("/crm/cotizaciones").get_data(as_text=True)
    catalogo = client.get("/crm/servicios").get_data(as_text=True)
    cotizacion = client.get("/crm/cotizaciones/1").get_data(as_text=True)
    orden = client.get("/crm/ordenes/1").get_data(as_text=True)

    assert "Nueva" not in cotizaciones
    assert "Guardar" not in catalogo
    assert "Cambiar estado" not in cotizacion
    assert "orden de trabajo" not in cotizacion
    assert "Guardar orden" not in orden


def test_superadmin_guarda_modulos_por_empresa(app, client):
    datos = _registrar_y_crear_cotizacion(app, client)
    with app.app_context():
        usuario = Usuario.query.filter_by(email=datos["email"]).one()
        usuario.rol = "superadmin"
        usuario.empresa_id = None
        db.session.commit()
    g.pop("_capacidades_secciones", None)

    respuesta = client.post(
        "/admin/permisos-secciones",
        data={"modo": "modulos_empresas", "mod_ordenes_1": "on"},
    )

    assert respuesta.status_code == 302
    with app.app_context():
        estados = {
            permiso.seccion: permiso.puede_ver
            for permiso in PermisoSeccion.query.filter_by(nivel="modulo", scope_id=1)
        }
    assert estados == {"cotizaciones": False, "ordenes": True}
