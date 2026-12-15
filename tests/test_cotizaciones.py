from app.models import Cotizacion, Servicio


def test_crear_cotizacion_calcula_igv(app, client):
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
    respuesta = client.post(
        "/crm/cotizaciones/nueva",
        data={
            "cliente_id": 1,
            "descripcion": "Pintado",
            "cantidad": "2",
            "precio": "50",
        },
        follow_redirects=True,
    )
    assert "Total: S/ 118.00" in respuesta.get_data(as_text=True)
    assert "COT-0001" in client.get("/crm/cotizaciones").get_data(as_text=True)
    with app.app_context():
        assert Cotizacion.query.one().estado == "borrador"


def test_solo_se_edita_cotizacion_en_borrador(app, client):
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
    assert client.get("/crm/cotizaciones/nueva").status_code == 200
    client.post(
        "/crm/cotizaciones/nueva",
        data={
            "cliente_id": 1,
            "descripcion": "Pintado",
            "cantidad": "2",
            "precio": "50",
        },
    )

    formulario = client.get("/crm/cotizaciones/1/editar")
    assert formulario.status_code == 200
    assert b'value="Pintado"' in formulario.data

    editada = client.post(
        "/crm/cotizaciones/1/editar",
        data={"descripcion": "Gasfitería", "cantidad": "1", "precio": "200"},
        follow_redirects=True,
    )
    assert "Total: S/ 236.00" in editada.get_data(as_text=True)

    client.post("/crm/cotizaciones/1", data={"estado": "aprobada"})
    client.post(
        "/crm/cotizaciones/1/editar",
        data={"descripcion": "Gasfitería", "cantidad": "1", "precio": "1"},
    )
    assert "236.00" in client.get("/crm/cotizaciones/1").get_data(as_text=True)


def test_catalogo_guarda_actualiza_y_sugiere_servicios(app, client):
    app.config["WTF_CSRF_ENABLED"] = False
    datos = {
        "nombre_empresa": "Acme",
        "email": "jefe@example.com",
        "password": "ClaveSegura123",
        "confirm_password": "ClaveSegura123",
    }
    client.post("/auth/registro", data=datos)
    client.post("/auth/login", data=datos)

    client.post("/crm/servicios", data={"nombre": " Gasfitería ", "precio": "80"})
    client.post("/crm/servicios", data={"nombre": "Gasfitería", "precio": "95"})
    html = client.get("/crm/cotizaciones/nueva").get_data(as_text=True)

    assert 'value="Gasfitería"' in html
    assert 'data-precio="95.00"' in html
    with app.app_context():
        assert Servicio.query.count() == 1
        servicio = Servicio.query.one()
        assert str(servicio.precio) == "95.00"
        servicio_id = servicio.id

    listado = client.get("/crm/servicios")
    assert "Gasfitería" in listado.get_data(as_text=True)
    client.post(f"/crm/servicios/{servicio_id}/eliminar")
    with app.app_context():
        assert Servicio.query.count() == 0


def test_acepta_mas_de_ocho_items_en_cotizacion(app, client):
    test_crear_cotizacion_calcula_igv(app, client)
    datos = {
        "cliente_id": 1,
        "descripcion": ["Item"] * 12,
        "cantidad": ["1"] * 12,
        "precio": ["10"] * 12,
    }
    respuesta = client.post(
        "/crm/cotizaciones/nueva", data=datos, follow_redirects=True
    )
    assert "Total: S/ 141.60" in respuesta.get_data(as_text=True)
