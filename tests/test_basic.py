import os

from app import create_app


def test_app_creates_and_loads():
    os.environ["FLASK_ENV"] = "development"
    os.environ["SECRET_KEY"] = "test-secret-key-1234567890"
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    app = create_app()

    assert app is not None
    assert app.config["DEBUG"] is True
    assert app.config["SECRET_KEY"] == "test-secret-key-1234567890"


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["status"] == "ok"
