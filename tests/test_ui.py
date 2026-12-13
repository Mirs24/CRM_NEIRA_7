def test_panel_muestra_estados_y_modo_oscuro(app, client):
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
    html = client.get("/dashboard/", follow_redirects=True).get_data(as_text=True)
    assert "Clientes por estado (1)" in html
    assert "data-theme-toggle" in html
