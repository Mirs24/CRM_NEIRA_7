import re

from app.models import Usuario

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def get_csrf_token(response):
    html = response.data.decode("utf-8")
    match = CSRF_RE.search(html)
    assert match, "No CSRF token found in response"
    return match.group(1)


def test_register_and_login_user(client):
    response = client.get("/auth/registro", base_url="http://localhost")
    assert response.status_code == 200

    csrf_token = get_csrf_token(response)
    data = {
        "nombre_empresa": "Test Company",
        "email": "usuario@example.com",
        "password": "TestPass123!",
        "confirm_password": "TestPass123!",
        "csrf_token": csrf_token,
    }

    response = client.post(
        "/auth/registro",
        data=data,
        headers={"Referer": "http://localhost/auth/registro"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Registro exitoso" in response.data

    # Login with the newly created user
    response = client.get("/auth/login", base_url="http://localhost")
    assert response.status_code == 200
    csrf_token = get_csrf_token(response)

    login_data = {
        "email": "usuario@example.com",
        "password": "TestPass123!",
        "csrf_token": csrf_token,
    }
    response = client.post(
        "/auth/login",
        data=login_data,
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Bienvenido de nuevo" in response.data
    assert b"dashboard" in response.data or b"Bienvenido" in response.data


def test_superadmin_bootstrap_exists(client):
    response = client.get("/auth/login", base_url="http://localhost")
    assert response.status_code == 200
    csrf_token = get_csrf_token(response)

    login_data = {
        "email": "administracion@sistema.com",
        "password": "Admin123!",
        "csrf_token": csrf_token,
    }
    response = client.post(
        "/auth/login",
        data=login_data,
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Bienvenido de nuevo" in response.data
    usuario = Usuario.query.filter_by(email="administracion@sistema.com").first()
    assert usuario is not None
    assert usuario.rol == "superadmin"


def test_login_redirect_safety(client):
    response = client.get("/auth/login", base_url="http://localhost")
    assert response.status_code == 200
    csrf_token = get_csrf_token(response)

    login_data = {
        "email": "administracion@sistema.com",
        "password": "Admin123!",
        "csrf_token": csrf_token,
    }

    response = client.post(
        "/auth/login?next=http://evil.com/",
        data=login_data,
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["Location"].rstrip("/").endswith("/dashboard")
