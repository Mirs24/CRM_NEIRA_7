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
    client.post(
        "/crm/clientes/nuevo",
        data={"nombre": "Ana", "estado": "activo", "telefono": "999111222"},
    )
    html = client.get("/dashboard/", follow_redirects=True).get_data(as_text=True)
    assert "Clientes por estado (1)" in html
    assert "data-theme-toggle" in html
    assert "acciones-rapidas" in html
    clientes_html = client.get("/crm/clientes").get_data(as_text=True)
    assert "https://wa.me/51999111222" in clientes_html


def test_login_muestra_el_diseno_moderno_y_control_de_contrasena(client):
    response = client.get("/auth/login")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "auth-shell" in html
    assert "modern.css" in html
    assert 'id="password"' in html
    assert "data-ver-clave" in html


def test_registro_usa_el_diseno_de_acceso_a_pantalla_completa(client):
    response = client.get("/auth/registro")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "auth-shell" in html
    assert "auth-box" in html
    assert "modern.css" in html


def test_menu_avisa_seguimientos_vencidos(app, client):
    from datetime import date, timedelta

    from app.extensions import db
    from app.models import Cliente, SeguimientoCliente, Usuario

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

    assert 'title="Seguimientos vencidos"' not in client.get(
        "/crm/clientes"
    ).get_data(as_text=True)

    with app.app_context():
        cliente = Cliente.query.one()
        usuario = Usuario.query.filter_by(email=datos["email"]).one()
        db.session.add(
            SeguimientoCliente(
                empresa_id=cliente.empresa_id,
                cliente_id=cliente.id,
                creado_por_id=usuario.id,
                tipo="tarea",
                titulo="Llamar",
                estado="pendiente",
                fecha_vencimiento=date.today() - timedelta(days=1),
            )
        )
        db.session.commit()

    assert 'title="Seguimientos vencidos">1<' in client.get(
        "/crm/clientes"
    ).get_data(as_text=True)
