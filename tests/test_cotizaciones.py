from app.models import Cotizacion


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
