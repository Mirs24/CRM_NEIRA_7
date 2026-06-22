from app import create_app
import re

app = create_app()
client = app.test_client()

r = client.get('/auth/login')
print('GET /auth/login status:', r.status_code)
html = r.text
match = re.search(r'name="csrf_token" value="([^"]+)"', html)
print('csrf token found:', bool(match))
if match:
    token = match.group(1)
    print('token prefix:', token[:40])
    post = client.post(
        '/auth/login',
        data={
            'csrf_token': token,
            'email': 'administracion@sistema.com',
            'password': '12345678'
        },
        follow_redirects=True,
    )
    print('POST status:', post.status_code)
    print('POST final URL:', post.request.path_url)
    print('POST contains dashboard?', 'Dashboard' in post.text or 'dashboard' in post.text.lower())
    print('POST contains login page?', 'Iniciar Sesión' in post.text)
    print('Response snippet:', post.text[:1500])
else:
    print('No token found in HTML')
