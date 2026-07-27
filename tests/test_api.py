import hashlib
import secrets

from app.models import Cliente, Empresa, Usuario, db


def test_api_bearer_token_allows_superadmin(client, app):
    with app.app_context():
        superadmin = Usuario.query.filter_by(email="administracion@sistema.com").first()
        assert superadmin is not None
        raw_token = "cn_" + secrets.token_hex(24)
        superadmin.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.commit()

    response = client.get(
        "/api/v1/clientes",
        headers={"Authorization": f"Bearer {raw_token}"},
    )

    assert response.status_code == 200
    assert response.json["status"] == "success"


def test_api_bearer_token_rejects_free_plan(client, app):
    with app.app_context():
        empresa = Empresa(nombre="Empresa Free", plan="free", limite_clientes=5)
        db.session.add(empresa)
        db.session.commit()
        usuario = Usuario(
            email="admin_free@example.com",
            password="TestPass123!",
            rol="admin",
            empresa_id=empresa.id,
        )
        raw_token = "cn_" + secrets.token_hex(24)
        usuario.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.add(usuario)
        db.session.commit()

    response = client.get(
        "/api/v1/clientes",
        headers={"Authorization": f"Bearer {raw_token}"},
    )

    assert response.status_code == 403
    assert response.json["status"] == "error"
    assert "Free" in response.json["message"]


def test_api_bearer_token_requires_authorization_header(client):
    response = client.get("/api/v1/clientes")

    assert response.status_code == 401
    assert response.json["status"] == "error"
    assert "Authorization" in response.json["message"]


def test_api_bearer_token_rejects_invalid_token(client):
    response = client.get(
        "/api/v1/clientes",
        headers={"Authorization": "Bearer invalidtoken"},
    )

    assert response.status_code == 401
    assert response.json["status"] == "error"
    assert "inválido" in response.json["message"] or "revocado" in response.json["message"]


def test_api_pro_plan_crud_workflow(client, app):
    with app.app_context():
        empresa = Empresa(nombre="Empresa Pro", plan="pro", limite_clientes=100)
        db.session.add(empresa)
        db.session.commit()

        usuario = Usuario(
            email="admin_pro@example.com",
            password="TestPass123!",
            rol="admin",
            empresa_id=empresa.id,
        )
        raw_token = "cn_" + secrets.token_hex(24)
        usuario.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.add(usuario)
        db.session.commit()

    create_resp = client.post(
        "/api/v1/clientes",
        json={
            "nombre": "Cliente Pro",
            "email": "clientepro@example.com",
            "telefono": "123456789",
            "estado": "activo",
        },
        headers={"Authorization": f"Bearer {raw_token}"},
    )

    assert create_resp.status_code == 201
    assert create_resp.json["status"] == "success"
    cliente_id = create_resp.json["data"]["id"]
    assert cliente_id is not None

    get_resp = client.get(
        f"/api/v1/clientes/{cliente_id}",
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert get_resp.status_code == 200
    assert get_resp.json["data"]["nombre"] == "Cliente Pro"

    update_resp = client.put(
        f"/api/v1/clientes/{cliente_id}",
        json={"telefono": "987654321"},
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert update_resp.status_code == 200
    assert update_resp.json["status"] == "success"
    assert update_resp.json["data"]["telefono"] == "987654321"

    delete_resp = client.delete(
        f"/api/v1/clientes/{cliente_id}",
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert delete_resp.status_code == 200
    assert delete_resp.json["status"] == "success"

    with app.app_context():
        cliente = db.session.get(Cliente, cliente_id)
        assert cliente is not None
        assert cliente.deleted_at is not None


def test_api_superadmin_create_requires_empresa_id(client, app):
    with app.app_context():
        superadmin = Usuario.query.filter_by(email="administracion@sistema.com").first()
        assert superadmin is not None
        raw_token = "cn_" + secrets.token_hex(24)
        superadmin.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.commit()

    response = client.post(
        "/api/v1/clientes",
        json={"nombre": "Cliente Global"},
        headers={"Authorization": f"Bearer {raw_token}"},
    )

    assert response.status_code == 400
    assert response.json["status"] == "error"
    assert "empresa_id" in response.json["message"]
