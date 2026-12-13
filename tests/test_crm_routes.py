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


def test_dashboard_and_reports_render_responsive_interactive_views(client):
    from app.models import Cliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="dashboard-reports@example.com")
    usuario = Usuario.query.filter_by(email="dashboard-reports@example.com").first()
    assert usuario is not None
    app_db.session.add(
        Cliente(
            nombre="Cliente para reportes",
            empresa_id=usuario.empresa_id,
            estado="activo",
        )
    )
    app_db.session.commit()

    dashboard = client.get("/dashboard/", base_url="http://localhost")
    dashboard_html = dashboard.get_data(as_text=True)
    assert dashboard.status_code == 200
    assert "dashboard-welcome__panel" in dashboard_html
    assert "dashboard-quick-card" in dashboard_html

    reports = client.get("/dashboard/reportes", base_url="http://localhost")
    reports_html = reports.get_data(as_text=True)
    assert reports.status_code == 200
    assert "dashboard-report-metric" in reports_html
    assert "dashboard-report-chart" in reports_html
    assert "data-chart-toggle=" in reports_html
    assert "data-chart-download=" in reports_html
    assert "data-dashboard-print" in reports_html


def test_superadmin_has_a_single_global_management_center(client):
    from app.models import Usuario
    from app.models import db as app_db

    register_and_login(client, email="global-center@example.com")
    usuario = Usuario.query.filter_by(email="global-center@example.com").first()
    assert usuario is not None
    usuario.rol = "superadmin"
    app_db.session.commit()

    response = client.get("/admin/gestion", base_url="http://localhost")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Administración global" in html
    assert "Gestionar empresas" in html
    assert "Auditoría global" in html
    assert "Acceso a seguimientos" in html
    assert "Permisos por sección" in html
    assert "Fondo visual" in html
    assert "Aviso global" in html
    assert "Usuarios y roles" in html
    assert "Clientes por empresa" in html
    assert "admin-action-search" in html
    assert "data-admin-filter=" in html


def test_superadmin_client_views_require_a_company_and_never_combine_tenants(client):
    from app.models import Empresa, SeguimientoCliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="client-isolation-global@example.com")
    superadmin = Usuario.query.filter_by(
        email="client-isolation-global@example.com"
    ).first()
    assert superadmin is not None
    superadmin.rol = "superadmin"
    superadmin.empresa_id = None

    empresa_a = Empresa(nombre="Cartera Empresa A")
    empresa_b = Empresa(nombre="Cartera Empresa B")
    app_db.session.add_all([empresa_a, empresa_b])
    app_db.session.flush()
    cliente_a = Cliente(
        nombre="Contacto exclusivo A", empresa_id=empresa_a.id, estado="activo"
    )
    cliente_b = Cliente(
        nombre="Contacto exclusivo B", empresa_id=empresa_b.id, estado="activo"
    )
    app_db.session.add_all([cliente_a, cliente_b])
    app_db.session.flush()
    app_db.session.add_all(
        [
            SeguimientoCliente(
                empresa_id=empresa_a.id,
                cliente_id=cliente_a.id,
                tipo="tarea",
                titulo="Actividad exclusiva A",
            ),
            SeguimientoCliente(
                empresa_id=empresa_b.id,
                cliente_id=cliente_b.id,
                tipo="tarea",
                titulo="Actividad exclusiva B",
            ),
        ]
    )
    app_db.session.commit()

    global_list = client.get("/crm/clientes", base_url="http://localhost")
    global_html = global_list.get_data(as_text=True)
    assert global_list.status_code == 200
    assert "Contacto exclusivo A" not in global_html
    assert "Contacto exclusivo B" not in global_html
    assert "Selecciona una empresa" in global_html

    selected_list = client.get(
        f"/crm/clientes?empresa_id={empresa_a.id}", base_url="http://localhost"
    )
    selected_html = selected_list.get_data(as_text=True)
    assert selected_list.status_code == 200
    assert "Contacto exclusivo A" in selected_html
    assert "Contacto exclusivo B" not in selected_html

    global_followups = client.get(
        "/crm/seguimientos", base_url="http://localhost"
    ).get_data(as_text=True)
    assert "Actividad exclusiva A" not in global_followups
    assert "Actividad exclusiva B" not in global_followups
    selected_followups = client.get(
        f"/crm/seguimientos?empresa_id={empresa_a.id}",
        base_url="http://localhost",
    ).get_data(as_text=True)
    assert "Actividad exclusiva A" in selected_followups
    assert "Actividad exclusiva B" not in selected_followups

    export = client.get(
        f"/crm/clientes/exportar/csv?empresa_id={empresa_a.id}",
        base_url="http://localhost",
    )
    export_csv = export.get_data(as_text=True)
    assert export.status_code == 200
    assert "Contacto exclusivo A" in export_csv
    assert "Contacto exclusivo B" not in export_csv
    assert (
        client.get(
            "/crm/clientes/exportar/csv", base_url="http://localhost"
        ).status_code
        == 302
    )

    kanban = client.get(
        f"/crm/clientes/kanban?empresa_id={empresa_a.id}",
        base_url="http://localhost",
    )
    assert kanban.status_code == 200
    assert b"Contacto exclusivo A" in kanban.data
    assert b"Contacto exclusivo B" not in kanban.data
    assert (
        client.get("/crm/clientes/kanban", base_url="http://localhost").status_code
        == 302
    )

    dashboard = client.get("/dashboard/", base_url="http://localhost")
    assert "Clientes Totales" not in dashboard.get_data(as_text=True)


def test_superadmin_user_list_filters_by_company_role_and_email(client):
    from app.models import Empresa, Usuario
    from app.models import db as app_db

    register_and_login(client, email="user-filter-global@example.com")
    superadmin = Usuario.query.filter_by(email="user-filter-global@example.com").first()
    assert superadmin is not None
    superadmin.rol = "superadmin"
    superadmin.empresa_id = None

    empresa_a = Empresa(nombre="Usuarios Empresa A")
    empresa_b = Empresa(nombre="Usuarios Empresa B")
    app_db.session.add_all([empresa_a, empresa_b])
    app_db.session.flush()
    app_db.session.add_all(
        [
            Usuario(
                email="filtro-admin-a@example.com",
                password="TestPass123!",
                rol="admin",
                empresa_id=empresa_a.id,
            ),
            Usuario(
                email="filtro-usuario-a@example.com",
                password="TestPass123!",
                rol="usuario",
                empresa_id=empresa_a.id,
            ),
            Usuario(
                email="filtro-admin-b@example.com",
                password="TestPass123!",
                rol="admin",
                empresa_id=empresa_b.id,
            ),
        ]
    )
    app_db.session.commit()

    response = client.get(
        f"/dashboard/usuarios?empresa_id={empresa_a.id}&rol=admin&q=filtro-admin",
        base_url="http://localhost",
    )
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "filtro-admin-a@example.com" in html
    assert "Admin" in html
    assert "filtro-usuario-a@example.com" not in html
    assert "filtro-admin-b@example.com" not in html


def test_company_admin_has_a_single_company_management_center(client):
    register_and_login(client, email="company-center@example.com")

    dashboard = client.get("/dashboard/", base_url="http://localhost")
    dashboard_html = dashboard.get_data(as_text=True)
    assert "Administración de empresa" in dashboard_html

    response = client.get("/billing/gestion", base_url="http://localhost")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Administración de empresa" in html
    assert "Suscripción y plan" in html
    assert "Configuración API" in html
    assert "Acceso a seguimientos" in html
    assert "Permisos por sección" in html
    assert "company-action-search" in html
    assert "data-company-filter=" in html


