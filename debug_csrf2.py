import os
import re

from app import create_app

os.environ["FLASK_ENV"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key-1234567890"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
app = create_app()
client = app.test_client()
res = client.get("/auth/registro")
print("GET", res.status_code)
print("SET-COOKIE", res.headers.get("Set-Cookie"))
html = res.data.decode("utf-8")
m = re.search(r'name="csrf_token" value="([^"]+)"', html)
print("TOKEN", m.group(1) if m else None)
post = client.post(
    "/auth/registro",
    data={
        "nombre_empresa": "Test Co",
        "email": "usuario@example.com",
        "password": "TestPass123!",
        "confirm_password": "TestPass123!",
        "csrf_token": m.group(1) if m else "",
    },
    headers={"Referer": "http://localhost/auth/registro"},
    follow_redirects=True,
)
print("POST", post.status_code)
print(post.data.decode("utf-8"))
