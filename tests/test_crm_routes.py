import re

from app.models import Cliente

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def get_csrf_token(response):
    html = response.data.decode("utf-8")
    match = CSRF_RE.search(html)
    assert match, "No CSRF token found in response"
    return match.group(1)


def register_and_login(client, email="crmuser@example.com"):
    # Register
    resp = client.get("/auth/registro", base_url="http://localhost")
    csrf = get_csrf_token(resp)
    data = {
        "nombre_empresa": "CRM Company",
        "email": email,
        "password": "TestPass123!",
        "confirm_password": "TestPass123!",
        "csrf_token": csrf,
    }
    r = client.post(
        "/auth/registro",
        data=data,
        headers={"Referer": "http://localhost/auth/registro"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert r.status_code == 200
    assert b"Registro exitoso" in r.data

    # Login
    resp = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(resp)
    login_data = {"email": email, "password": "TestPass123!", "csrf_token": csrf}
    r = client.post(
        "/auth/login",
        data=login_data,
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert r.status_code == 200
    assert b"Bienvenido de nuevo" in r.data


def test_create_and_export_client_csv(client):
    register_and_login(client)

    # Open crear_cliente page to get csrf
    resp = client.get("/crm/clientes/nuevo", base_url="http://localhost")
    assert resp.status_code == 200
    csrf = get_csrf_token(resp)

    # Create client
    form = {
        "nombre": "Cliente Prueba",
        "email": "cliente@prueba.com",
        "telefono": "12345678",
        "estado": "prospecto",
        "csrf_token": csrf,
    }
    r = client.post(
        "/crm/clientes/nuevo",
        data=form,
        headers={"Referer": "http://localhost/crm/clientes/nuevo"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert r.status_code == 200
    assert "Cliente registrado con éxito" in r.get_data(as_text=True)

    # Ensure client exists in DB
    cliente = Cliente.query.filter_by(nombre="Cliente Prueba").first()
    assert cliente is not None

    # Export CSV
    r = client.get("/crm/clientes/exportar/csv", base_url="http://localhost")
    assert r.status_code == 200
    assert r.mimetype == "text/csv"
    text = r.data.decode("utf-8")
    assert "Nombre" in text or "Nombre" in text


def test_change_state_ajax(client):
    register_and_login(client, email="crmajax@example.com")

    # Create a client via form
    resp = client.get("/crm/clientes/nuevo", base_url="http://localhost")
    csrf = get_csrf_token(resp)
    form = {"nombre": "AJAX Cliente", "csrf_token": csrf}
    r = client.post(
        "/crm/clientes/nuevo",
        data=form,
        headers={"Referer": "http://localhost/crm/clientes/nuevo"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert r.status_code == 200

    cliente = Cliente.query.filter_by(nombre="AJAX Cliente").first()
    assert cliente is not None

    # Get CSRF token from kanban (AJAX uses header)
    resp = client.get("/crm/clientes/kanban", base_url="http://localhost")
    csrf = get_csrf_token(resp)

    # Change state via AJAX
    r = client.post(
        f"/crm/clientes/cambiar_estado/{cliente.id}",
        json={"estado": "activo"},
        headers={"X-CSRFToken": csrf, "Referer": "http://localhost/crm/clientes/kanban"},
        base_url="http://localhost",
    )
    assert r.status_code == 200
    data = r.get_json()
    assert data.get("status") == "success"

