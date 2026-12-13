from app.models import Empresa


def test_admin_no_puede_subir_de_plan_sin_pago(app, client):
    datos = {
        "nombre_empresa": "Acme",
        "email": "jefe@example.com",
        "password": "ClaveSegura123",
        "confirm_password": "ClaveSegura123",
    }
    app.config["WTF_CSRF_ENABLED"] = False
    client.post("/auth/registro", data=datos)
    client.post("/auth/login", data=datos)
    client.post("/billing/planes", data={"plan": "enterprise"})
    with app.app_context():
        assert Empresa.query.filter_by(nombre="Acme").one().plan == "free"
