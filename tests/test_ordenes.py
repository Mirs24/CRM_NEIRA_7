from app.models import OrdenTrabajo, Usuario


def test_orden_requiere_aprobacion_y_filtra_tecnico_de_la_empresa(app, client):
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

    client.post("/crm/cotizaciones/1/orden")
    with app.app_context():
        assert OrdenTrabajo.query.count() == 0

    client.post("/crm/cotizaciones/1", data={"estado": "aprobada"})
    client.post("/crm/cotizaciones/1/orden")
    client.post("/crm/cotizaciones/1/orden")
    with app.app_context():
        assert OrdenTrabajo.query.count() == 1
        tecnico_id = Usuario.query.filter_by(email=datos["email"]).one().id

    invalida = client.post(
        "/crm/ordenes/1",
        data={"estado": "en proceso", "tecnico_id": "no-es-un-id"},
    )
    assert invalida.status_code == 400

    actualizada = client.post(
        "/crm/ordenes/1",
        data={
            "estado": "en proceso",
            "tecnico_id": str(tecnico_id),
            "fecha_programada": "2026-12-20",
            "direccion": "Av. Central 123",
        },
    )
    assert actualizada.status_code == 302
    client.post("/crm/cotizaciones/1", data={"estado": "borrador"})

    detalle = client.get("/crm/ordenes/1")
    assert detalle.status_code == 200
    assert "OT-0001" in detalle.get_data(as_text=True)

    with app.app_context():
        orden = OrdenTrabajo.query.one()
        assert orden.estado == "en proceso"
        assert orden.tecnico_id == tecnico_id
        assert orden.direccion == "Av. Central 123"
        assert orden.cotizacion.estado == "aprobada"

    listado = client.get(f"/crm/ordenes?estado=en%20proceso&tecnico_id={tecnico_id}")
    assert "OT-0001" in listado.get_data(as_text=True)
