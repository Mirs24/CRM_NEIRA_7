import os

import pytest

from app import create_app
from app.extensions import db


@pytest.fixture(scope="function")
def app():
    os.environ["FLASK_ENV"] = "development"
    os.environ["SUPERADMIN_PASSWORD"] = "Admin123!"  # solo para pruebas
    os.environ["SECRET_KEY"] = "test-secret-key-1234567890"
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    app = create_app()
    ctx = app.app_context()
    ctx.push()
    try:
        yield app
    finally:
        db.session.remove()
        db.engine.dispose()
        ctx.pop()


@pytest.fixture(scope="function")
def client(app):
    with app.test_client() as client:
        yield client
