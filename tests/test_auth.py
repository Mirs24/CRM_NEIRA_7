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


def test_login_clears_pre_auth_session_data(client):
    registration = client.get("/auth/registro", base_url="http://localhost")
    response = client.post(
        "/auth/registro",
        data={
            "nombre_empresa": "Session Rotation Company",
            "email": "session-rotation@example.com",
            "password": "TestPass123!",
            "confirm_password": "TestPass123!",
            "csrf_token": get_csrf_token(registration),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200

    with client.session_transaction() as browser_session:
        browser_session["pre_auth_marker"] = "must-not-survive-login"
        csrf_secret_before_login = browser_session["csrf_token"]

    login_page = client.get("/auth/login", base_url="http://localhost")
    response = client.post(
        "/auth/login",
        data={
            "email": "session-rotation@example.com",
            "password": "TestPass123!",
            "csrf_token": get_csrf_token(login_page),
        },
        base_url="http://localhost",
    )
    assert response.status_code == 302

    with client.session_transaction() as browser_session:
        assert "pre_auth_marker" not in browser_session
        assert "_user_id" in browser_session
        assert browser_session["csrf_token"] != csrf_secret_before_login


def test_login_rate_limits_attempts_per_account(client):
    login_page = client.get("/auth/login", base_url="http://localhost")
    csrf_token = get_csrf_token(login_page)

    for attempt in range(5):
        response = client.post(
            "/auth/login",
            data={
                "email": "target-account@example.com",
                "password": "incorrect-password",
                "csrf_token": csrf_token,
            },
            base_url="http://localhost",
            environ_overrides={"REMOTE_ADDR": f"203.0.113.{attempt + 1}"},
        )
        assert response.status_code == 200
        assert b"Email o contrase\xc3\xb1a incorrectos." in response.data

    limited_response = client.post(
        "/auth/login",
        data={
            "email": "target-account@example.com",
            "password": "incorrect-password",
            "csrf_token": csrf_token,
        },
        base_url="http://localhost",
        environ_overrides={"REMOTE_ADDR": "203.0.113.99"},
    )
    assert limited_response.status_code == 429


def test_login_verifies_dummy_hash_for_unknown_and_malformed_emails(
    client, monkeypatch
):
    import app.auth.routes as auth_routes

    verified = []

    def record_dummy_verification(password_hash, password):
        verified.append((password_hash, password))
        return False

    monkeypatch.setattr(auth_routes, "check_password_hash", record_dummy_verification)
    login_page = client.get("/auth/login", base_url="http://localhost")
    csrf_token = get_csrf_token(login_page)
    messages = []

    for email in ("missing-account@example.com", "not-an-email"):
        response = client.post(
            "/auth/login",
            data={
                "email": email,
                "password": "incorrect-password",
                "csrf_token": csrf_token,
            },
            base_url="http://localhost",
        )
        messages.append(response.get_data(as_text=True))

    assert len(verified) == 2
    assert all("Email o contraseña incorrectos." in message for message in messages)


def test_login_rejects_oversized_password_without_checking_user_hash(
    client, monkeypatch
):
    import app.auth.routes as auth_routes

    checked_passwords = []
    monkeypatch.setattr(
        auth_routes,
        "check_password_hash",
        lambda password_hash, password: checked_passwords.append(password) or False,
    )
    login_page = client.get("/auth/login", base_url="http://localhost")
    response = client.post(
        "/auth/login",
        data={
            "email": "administracion@sistema.com",
            "password": "x" * 1025,
            "csrf_token": get_csrf_token(login_page),
        },
        base_url="http://localhost",
    )

    assert response.status_code == 200
    assert "Email o contraseña incorrectos." in response.get_data(as_text=True)
    assert checked_passwords == ["oversized-login-password"]
