# 🗂️ Mini CRM SaaS — Flask

[![coverage](https://codecov.io/gh/OWNER/REPO/branch/main/graph/badge.svg)](https://codecov.io/gh/OWNER/REPO)

Sistema CRM multi-tenant construido con Flask para gestión de clientes, usuarios y planes de suscripción.

## 🚀 Stack Tecnológico

| Capa | Tecnología |
|------|-----------|
| Backend | Flask 3.1.3 + SQLAlchemy 2.0 |
| Auth | Flask-Login + Flask-WTF (CSRF) |
| Seguridad | Flask-Talisman (CSP/HSTS) + Flask-Limiter |
| Login | Límite por IP y cuenta, hash ficticio anti-enumeración y protección de sesión |
| DB Dev | SQLite |
| DB Prod | PostgreSQL 16 |
| Rate Limit | Flask-Limiter + Redis |
| Deploy | Gunicorn + Docker |
| Migraciones | Flask-Migrate (Alembic) |

## ⚡ Inicio Rápido

### Con Docker (recomendado)

```bash
# Clonar y configurar
git clone <repo>
cd mini_crm_final
cp .env.example .env   # Editar con tus valores

# Levantar todos los servicios
docker compose up -d

# Aplicar migraciones
docker compose exec app flask db upgrade

# Verificar salud
curl http://localhost:5010/health
```

### Desarrollo local

```bash
# Crear entorno virtual
python -m venv .venv
.venv\Scripts\activate      # Windows
source .venv/bin/activate   # Linux/Mac

# Instalar dependencias
pip install -r requirements.txt
pip install -r requirements-dev.txt  # Solo para dev/tests

# Configurar entorno
cp .env.example .env  # Editar SECRET_KEY y DATABASE_URL

# Aplicar migraciones
flask db upgrade

# Ejecutar en desarrollo
python run.py
```

## 🌐 Variables de Entorno

Ver [`.env.example`](.env.example) para la lista completa. Variables esenciales:

| Variable | Descripción | Requerida |
|----------|-------------|-----------|
| `SECRET_KEY` | Clave secreta Flask (mín. 32 chars aleatorios) | ✅ Siempre |
| `DATABASE_URL` | URL de conexión a la BD | ✅ En producción |
| `REDIS_URL` | URL compartida de Redis para rate limiting | ✅ En producción |
| `SUPERADMIN_EMAIL` | Email del superadministrador global | ⚠️ Recomendado |
| `FORCE_HTTPS` | Forzar HTTPS (`True`/`False`) | ⚠️ En producción |
| `FLASK_ENV` | Entorno (`development`/`production`) | ✅ Siempre |

## 📁 Estructura del Proyecto

```
mini_crm_final/
├── app/
│   ├── auth/         # Autenticación y registro
│   ├── crm/          # Gestión de clientes
│   ├── dashboard/    # Panel y gestión de usuarios
│   ├── admin/        # Panel de superadmin
│   ├── billing/      # Planes y API tokens
│   ├── api/          # API REST v1 (Bearer Token)
│   ├── utils/        # Utilidades compartidas
│   ├── models.py     # Modelos SQLAlchemy
│   └── extensions.py # Extensiones Flask
├── migrations/       # Migraciones Alembic
├── tests/            # Suite de tests (pytest)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
└── run.py
```

## 🔐 API REST

La API REST (`/api/v1`) requiere autenticación Bearer Token. Disponible en planes **Pro** y **Enterprise**.

**Generar token:** Panel → Billing → API REST → Regenerar Token

```bash
curl -H "Authorization: Bearer cn_tu_token_aqui" \
     http://localhost:5010/api/v1/clientes
```

Endpoints disponibles:
- `GET /api/v1/clientes` — Listar clientes
- `POST /api/v1/clientes` — Crear cliente
- `GET /api/v1/clientes/<id>` — Detalle de cliente
- `PUT /api/v1/clientes/<id>` — Actualizar cliente
- `DELETE /api/v1/clientes/<id>` — Eliminar cliente (soft delete)

El listado acepta `page` y `per_page`; por defecto devuelve 50 clientes y limita cada respuesta a un máximo de 100. La respuesta conserva `data` como lista e incluye `pagination` con el total y los enlaces lógicos de página.

## Seguimiento de clientes

Los seguimientos permiten registrar tareas, llamadas, reuniones, correos y notas por cliente. Las tareas tienen vencimiento y pueden asignarse a un usuario de la misma empresa. La política de acceso predeterminada la configura el superadmin; cada administrador de empresa puede heredarla o establecer una política propia. Las opciones son creador/responsable, administradores/responsable, toda la empresa o usuarios seleccionados.

Los permisos de navegación y operación se administran por sección con capacidades independientes de ver y gestionar. El superadmin configura los accesos globales por rol en `/admin/permisos-secciones`; un permiso global deshabilitado es un bloqueo que no pueden reabrir los overrides de empresa o usuario. Si no hay un bloqueo global, se aplican los overrides de usuario, empresa, global y finalmente los valores predeterminados del rol. Las secciones incluyen Empresa, Acceso y equipo, Automatización, Actividad y Auditoría. Administración global siempre queda reservada al superadmin.

El dashboard alerta sobre clientes activos o prospectos cuyo último seguimiento (o fecha de alta, si aún no tienen actividad) supera 7 días. Las tareas nuevas sin responsable se asignan automáticamente entre las cuentas de usuario asociadas a la empresa; el admin puede elegir entre menor cantidad de tareas pendientes o rotación en `/billing/automatizacion/asignacion`. La selección manual de responsable tiene prioridad y las tareas existentes no se reasignan.

Tras desplegar una actualización, aplica las migraciones con `flask db upgrade`.

## 🏥 Health Check

```bash
curl http://localhost:5010/health
# {"status": "ok", "db": "ok"}
```

## 🧪 Tests

```bash
pytest --cov=app tests/
```

## 🚢 Deploy a Producción (Render recomendado)

Para este proyecto Flask monolítico con Postgres y Gunicorn, **Render es la opción más adecuada** porque soporta servicios web de forma nativa, variables de entorno seguras y despliegue continuo.

Vercel se orienta más a frontend y funciones serverless; no es ideal para un backend Flask de larga ejecución con base de datos PostgreSQL y rate limiting persistente.

### Recomendado: Render
1. Crea un nuevo servicio web Python en Render.
2. Conecta tu repositorio GitHub.
3. Configura variables de entorno:
   - `FLASK_ENV=production`
   - `SECRET_KEY` (clave segura)
   - `DATABASE_URL` (PostgreSQL)
   - `REDIS_URL` (opcional pero recomendado para `Flask-Limiter`)
   - `FORCE_HTTPS=True`
   - `SUPERADMIN_EMAIL` y `SUPERADMIN_PASSWORD` en producción
4. Usa `pip install -r requirements.txt && flask db upgrade` como build command.
5. Usa `gunicorn run:app` o deja el `Procfile` con `web: gunicorn run:app --workers 4 --timeout 60 --preload --bind 0.0.0.0:$PORT`.

### Opción secundaria: Vercel
Vercel no es ideal para este proyecto porque no gestiona bien aplicaciones Flask tradicionales con Gunicorn y PostgreSQL permanentes. Puedes usarla solo si migras a una arquitectura serverless o API routes compatibles, pero no se recomienda para este caso.

---

Generado con ❤️ — Mini CRM SaaS