def test_company_admin_can_configure_automatic_assignment_strategies(client):
    from datetime import date, timedelta

    from app.models import (
        Cliente,
        ConfiguracionAutomatizacionEmpresa,
        SeguimientoCliente,
        Usuario,
    )
    from app.models import db as app_db

    register_and_login(client, email="auto-assignment@example.com")
    admin = Usuario.query.filter_by(email="auto-assignment@example.com").first()
    assert admin is not None
    member = Usuario(
        email="auto-assignment-member@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=admin.empresa_id,
    )
    cliente = Cliente(
        nombre="Cliente para asignación",
        empresa_id=admin.empresa_id,
        estado="activo",
    )
    app_db.session.add_all([member, cliente])
    app_db.session.commit()

    settings = client.get(
        "/billing/automatizacion/asignacion", base_url="http://localhost"
    )
    assert settings.status_code == 200
    assert "menos tareas pendientes" in settings.get_data(as_text=True)
    csrf = get_csrf_token(settings)
    response = client.post(
        "/billing/automatizacion/asignacion",
        data={"csrf_token": csrf, "estrategia_asignacion": "menos_pendientes"},
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert ConfiguracionAutomatizacionEmpresa.query.filter_by(
        empresa_id=admin.empresa_id,
        estrategia_asignacion="menos_pendientes",
    ).first()

    app_db.session.add(
        SeguimientoCliente(
            empresa_id=admin.empresa_id,
            cliente_id=cliente.id,
            creado_por_id=admin.id,
            responsable_id=admin.id,
            tipo="tarea",
            titulo="Carga previa del administrador",
            estado="pendiente",
            fecha_vencimiento=date.today() + timedelta(days=1),
        )
    )
    app_db.session.commit()
    task_page = client.get(
        f"/crm/clientes/{cliente.id}/seguimientos", base_url="http://localhost"
    )
    response = client.post(
        f"/crm/clientes/{cliente.id}/seguimientos",
        data={
            "csrf_token": get_csrf_token(task_page),
            "tipo": "tarea",
            "titulo": "Asignación por menor carga",
            "fecha_vencimiento": (date.today() + timedelta(days=2)).isoformat(),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    tarea_menor_carga = SeguimientoCliente.query.filter_by(
        titulo="Asignación por menor carga"
    ).one()
    assert response.status_code == 200
    assert tarea_menor_carga.responsable_id == member.id

    settings = client.get(
        "/billing/automatizacion/asignacion", base_url="http://localhost"
    )
    response = client.post(
        "/billing/automatizacion/asignacion",
        data={
            "csrf_token": get_csrf_token(settings),
            "estrategia_asignacion": "rotacion",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert ConfiguracionAutomatizacionEmpresa.query.filter_by(
        empresa_id=admin.empresa_id, estrategia_asignacion="rotacion"
    ).first()

    responsables = []
    for titulo in ("Primera tarea rotativa", "Segunda tarea rotativa"):
        task_page = client.get(
            f"/crm/clientes/{cliente.id}/seguimientos", base_url="http://localhost"
        )
        response = client.post(
            f"/crm/clientes/{cliente.id}/seguimientos",
            data={
                "csrf_token": get_csrf_token(task_page),
                "tipo": "tarea",
                "titulo": titulo,
                "fecha_vencimiento": (date.today() + timedelta(days=3)).isoformat(),
            },
            follow_redirects=True,
            base_url="http://localhost",
        )
        assert response.status_code == 200
        responsables.append(
            SeguimientoCliente.query.filter_by(titulo=titulo).one().responsable_id
        )
    assert responsables == [admin.id, member.id]


def test_dashboard_alerts_only_active_prospects_without_recent_followup(client):
    from datetime import datetime, timedelta, timezone

    from app.models import Cliente, SeguimientoCliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="stale-client-alerts@example.com")
    usuario = Usuario.query.filter_by(email="stale-client-alerts@example.com").first()
    assert usuario is not None
    hace_diez_dias = datetime.now(timezone.utc) - timedelta(days=10)
    antiguo = Cliente(
        nombre="Cliente sin seguimiento reciente",
        empresa_id=usuario.empresa_id,
        estado="prospecto",
        fecha_creacion=hace_diez_dias,
    )
    reciente = Cliente(
        nombre="Cliente con seguimiento reciente",
        empresa_id=usuario.empresa_id,
        estado="activo",
        fecha_creacion=hace_diez_dias,
    )
    inactivo = Cliente(
        nombre="Cliente inactivo sin seguimiento",
        empresa_id=usuario.empresa_id,
        estado="inactivo",
        fecha_creacion=hace_diez_dias,
    )
    app_db.session.add_all([antiguo, reciente, inactivo])
    app_db.session.flush()
    app_db.session.add(
        SeguimientoCliente(
            empresa_id=usuario.empresa_id,
            cliente_id=reciente.id,
            creado_por_id=usuario.id,
            responsable_id=usuario.id,
            tipo="llamada",
            titulo="Seguimiento reciente",
            estado="completada",
            fecha_creacion=datetime.now(timezone.utc) - timedelta(days=2),
        )
    )
    app_db.session.commit()

    response = client.get("/dashboard/", base_url="http://localhost")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Clientes sin seguimiento reciente" in html
    assert "Cliente sin seguimiento reciente" in html
    assert "Sin seguimientos registrados" in html
    assert "Cliente con seguimiento reciente" not in html
    assert "Cliente inactivo sin seguimiento" not in html


def test_superadmin_can_upload_and_remove_system_background(client, app, tmp_path):
    import base64
    from io import BytesIO

    from app.models import ConfiguracionSistema, Usuario
    from app.models import db as app_db

    register_and_login(client, email="background-admin@example.com")
    usuario = Usuario.query.filter_by(email="background-admin@example.com").first()
    assert usuario is not None
    usuario.rol = "superadmin"
    app_db.session.commit()
    app.config["SYSTEM_BACKGROUND_UPLOAD_DIR"] = str(tmp_path)

    page = client.get("/admin/configuracion/fondo", base_url="http://localhost")
    assert page.status_code == 200
    assert "Fondo visual del sistema" in page.get_data(as_text=True)
    csrf = get_csrf_token(page)
    rejected = client.post(
        "/admin/configuracion/fondo",
        data={
            "csrf_token": csrf,
            "fondo": (BytesIO(b"<script>alert(1)</script>"), "fondo.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert "El contenido no coincide con el formato" in rejected.get_data(as_text=True)
    assert list(tmp_path.iterdir()) == []

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/"
        "g2kAAAAASUVORK5CYII="
    )
    response = client.post(
        "/admin/configuracion/fondo",
        data={
            "csrf_token": csrf,
            "fondo": (BytesIO(png), "fondo.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert "Fondo del sistema actualizado correctamente." in response.get_data(
        as_text=True
    )
    assert "has-system-background-image" in response.get_data(as_text=True)

    configuracion = app_db.session.get(ConfiguracionSistema, 1)
    assert configuracion is not None
    filename = configuracion.fondo_archivo
    assert filename.endswith(".png")
    assert configuracion.fondo_tipo == "imagen"
    assert (tmp_path / filename).is_file()
    asset = client.get(f"/admin/fondo-sistema/{filename}", base_url="http://localhost")
    assert asset.status_code == 200
    assert asset.mimetype == "image/png"
    assert asset.headers["X-Content-Type-Options"] == "nosniff"
    asset.close()

    csrf = get_csrf_token(response)
    mp4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isom"
    response = client.post(
        "/admin/configuracion/fondo",
        data={
            "csrf_token": csrf,
            "fondo": (BytesIO(mp4), "fondo.mp4"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert "has-system-background-video" in response.get_data(as_text=True)
    assert not (tmp_path / filename).exists()
    app_db.session.refresh(configuracion)
    video_filename = configuracion.fondo_archivo
    assert configuracion.fondo_tipo == "video"
    video_asset = client.get(
        f"/admin/fondo-sistema/{video_filename}", base_url="http://localhost"
    )
    assert video_asset.status_code == 200
    assert video_asset.mimetype == "video/mp4"
    video_asset.close()

    csrf = get_csrf_token(response)
    response = client.post(
        "/admin/configuracion/fondo/eliminar",
        data={"csrf_token": csrf},
        follow_redirects=True,
        base_url="http://localhost",
    )
    app_db.session.refresh(configuracion)
    assert response.status_code == 200
    assert configuracion.fondo_archivo is None
    assert configuracion.fondo_tipo is None
    assert not (tmp_path / video_filename).exists()
    assert (
        client.get(
            f"/admin/fondo-sistema/{video_filename}", base_url="http://localhost"
        ).status_code
        == 404
    )


def test_regular_admin_cannot_manage_system_background(client):
    register_and_login(client, email="background-regular@example.com")
    response = client.get("/admin/configuracion/fondo", base_url="http://localhost")
    assert response.status_code == 302
    assert response.location.endswith("/dashboard/")


def test_global_and_company_announcements_stay_independent(client):
    from app.models import AvisoSistema, Empresa, Usuario
    from app.models import db as app_db

    register_and_login(client, email="announcement-owner-a@example.com")
    admin_a = Usuario.query.filter_by(email="announcement-owner-a@example.com").first()
    assert admin_a is not None
    admin_a.empresa
    empresa_b = Empresa(
        nombre="Empresa avisos B",
        plan="pro",
        limite_clientes=100,
    )
    admin_b = Usuario(
        email="announcement-owner-b@example.com",
        password="TestPass123!",
        rol="admin",
        empresa=empresa_b,
    )
    staff_b = Usuario(
        email="announcement-staff-b@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa=empresa_b,
    )
    app_db.session.add_all([empresa_b, admin_b, staff_b])
    admin_a.rol = "superadmin"
    app_db.session.commit()

    permissions_page = client.get(
        "/admin/permisos-secciones", base_url="http://localhost"
    )
    assert "Avisos internos por empresa" in permissions_page.get_data(as_text=True)
    csrf = get_csrf_token(permissions_page)
    response = client.post(
        "/admin/permisos-secciones",
        data={
            "csrf_token": csrf,
            "modo": "avisos_empresas",
            f"avisos_{empresa_b.id}": "on",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200

    global_page = client.get("/admin/avisos", base_url="http://localhost")
    csrf = get_csrf_token(global_page)
    response = client.post(
        "/admin/avisos",
        data={
            "csrf_token": csrf,
            "mensaje": "Mantenimiento global programado",
            "duracion_segundos": "5",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert "Aviso global publicado para todas las empresas." in response.get_data(
        as_text=True
    )
    aviso_global_anterior = AvisoSistema.query.filter_by(
        audiencia="global", activo=True
    ).first()
    assert aviso_global_anterior is not None
    global_page = client.get("/admin/avisos", base_url="http://localhost")
    response = client.post(
        "/admin/avisos/reenviar",
        data={"csrf_token": get_csrf_token(global_page)},
        follow_redirects=True,
        base_url="http://localhost",
    )
    aviso_global_nuevo = AvisoSistema.query.filter_by(
        audiencia="global", activo=True
    ).first()
    assert aviso_global_nuevo is not None
    assert aviso_global_nuevo.id != aviso_global_anterior.id
    assert aviso_global_nuevo.mensaje == aviso_global_anterior.mensaje
    assert (
        aviso_global_nuevo.duracion_segundos == aviso_global_anterior.duracion_segundos
    )

    client.get("/auth/logout", base_url="http://localhost")
    login_page = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(login_page)
    response = client.post(
        "/auth/login",
        data={
            "csrf_token": csrf,
            "email": admin_b.email,
            "password": "TestPass123!",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert "Mantenimiento global programado" in response.get_data(as_text=True)
    local_page = client.get("/billing/avisos", base_url="http://localhost")
    assert local_page.status_code == 200
    csrf = get_csrf_token(local_page)
    response = client.post(
        "/billing/avisos",
        data={
            "csrf_token": csrf,
            "mensaje": "Reunión interna de Empresa B",
            "duracion_segundos": "0",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    local_html = response.get_data(as_text=True)
    assert "Mantenimiento global programado" in local_html
    assert "Reunión interna de Empresa B" in local_html
    assert "ACTIVO · PERMANENTE" in local_html
    aviso_local_anterior = AvisoSistema.query.filter_by(
        audiencia="empresa", empresa_id=empresa_b.id, activo=True
    ).first()
    assert aviso_local_anterior is not None
    assert aviso_local_anterior.duracion_segundos == 0
    response = client.post(
        "/billing/avisos/reenviar",
        data={
            "csrf_token": get_csrf_token(
                client.get("/billing/avisos", base_url="http://localhost")
            )
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    aviso_local_nuevo = AvisoSistema.query.filter_by(
        audiencia="empresa", empresa_id=empresa_b.id, activo=True
    ).first()
    assert aviso_local_nuevo is not None
    assert aviso_local_nuevo.id != aviso_local_anterior.id
    assert aviso_local_nuevo.duracion_segundos == 0
    assert "Mantenimiento global programado" in response.get_data(as_text=True)

    client.get("/auth/logout", base_url="http://localhost")
    login_page = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(login_page)
    response = client.post(
        "/auth/login",
        data={
            "csrf_token": csrf,
            "email": staff_b.email,
            "password": "TestPass123!",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    staff_html = client.get("/dashboard/", base_url="http://localhost").get_data(
        as_text=True
    )
    assert response.status_code == 200
    assert "Mantenimiento global programado" in staff_html
    assert "Reunión interna de Empresa B" in staff_html

    admin_a.rol = "admin"
    app_db.session.commit()
    client.get("/auth/logout", base_url="http://localhost")
    login_page = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(login_page)
    response = client.post(
        "/auth/login",
        data={
            "csrf_token": csrf,
            "email": admin_a.email,
            "password": "TestPass123!",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    dashboard = client.get("/dashboard/", base_url="http://localhost")
    dashboard_html = dashboard.get_data(as_text=True)
    assert response.status_code == 200
    assert "Mantenimiento global programado" in dashboard_html
    assert "Reunión interna de Empresa B" not in dashboard_html
    assert client.get("/billing/avisos", base_url="http://localhost").status_code == 403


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


def test_client_csv_import_previews_updates_duplicates_and_creates(
    client, app, tmp_path
):
    from io import BytesIO

    from app.models import Cliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="client-import@example.com")
    usuario = Usuario.query.filter_by(email="client-import@example.com").first()
    assert usuario is not None
    app.config["CLIENT_IMPORT_DIR"] = str(tmp_path)
    existente = Cliente(
        nombre="Nombre anterior",
        email="cliente@example.com",
        telefono="+1 555 0100",
        estado="prospecto",
        empresa_id=usuario.empresa_id,
    )
    app_db.session.add(existente)
    app_db.session.commit()

    page = client.get("/crm/clientes/importar", base_url="http://localhost")
    assert page.status_code == 200
    assert "Descargar plantilla CSV" in page.get_data(as_text=True)
    csrf = get_csrf_token(page)
    csv_data = (
        "nombre,email,telefono,estado\n"
        "Nombre actualizado,CLIENTE@example.com,,activo\n"
        "Nuevo cliente,nuevo@example.com,+1 555 0200,prospecto\n"
        "Nombre final,nuevo@example.com,,\n"
    )
    preview = client.post(
        "/crm/clientes/importar",
        data={
            "csrf_token": csrf,
            "modo": "previsualizar",
            "empresa_id": str(usuario.empresa_id),
            "archivo_csv": (BytesIO(csv_data.encode("utf-8")), "clientes.csv"),
        },
        base_url="http://localhost",
    )
    preview_html = preview.get_data(as_text=True)
    assert preview.status_code == 200
    assert "Vista previa" in preview_html
    assert "Confirmar importación" in preview_html
    assert "Nombre actualizado" in preview_html

    import re

    match = re.search(r'name="token" value="([0-9a-f]{32})"', preview_html)
    assert match is not None
    token = match.group(1)
    response = client.post(
        "/crm/clientes/importar",
        data={
            "csrf_token": get_csrf_token(preview),
            "modo": "confirmar",
            "token": token,
            "empresa_id": str(usuario.empresa_id),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert (
        "Carga completada: 1 creados, 2 actualizados y 0 filas omitidas."
        in response.get_data(as_text=True)
    )
    app_db.session.refresh(existente)
    assert existente.nombre == "Nombre actualizado"
    assert existente.telefono == "+1 555 0100"
    assert existente.estado == "activo"
    nuevo = Cliente.query.filter_by(
        empresa_id=usuario.empresa_id, email="nuevo@example.com"
    ).one()
    assert nuevo.nombre == "Nombre final"
    assert nuevo.telefono == "+1 555 0200"
    assert (
        Cliente.query.filter_by(
            empresa_id=usuario.empresa_id, email="nuevo@example.com"
        ).count()
        == 1
    )


def test_client_csv_import_does_not_match_clients_from_other_companies(
    client, app, tmp_path
):
    from io import BytesIO

    from app.models import Cliente, Empresa, Usuario
    from app.models import db as app_db

    register_and_login(client, email="client-import-isolation@example.com")
    usuario = Usuario.query.filter_by(
        email="client-import-isolation@example.com"
    ).first()
    assert usuario is not None
    app.config["CLIENT_IMPORT_DIR"] = str(tmp_path)
    empresa_externa = Empresa(nombre="Empresa externa import", plan="pro")
    cliente_externo = Cliente(
        nombre="No modificar",
        email="coincidencia@example.com",
        telefono="5551234",
        estado="activo",
        empresa=empresa_externa,
    )
    app_db.session.add_all([empresa_externa, cliente_externo])
    app_db.session.commit()

    page = client.get("/crm/clientes/importar", base_url="http://localhost")
    response = client.post(
        "/crm/clientes/importar",
        data={
            "csrf_token": get_csrf_token(page),
            "modo": "previsualizar",
            "empresa_id": str(usuario.empresa_id),
            "archivo_csv": (
                BytesIO(
                    b"nombre,email,telefono\n"
                    b"Cliente de empresa propia,coincidencia@example.com,5551234\n"
                ),
                "clientes.csv",
            ),
        },
        base_url="http://localhost",
    )
    html = response.get_data(as_text=True)
    assert "Clientes nuevos" in html
    assert "Se actualizarán</span></div>" in html
    assert "Confirmar importación" in html

    import re

    token = re.search(r'name="token" value="([0-9a-f]{32})"', html).group(1)
    client.post(
        "/crm/clientes/importar",
        data={
            "csrf_token": get_csrf_token(response),
            "modo": "confirmar",
            "token": token,
            "empresa_id": str(usuario.empresa_id),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    app_db.session.refresh(cliente_externo)
    assert cliente_externo.nombre == "No modificar"
    assert (
        Cliente.query.filter_by(
            empresa_id=usuario.empresa_id, email="coincidencia@example.com"
        ).count()
        == 1
    )


def test_client_followup_page_offers_safe_phone_call_link(client):
    from app.models import Cliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="client-call-link@example.com")
    usuario = Usuario.query.filter_by(email="client-call-link@example.com").first()
    assert usuario is not None
    cliente = Cliente(
        nombre="Cliente llamada",
        telefono="+54 9 (11) 1234-5678",
        empresa_id=usuario.empresa_id,
        estado="activo",
    )
    app_db.session.add(cliente)
    app_db.session.commit()

    response = client.get(
        f"/crm/clientes/{cliente.id}/seguimientos",
        base_url="http://localhost",
    )
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'href="tel:+5491112345678"' in html
    assert "Llamar" in html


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
    assert b'href="/static/css/kanban.css"' in resp.data
    assert b'class="kanban-empty"' in resp.data
    assert "style-src 'self'" in resp.headers["Content-Security-Policy"]
    stylesheet = client.get("/static/css/kanban.css", base_url="http://localhost")
    assert stylesheet.status_code == 200
    assert b"flex-direction: row" in stylesheet.data

    # Change state via AJAX
    r = client.post(
        f"/crm/clientes/cambiar_estado/{cliente.id}",
        json={"estado": "activo"},
        headers={
            "X-CSRFToken": csrf,
            "Referer": "http://localhost/crm/clientes/kanban",
        },
        base_url="http://localhost",
    )
    assert r.status_code == 200
    data = r.get_json()
    assert data.get("status") == "success"


def test_client_search_and_status_filters_apply_before_pagination(client):
    from datetime import datetime, timedelta

    from app.models import Empresa
    from app.models import db as app_db

    register_and_login(client, email="crmsearch@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    assert empresa is not None

    objetivo = Cliente(
        nombre="Cliente Objetivo Final",
        estado="activo",
        empresa_id=empresa.id,
        fecha_creacion=datetime(2020, 1, 1),
    )
    relleno = [
        Cliente(
            nombre=f"Cliente Relleno {index}",
            estado="prospecto",
            empresa_id=empresa.id,
            fecha_creacion=datetime(2021, 1, 1) + timedelta(days=index),
        )
        for index in range(21)
    ]
    app_db.session.add_all([objetivo, *relleno])
    app_db.session.commit()

    response = client.get(
        "/crm/clientes?q=Objetivo+Final&estado=activo",
        base_url="http://localhost",
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Cliente Objetivo Final" in html
    assert "Cliente Relleno" not in html
    assert "1 cliente(s)" in html
    assert 'name="q" value="Objetivo Final"' in html
    assert 'name="estado"' in html
    assert "oninput=" not in html
    assert "onchange=" not in html

    response = client.get("/crm/clientes?estado=prospecto", base_url="http://localhost")
    html = response.get_data(as_text=True)
    assert "Mostrando 1-20 de 21 clientes" in html
    assert "page=2&amp;estado=prospecto" in html


def test_kanban_and_trash_paginate_without_crossing_tenant(client):
    from datetime import datetime, timedelta

    from app.models import Empresa
    from app.models import db as app_db

    register_and_login(client, email="crm-paging@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    assert empresa is not None
    prospectos = [
        Cliente(
            nombre=f"Prospecto paginado {index:02}",
            empresa_id=empresa.id,
            estado="prospecto",
            fecha_creacion=datetime(2020, 1, 1) + timedelta(days=index),
        )
        for index in range(21)
    ]
    papelera = [
        Cliente(
            nombre=f"Eliminado paginado {index:02}",
            empresa_id=empresa.id,
            estado="inactivo",
            deleted_at=datetime(2024, 1, 1) + timedelta(days=index),
        )
        for index in range(51)
    ]
    app_db.session.add_all([*prospectos, *papelera])
    app_db.session.commit()

    kanban = client.get(
        "/crm/clientes/kanban?prospecto_page=2", base_url="http://localhost"
    )
    kanban_html = kanban.get_data(as_text=True)
    assert kanban.status_code == 200
    assert "Prospecto paginado 00" in kanban_html
    assert "Prospecto paginado 01" not in kanban_html
    assert 'data-total="21"' in kanban_html
    assert "prospecto_page=1" in kanban_html

    trash = client.get("/crm/clientes/papelera?page=2", base_url="http://localhost")
    trash_html = trash.get_data(as_text=True)
    assert trash.status_code == 200
    assert "Mostrando 51-51 de 51 clientes" in trash_html
    assert "Eliminado paginado 00" in trash_html
    assert "Eliminado paginado 50" not in trash_html


def test_admin_company_list_is_paginated(client):
    from app.models import Empresa, Usuario
    from app.models import db as app_db

    register_and_login(client, email="crm-company-pages@example.com")
    usuario = Usuario.query.filter_by(email="crm-company-pages@example.com").first()
    assert usuario is not None
    usuario.rol = "superadmin"
    usuario.empresa_id = None
    app_db.session.add_all(
        [Empresa(nombre=f"Tenant paginado {index:02}") for index in range(26)]
    )
    app_db.session.commit()

    response = client.get("/admin/empresas?page=2", base_url="http://localhost")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Tenant paginado 25" in html
    assert "Tenant paginado 00" not in html
    assert "Mostrando 26-27 de 27 empresas" in html


def test_superadmin_company_selectors_are_searchable_and_limited(client):
    import re

    from app.models import Empresa, Usuario
    from app.models import db as app_db

    register_and_login(client, email="crm-company-selector@example.com")
    usuario = Usuario.query.filter_by(email="crm-company-selector@example.com").first()
    assert usuario is not None
    usuario.rol = "superadmin"
    usuario.empresa_id = None
    empresas = [Empresa(nombre=f"Selector Tenant {index:02}") for index in range(60)]
    app_db.session.add_all(empresas)
    app_db.session.commit()

    first_page = client.get(
        "/crm/clientes/nuevo", base_url="http://localhost"
    ).get_data(as_text=True)
    assert len(re.findall(r'<option value="\d+">', first_page)) == 50
    assert "Selector Tenant 59" not in first_page

    searched = client.get(
        "/crm/clientes/nuevo?empresa_q=Selector+Tenant+59",
        base_url="http://localhost",
    ).get_data(as_text=True)
    assert "Selector Tenant 59" in searched
    assert "Selector Tenant 58" not in searched


def test_client_followups_create_complete_and_show_activity(client):
    from datetime import date

    from app.models import Empresa, SeguimientoCliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="crm-followup@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    usuario = Usuario.query.filter_by(email="crm-followup@example.com").first()
    assert empresa is not None
    assert usuario is not None
    empresa.politica_acceso_seguimientos = "usuarios_seleccionados"
    responsable = Usuario(
        email="crm-followup-responsible@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa.id,
    )
    usuario_compartido = Usuario(
        email="crm-followup-shared@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa.id,
    )
    app_db.session.add_all([responsable, usuario_compartido])
    app_db.session.commit()
    cliente = Cliente(
        nombre="Cliente con seguimiento", empresa_id=empresa.id, estado="prospecto"
    )
    app_db.session.add(cliente)
    app_db.session.commit()

    form_response = client.get(
        f"/crm/clientes/{cliente.id}/seguimientos", base_url="http://localhost"
    )
    csrf = get_csrf_token(form_response)
    response = client.post(
        f"/crm/clientes/{cliente.id}/seguimientos",
        data={
            "csrf_token": csrf,
            "tipo": "tarea",
            "responsable_id": str(responsable.id),
            "usuarios_compartidos": str(usuario_compartido.id),
            "titulo": "Llamar para enviar propuesta",
            "descripcion": "Confirmar presupuesto y fecha de decisión.",
            "fecha_vencimiento": date.today().isoformat(),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    seguimiento = SeguimientoCliente.query.filter_by(cliente_id=cliente.id).one()
    assert response.status_code == 200
    assert seguimiento.empresa_id == empresa.id
    assert seguimiento.creado_por_id == usuario.id
    assert seguimiento.responsable_id == responsable.id
    assert [shared.id for shared in seguimiento.usuarios_compartidos] == [
        usuario_compartido.id
    ]
    assert seguimiento.estado == "pendiente"
    assert "Llamar para enviar propuesta" in response.get_data(as_text=True)

    csrf = get_csrf_token(response)
    response = client.post(
        f"/crm/seguimientos/{seguimiento.id}/completar",
        data={"csrf_token": csrf},
        headers={"Referer": f"http://localhost/crm/clientes/{cliente.id}/seguimientos"},
        follow_redirects=True,
        base_url="http://localhost",
    )
    app_db.session.refresh(seguimiento)
    assert response.status_code == 200
    assert seguimiento.estado == "completada"
    assert seguimiento.completado_en is not None

    form_response = client.get(
        f"/crm/clientes/{cliente.id}/seguimientos", base_url="http://localhost"
    )
    csrf = get_csrf_token(form_response)
    client.post(
        f"/crm/clientes/{cliente.id}/seguimientos",
        data={
            "csrf_token": csrf,
            "tipo": "llamada",
            "titulo": "Llamada realizada",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    llamada = SeguimientoCliente.query.filter_by(
        cliente_id=cliente.id, tipo="llamada"
    ).one()
    assert llamada.estado == "completada"

    app_db.session.delete(cliente)
    app_db.session.commit()
    assert SeguimientoCliente.query.filter_by(cliente_id=cliente.id).count() == 0


def test_company_cannot_view_or_complete_other_tenant_followups(client):
    from datetime import date, timedelta

    from app.models import Empresa, SeguimientoCliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="crm-followup-tenant@example.com")
    empresa_propia = Empresa.query.filter_by(nombre="CRM Company").first()
    empresa_ajena = Empresa(
        nombre="Empresa seguimiento ajena", plan="pro", limite_clientes=100
    )
    assert empresa_propia is not None
    app_db.session.add(empresa_ajena)
    app_db.session.commit()
    cliente_propio = Cliente(
        nombre="Cliente de mi empresa",
        empresa_id=empresa_propia.id,
        estado="activo",
    )
    cliente_ajeno = Cliente(
        nombre="Cliente de otra empresa",
        empresa_id=empresa_ajena.id,
        estado="prospecto",
    )
    app_db.session.add_all([cliente_propio, cliente_ajeno])
    app_db.session.commit()
    tareas = [
        SeguimientoCliente(
            empresa_id=empresa_propia.id,
            cliente_id=cliente_propio.id,
            tipo="tarea",
            titulo="Tarea propia vencida",
            estado="pendiente",
            fecha_vencimiento=date.today() - timedelta(days=1),
        ),
        SeguimientoCliente(
            empresa_id=empresa_propia.id,
            cliente_id=cliente_propio.id,
            tipo="tarea",
            titulo="Tarea propia próxima",
            estado="pendiente",
            fecha_vencimiento=date.today() + timedelta(days=3),
        ),
    ]
    seguimiento_ajeno = SeguimientoCliente(
        empresa_id=empresa_ajena.id,
        cliente_id=cliente_ajeno.id,
        tipo="tarea",
        titulo="Seguimiento privado",
        estado="pendiente",
        fecha_vencimiento=date.today() - timedelta(days=1),
    )
    app_db.session.add_all([*tareas, seguimiento_ajeno])
    app_db.session.commit()

    dashboard = client.get("/dashboard/", base_url="http://localhost")
    dashboard_html = dashboard.get_data(as_text=True)
    assert 'data-followup-count="overdue">1</strong>' in dashboard_html
    assert 'data-followup-count="upcoming">1</strong>' in dashboard_html
    assert "Tarea propia vencida" in dashboard_html
    assert "Tarea propia próxima" in dashboard_html
    assert "Seguimiento privado" not in dashboard_html

    response = client.get(
        f"/crm/clientes/{cliente_ajeno.id}/seguimientos",
        base_url="http://localhost",
    )
    assert response.status_code == 404

    response = client.get("/crm/seguimientos", base_url="http://localhost")
    assert "Seguimiento privado" not in response.get_data(as_text=True)
    form_response = client.get("/crm/clientes/nuevo", base_url="http://localhost")
    csrf = get_csrf_token(form_response)

    response = client.post(
        f"/crm/seguimientos/{seguimiento_ajeno.id}/completar",
        data={"csrf_token": csrf},
        headers={"Referer": "http://localhost/crm/seguimientos"},
        base_url="http://localhost",
    )
    app_db.session.refresh(seguimiento_ajeno)
    assert response.status_code == 404
    assert seguimiento_ajeno.estado == "pendiente"

    usuario_ajeno = Usuario(
        email="responsable-ajeno@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa_ajena.id,
    )
    app_db.session.add(usuario_ajeno)
    app_db.session.commit()
    own_form = client.get(
        f"/crm/clientes/{cliente_propio.id}/seguimientos",
        base_url="http://localhost",
    )
    csrf = get_csrf_token(own_form)
    response = client.post(
        f"/crm/clientes/{cliente_propio.id}/seguimientos",
        data={
            "csrf_token": csrf,
            "tipo": "tarea",
            "titulo": "No asignar entre empresas",
            "fecha_vencimiento": (date.today() + timedelta(days=1)).isoformat(),
            "responsable_id": str(usuario_ajeno.id),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert (
        "El responsable debe pertenecer a la empresa del cliente."
        in response.get_data(as_text=True)
    )
    assert (
        SeguimientoCliente.query.filter_by(titulo="No asignar entre empresas").first()
        is None
    )


def test_followup_access_policies_inherit_and_allow_only_authorized_users(client, app):
    from app.models import (
        Cliente,
        ConfiguracionSistema,
        Empresa,
        SeguimientoCliente,
        Usuario,
    )
    from app.models import db as app_db
    from app.utils.seguimientos_acceso import aplicar_acceso_seguimientos

    with app.app_context():
        empresa = Empresa(nombre="Empresa políticas", plan="pro", limite_clientes=100)
        app_db.session.add(empresa)
        app_db.session.commit()
        admin = Usuario(
            email="policy-admin@example.com",
            password="TestPass123!",
            rol="admin",
            empresa_id=empresa.id,
        )
        creador = Usuario(
            email="policy-creator@example.com",
            password="TestPass123!",
            rol="usuario",
            empresa_id=empresa.id,
        )
        lector = Usuario(
            email="policy-reader@example.com",
            password="TestPass123!",
            rol="usuario",
            empresa_id=empresa.id,
        )
        app_db.session.add_all([admin, creador, lector])
        app_db.session.commit()
        cliente = Cliente(
            nombre="Cliente políticas", empresa_id=empresa.id, estado="activo"
        )
        configuracion = ConfiguracionSistema(
            id=1, politica_acceso_seguimientos="administradores_responsables"
        )
        app_db.session.add_all([cliente, configuracion])
        app_db.session.commit()
        seguimiento = SeguimientoCliente(
            empresa_id=empresa.id,
            cliente_id=cliente.id,
            creado_por_id=creador.id,
            responsable_id=creador.id,
            tipo="tarea",
            titulo="Tarea privada",
            estado="pendiente",
        )
        app_db.session.add(seguimiento)
        app_db.session.commit()

        def visible_para(usuario):
            query = SeguimientoCliente.query.filter_by(empresa_id=empresa.id)
            return aplicar_acceso_seguimientos(query, usuario, empresa.id).count()

        assert visible_para(admin) == 1
        assert visible_para(creador) == 1
        assert visible_para(lector) == 0

        empresa.politica_acceso_seguimientos = "creador_responsable"
        app_db.session.commit()
        assert visible_para(admin) == 0
        assert visible_para(creador) == 1

        empresa.politica_acceso_seguimientos = "empresa_completa"
        app_db.session.commit()
        assert visible_para(lector) == 1

        empresa.politica_acceso_seguimientos = "usuarios_seleccionados"
        seguimiento.usuarios_compartidos = [lector]
        app_db.session.commit()
        assert visible_para(lector) == 1
        seguimiento.usuarios_compartidos = []
        app_db.session.commit()
        assert visible_para(lector) == 0


def test_global_and_company_followup_policy_settings(client):
    from app.models import ConfiguracionSistema, Empresa, Usuario
    from app.models import db as app_db
    from app.utils.permissions import user_has_permission

    register_and_login(client, email="policy-settings@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    usuario = Usuario.query.filter_by(email="policy-settings@example.com").first()
    assert empresa is not None
    assert usuario is not None

    dashboard = client.get("/dashboard/", base_url="http://localhost")
    dashboard_html = dashboard.get_data(as_text=True)
    assert "Administración de empresa" in dashboard_html
    assert "Acceso global a seguimientos" not in dashboard_html

    response = client.get("/billing/acceso-seguimientos", base_url="http://localhost")
    assert "Heredar política global" in response.get_data(as_text=True)
    csrf = get_csrf_token(response)
    response = client.post(
        "/billing/acceso-seguimientos",
        data={
            "csrf_token": csrf,
            "politica_acceso_seguimientos": "empresa_completa",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert empresa.politica_acceso_seguimientos == "empresa_completa"

    response = client.post(
        "/billing/acceso-seguimientos",
        data={"csrf_token": csrf, "politica_acceso_seguimientos": "heredar"},
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert empresa.politica_acceso_seguimientos is None

    usuario.rol = "superadmin"
    usuario.empresa_id = None
    app_db.session.commit()
    response = client.get(
        "/admin/configuracion/seguimientos", base_url="http://localhost"
    )
    assert "Acceso global a seguimientos" in response.get_data(as_text=True)
    csrf = get_csrf_token(response)
    response = client.post(
        "/admin/configuracion/seguimientos",
        data={
            "csrf_token": csrf,
            "politica_acceso_seguimientos": "creador_responsable",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    configuracion = app_db.session.get(ConfiguracionSistema, 1)
    assert response.status_code == 200
    assert configuracion.politica_acceso_seguimientos == "creador_responsable"

    miembro = Usuario(
        email="global-matrix-user@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa.id,
    )
    app_db.session.add(miembro)
    app_db.session.commit()
    assert user_has_permission(miembro, "clients.manage_own") is False

    response = client.get(
        "/admin/permisos-secciones?rol=usuario", base_url="http://localhost"
    )
    csrf = get_csrf_token(response)
    response = client.post(
        "/admin/permisos-secciones",
        data={
            "csrf_token": csrf,
            "rol": "usuario",
            "ver_clientes": "on",
            "gestionar_clientes": "on",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert user_has_permission(miembro, "clients.manage_own") is True


def test_regular_user_cannot_assign_or_share_followup(client):
    from datetime import date, timedelta

    from app.models import Empresa, PermisoSeccion, SeguimientoCliente, Usuario
    from app.models import db as app_db

    register_and_login(client, email="regular-followup@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    creador = Usuario.query.filter_by(email="regular-followup@example.com").first()
    assert empresa is not None
    assert creador is not None
    creador.rol = "usuario"
    empresa.politica_acceso_seguimientos = "usuarios_seleccionados"
    app_db.session.add(
        PermisoSeccion(
            nivel="usuario",
            scope_id=creador.id,
            rol="",
            seccion="seguimientos",
            puede_ver=True,
            puede_gestionar=True,
        )
    )
    otro_usuario = Usuario(
        email="other-followup@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa.id,
    )
    cliente = Cliente(
        nombre="Cliente solo creador", empresa_id=empresa.id, estado="prospecto"
    )
    app_db.session.add_all([otro_usuario, cliente])
    app_db.session.commit()

    page = client.get(
        f"/crm/clientes/{cliente.id}/seguimientos", base_url="http://localhost"
    )
    html = page.get_data(as_text=True)
    assert "Acceso efectivo" not in html
    assert "Buscar usuario para asignar o compartir" not in html
    assert 'name="responsable_id"' not in html
    assert 'name="usuarios_compartidos"' not in html
    csrf = get_csrf_token(page)

    response = client.post(
        f"/crm/clientes/{cliente.id}/seguimientos",
        data={
            "csrf_token": csrf,
            "tipo": "tarea",
            "titulo": "Tarea del creador",
            "fecha_vencimiento": (date.today() + timedelta(days=1)).isoformat(),
            "responsable_id": str(otro_usuario.id),
            "usuarios_compartidos": str(otro_usuario.id),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    tarea = SeguimientoCliente.query.filter_by(titulo="Tarea del creador").one()
    assert response.status_code == 200
    assert tarea.responsable_id == creador.id
    assert tarea.usuarios_compartidos == []


def test_company_section_matrix_and_individual_override(client, app):
    from app.models import Empresa, Usuario
    from app.models import db as app_db
    from app.utils.permissions import user_has_permission

    register_and_login(client, email="section-matrix-admin@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    Usuario.query.filter_by(email="section-matrix-admin@example.com").first()
    miembro = Usuario(
        email="section-matrix-user@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa.id,
    )
    app_db.session.add(miembro)
    app_db.session.commit()

    response = client.get("/billing/permisos-secciones", base_url="http://localhost")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Clientes" in html
    assert "Seguimientos" in html
    csrf = get_csrf_token(response)
    response = client.post(
        "/billing/permisos-secciones",
        data={
            "csrf_token": csrf,
            "modo": "rol_usuario",
            "ver_clientes": "on",
            "gestionar_clientes": "on",
            "ver_seguimientos": "on",
            "gestionar_seguimientos": "on",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert user_has_permission(miembro, "clients.manage_own") is True
    assert user_has_permission(miembro, "followups.manage") is True

    response = client.get(
        f"/billing/permisos-secciones?usuario_id={miembro.id}",
        base_url="http://localhost",
    )
    csrf = get_csrf_token(response)
    response = client.post(
        "/billing/permisos-secciones",
        data={
            "csrf_token": csrf,
            "modo": "usuario",
            "usuario_id": str(miembro.id),
            "ver_clientes": "denegar",
            "gestionar_clientes": "denegar",
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    assert response.status_code == 200
    assert user_has_permission(miembro, "clients.view_own") is False
    assert user_has_permission(miembro, "clients.manage_own") is False

    client.get("/auth/logout", base_url="http://localhost")
    login_page = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(login_page)
    client.post(
        "/auth/login",
        data={
            "csrf_token": csrf,
            "email": miembro.email,
            "password": "TestPass123!",
        },
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
    )
    denied = client.get("/crm/clientes", base_url="http://localhost")
    assert denied.status_code == 403


def test_company_user_only_sees_its_own_clients(client):
    from app.models import Empresa, Usuario
    from app.models import db as app_db

    empresa_a = Empresa(nombre="Empresa A", plan="pro", limite_clientes=100)
    empresa_b = Empresa(nombre="Empresa B", plan="pro", limite_clientes=100)
    app_db.session.add_all([empresa_a, empresa_b])
    app_db.session.commit()

    app_db.session.add_all(
        [
            Cliente(nombre="Cliente A1", empresa_id=empresa_a.id, estado="prospecto"),
            Cliente(nombre="Cliente B1", empresa_id=empresa_b.id, estado="activo"),
        ]
    )
    app_db.session.commit()

    usuario_a = Usuario(
        email="tenant-a@example.com",
        password="TestPass123!",
        rol="admin",
        empresa_id=empresa_a.id,
    )
    app_db.session.add(usuario_a)
    app_db.session.commit()

    resp = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(resp)
    landing = client.post(
        "/auth/login",
        data={
            "email": "tenant-a@example.com",
            "password": "TestPass123!",
            "csrf_token": csrf,
        },
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert landing.status_code == 200

    resp = client.get("/crm/clientes", base_url="http://localhost")
    html = resp.get_data(as_text=True)
    assert "Cliente A1" in html
    assert "Cliente B1" not in html

    resp = client.get("/crm/clientes/kanban", base_url="http://localhost")
    html = resp.get_data(as_text=True)
    assert "Cliente A1" in html
    assert "Cliente B1" not in html

    resp = client.get("/crm/clientes?q=Cliente", base_url="http://localhost")
    html = resp.get_data(as_text=True)
    assert "Cliente A1" in html
    assert "Cliente B1" not in html

    resp = client.get(
        f"/crm/clientes/editar/{Cliente.query.filter_by(nombre='Cliente B1').first().id}",
        base_url="http://localhost",
    )
    assert resp.status_code == 302

    resp = client.get("/crm/clientes/exportar/csv", base_url="http://localhost")
    assert resp.status_code == 200
    csv_text = resp.get_data(as_text=True)
    assert "Cliente A1" in csv_text
    assert "Cliente B1" not in csv_text


def test_company_user_cannot_mutate_other_company_records(client):
    from app.models import Empresa, Usuario
    from app.models import db as app_db

    empresa_a = Empresa(nombre="Mut A", plan="pro", limite_clientes=100)
    empresa_b = Empresa(nombre="Mut B", plan="pro", limite_clientes=100)
    app_db.session.add_all([empresa_a, empresa_b])
    app_db.session.commit()

    cliente_b = Cliente(
        nombre="Cliente ajeno", empresa_id=empresa_b.id, estado="prospecto"
    )
    app_db.session.add(cliente_b)
    app_db.session.commit()

    usuario_a = Usuario(
        email="mutant-a@example.com",
        password="TestPass123!",
        rol="admin",
        empresa_id=empresa_a.id,
    )
    app_db.session.add(usuario_a)
    app_db.session.commit()

    resp = client.get("/auth/login", base_url="http://localhost")
    csrf = get_csrf_token(resp)
    landing = client.post(
        "/auth/login",
        data={
            "email": "mutant-a@example.com",
            "password": "TestPass123!",
            "csrf_token": csrf,
        },
        headers={"Referer": "http://localhost/auth/login"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert landing.status_code == 200

    resp = client.get("/crm/clientes/nuevo", base_url="http://localhost")
    csrf = get_csrf_token(resp)

    resp = client.post(
        f"/crm/clientes/eliminar/{cliente_b.id}",
        data={"csrf_token": csrf},
        headers={"Referer": "http://localhost/crm/clientes/nuevo"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "Acceso denegado" in resp.get_data(as_text=True)

    cliente_b = Cliente.query.session.get(Cliente, cliente_b.id)
    assert cliente_b is not None
    assert cliente_b.deleted_at is None


def test_role_permission_matrix_allows_admin_and_superadmin():
    from app.utils.permissions import user_has_permission

    class FakeUser:
        def __init__(self, rol):
            self.rol = rol

    assert user_has_permission(FakeUser("admin"), "users.manage") is True
    assert user_has_permission(FakeUser("admin"), "company.manage") is True
    assert user_has_permission(FakeUser("admin"), "global.manage_companies") is False

    assert (
        user_has_permission(FakeUser("superadmin"), "global.manage_companies") is True
    )
    assert user_has_permission(FakeUser("superadmin"), "users.manage") is True
    assert user_has_permission(FakeUser("usuario"), "users.manage") is False


def test_company_admin_cannot_create_or_promote_superadmin(client):
    from app.models import Empresa, Usuario
    from app.models import db as app_db

    register_and_login(client, email="role-guard@example.com")
    empresa = Empresa.query.filter_by(nombre="CRM Company").first()
    assert empresa is not None

    response = client.get("/dashboard/usuarios/nuevo", base_url="http://localhost")
    csrf = get_csrf_token(response)
    response = client.post(
        "/dashboard/usuarios/nuevo",
        data={
            "email": "forged-superadmin@example.com",
            "password": "TestPass123!",
            "rol": "superadmin",
            "csrf_token": csrf,
        },
        headers={"Referer": "http://localhost/dashboard/usuarios/nuevo"},
        base_url="http://localhost",
        follow_redirects=True,
    )
    assert "No tienes permiso para asignar ese rol." in response.get_data(as_text=True)
    assert (
        Usuario.query.filter_by(email="forged-superadmin@example.com").first() is None
    )

    objetivo = Usuario(
        email="target-user@example.com",
        password="TestPass123!",
        rol="usuario",
        empresa_id=empresa.id,
    )
    app_db.session.add(objetivo)
    app_db.session.commit()
    response = client.get(
        f"/dashboard/usuarios/editar/{objetivo.id}", base_url="http://localhost"
    )
    csrf = get_csrf_token(response)
    response = client.post(
        f"/dashboard/usuarios/editar/{objetivo.id}",
        data={
            "email": objetivo.email,
            "rol": "superadmin",
            "csrf_token": csrf,
        },
        headers={
            "Referer": f"http://localhost/dashboard/usuarios/editar/{objetivo.id}"
        },
        base_url="http://localhost",
        follow_redirects=True,
    )
    objetivo = app_db.session.get(Usuario, objetivo.id)
    assert "No tienes permiso para asignar ese rol." in response.get_data(as_text=True)
    assert objetivo.rol == "usuario"


def test_global_section_denial_blocks_local_overrides_and_routes(client):
    from app.models import Usuario
    from app.models import db as app_db
    from app.utils.permisos_secciones import guardar_override_seccion
    from app.utils.permissions import user_has_permission

    register_and_login(client, email="global-denial-admin@example.com")
    admin = Usuario.query.filter_by(email="global-denial-admin@example.com").first()
    assert admin is not None
    assert admin.rol == "admin"
    sections = {
        "acceso": ("access.manage", "/billing/permisos-secciones", 403),
        "automatizacion": (
            "automation.manage",
            "/billing/automatizacion/asignacion",
            403,
        ),
        "actividad": ("activity.manage", "/billing/avisos", 403),
        "auditoria": ("company.audit", "/dashboard/auditoria", 302),
    }

    page = client.get("/billing/permisos-secciones", base_url="http://localhost")
    html = page.get_data(as_text=True)
    for label in ("Acceso y equipo", "Automatización", "Actividad", "Auditoría"):
        assert label in html

    for section in sections:
        guardar_override_seccion("global", 0, "admin", section, False, False)
        guardar_override_seccion(
            "empresa", admin.empresa_id, "admin", section, True, True
        )
        guardar_override_seccion("usuario", admin.id, "", section, True, True)
    app_db.session.commit()

    center = client.get("/billing/gestion", base_url="http://localhost")
    center_html = center.get_data(as_text=True)
    assert "Acceso a seguimientos" not in center_html
    assert "Asignación automática" not in center_html
    assert "Aviso al personal" not in center_html
    assert "Auditoría de empresa" not in center_html
    for category in ("acceso", "automatizacion", "actividad", "auditoria"):
        assert f'data-company-filter="{category}"' not in center_html

    for section, (permission, route, expected_status) in sections.items():
        assert user_has_permission(admin, permission) is False
        response = client.get(route, base_url="http://localhost")
        assert response.status_code == expected_status

    admin.rol = "superadmin"
    admin.empresa_id = None
    app_db.session.commit()
    for permission, _, _ in sections.values():
        assert user_has_permission(admin, permission) is True


def test_global_permission_matrix_saves_disabled_sections_as_hard_blocks(client):
    from datetime import date, timedelta

    from app.models import Cliente, PermisoSeccion, SeguimientoCliente, Usuario
    from app.models import db as app_db
    from app.utils.permisos_secciones import guardar_override_seccion
    from app.utils.permissions import user_has_permission

    register_and_login(client, email="global-matrix-owner@example.com")
    superadmin = Usuario.query.filter_by(
        email="global-matrix-owner@example.com"
    ).first()
    assert superadmin is not None
    empresa_id = superadmin.empresa_id
    target_admin = Usuario(
        email="global-matrix-target@example.com",
        password="TestPass123!",
        rol="admin",
        empresa_id=empresa_id,
    )
    cliente = Cliente(
        nombre="Cliente con automatización desactivada",
        empresa_id=empresa_id,
        estado="activo",
    )
    superadmin.rol = "superadmin"
    superadmin.empresa_id = None
    app_db.session.add_all([target_admin, cliente])
    app_db.session.commit()

    page = client.get("/admin/permisos-secciones", base_url="http://localhost")
    assert 'name="rol" value="admin"' in page.get_data(as_text=True)
    assert '<option value="admin" selected>' in page.get_data(as_text=True)
    response = client.post(
        "/admin/permisos-secciones",
        data={
            "csrf_token": get_csrf_token(page),
            "rol": "admin",
            "ver_dashboard": "on",
            "ver_clientes": "on",
            "gestionar_clientes": "on",
            "ver_seguimientos": "on",
            "gestionar_seguimientos": "on",
            "gestionar_automatizacion": "on",
        },
        base_url="http://localhost",
    )
    assert response.status_code == 302
    automation_rule = PermisoSeccion.query.filter_by(
        nivel="global",
        scope_id=0,
        rol="admin",
        seccion="automatizacion",
    ).one()
    assert automation_rule.puede_ver is False
    assert automation_rule.puede_gestionar is False

    guardar_override_seccion(
        "empresa", empresa_id, "admin", "automatizacion", True, True
    )
    guardar_override_seccion(
        "usuario", target_admin.id, "", "automatizacion", True, True
    )
    app_db.session.commit()
    assert user_has_permission(target_admin, "automation.manage") is False
    assert user_has_permission(superadmin, "automation.manage") is True

    client.get("/auth/logout", base_url="http://localhost")
    login_page = client.get("/auth/login", base_url="http://localhost")
    login_response = client.post(
        "/auth/login",
        data={
            "csrf_token": get_csrf_token(login_page),
            "email": target_admin.email,
            "password": "TestPass123!",
        },
        base_url="http://localhost",
    )
    assert login_response.status_code == 302
    dashboard = client.get("/dashboard/", base_url="http://localhost")
    dashboard_html = dashboard.get_data(as_text=True)
    assert dashboard.status_code == 200
    assert "Ir a Clientes" in dashboard_html
    assert "Ver Equipo" not in dashboard_html
    assert "Ver Reportes" not in dashboard_html
    assert (
        client.get(
            "/billing/automatizacion/asignacion", base_url="http://localhost"
        ).status_code
        == 403
    )
    task_page = client.get(
        f"/crm/clientes/{cliente.id}/seguimientos", base_url="http://localhost"
    )
    task_response = client.post(
        f"/crm/clientes/{cliente.id}/seguimientos",
        data={
            "csrf_token": get_csrf_token(task_page),
            "tipo": "tarea",
            "titulo": "Tarea sin automatización",
            "fecha_vencimiento": (date.today() + timedelta(days=1)).isoformat(),
        },
        follow_redirects=True,
        base_url="http://localhost",
    )
    task = SeguimientoCliente.query.filter_by(titulo="Tarea sin automatización").one()
    assert task_response.status_code == 200
    assert task.responsable_id is None


def test_global_manage_disable_is_not_bypassed_by_view_permission(client):
    from app.models import Usuario
    from app.utils.permisos_secciones import guardar_override_seccion
    from app.utils.permissions import user_has_permission

    register_and_login(client, email="global-manage-disable@example.com")
    admin = Usuario.query.filter_by(email="global-manage-disable@example.com").first()
    assert admin is not None

    guardar_override_seccion("global", 0, "admin", "acceso", True, False)
    guardar_override_seccion("empresa", admin.empresa_id, "admin", "acceso", True, True)
    guardar_override_seccion("usuario", admin.id, "", "acceso", True, True)

    assert user_has_permission(admin, "access.view") is True
    assert user_has_permission(admin, "access.manage") is False
    assert (
        client.get(
            "/billing/permisos-secciones", base_url="http://localhost"
        ).status_code
        == 403
    )
