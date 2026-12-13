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
    assert (
        "inválido" in response.json["message"] or "revocado" in response.json["message"]
    )


def test_api_client_list_is_paginated_with_a_hard_page_size_limit(client, app):
    with app.app_context():
        empresa = Empresa(
            nombre="Empresa API Paginada", plan="pro", limite_clientes=200
        )
        db.session.add(empresa)
        db.session.commit()
        db.session.add_all(
            [
                Cliente(
                    nombre=f"Cliente API {index:03}",
                    empresa_id=empresa.id,
                    estado="prospecto",
                )
                for index in range(105)
            ]
        )
        usuario = Usuario(
            email="admin_paginado@example.com",
            password="TestPass123!",
            rol="admin",
            empresa_id=empresa.id,
        )
        raw_token = "cn_" + secrets.token_hex(24)
        usuario.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.add(usuario)
        db.session.commit()

    response = client.get(
        "/api/v1/clientes?page=2&per_page=500",
        headers={"Authorization": f"Bearer {raw_token}"},
    )

    assert response.status_code == 200
    assert len(response.json["data"]) == 5
    assert response.json["pagination"] == {
        "page": 2,
        "per_page": 100,
        "total": 105,
        "pages": 2,
        "has_next": False,
        "has_prev": True,
    }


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


def test_api_tenant_cannot_read_or_mutate_another_tenant_clients(client, app):
    with app.app_context():
        empresa_a = Empresa(nombre="API Tenant A", plan="pro", limite_clientes=100)
        empresa_b = Empresa(nombre="API Tenant B", plan="pro", limite_clientes=100)
        db.session.add_all([empresa_a, empresa_b])
        db.session.commit()

        cliente_a = Cliente(
            nombre="Cliente API A", empresa_id=empresa_a.id, estado="activo"
        )
        cliente_b = Cliente(
            nombre="Cliente API B", empresa_id=empresa_b.id, estado="activo"
        )
        usuario_a = Usuario(
            email="api-tenant-a@example.com",
            password="TestPass123!",
            rol="admin",
            empresa_id=empresa_a.id,
        )
        raw_token = "cn_" + secrets.token_hex(24)
        usuario_a.api_token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        db.session.add_all([cliente_a, cliente_b, usuario_a])
        db.session.commit()
        cliente_b_id = cliente_b.id

    headers = {"Authorization": f"Bearer {raw_token}"}
    list_response = client.get("/api/v1/clientes", headers=headers)
    detail_response = client.get(f"/api/v1/clientes/{cliente_b_id}", headers=headers)
    update_response = client.put(
        f"/api/v1/clientes/{cliente_b_id}",
        json={"nombre": "Intento de acceso"},
        headers=headers,
    )
    delete_response = client.delete(f"/api/v1/clientes/{cliente_b_id}", headers=headers)

    assert list_response.status_code == 200
    assert [row["nombre"] for row in list_response.json["data"]] == ["Cliente API A"]
    assert detail_response.status_code == 404
    assert update_response.status_code == 404
    assert delete_response.status_code == 404

    with app.app_context():
        cliente_b = db.session.get(Cliente, cliente_b_id)
        assert cliente_b.nombre == "Cliente API B"
        assert cliente_b.deleted_at is None
