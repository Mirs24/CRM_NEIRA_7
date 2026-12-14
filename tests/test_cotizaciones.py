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
