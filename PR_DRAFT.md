PR draft: Harden production and CI + CRM tests

Resumen de cambios

- Seguridad y configuración
  - `config.py`: `TALISMAN_FORCE_HTTPS` activado por defecto en `production`.
  - `app/__init__.py`: limpieza de `db.session.remove()` en `/health` para evitar conexiones abiertas.

- Contenedor y despliegue
  - `Dockerfile`: añade `docker-entrypoint.sh`, `HEALTHCHECK`, usa usuario no-root y permite configurar Gunicorn mediante variables de entorno.
  - `docker-entrypoint.sh`: entrypoint configurable para Gunicorn.
  - `DEPLOYMENT.md`: guía de despliegue y recomendaciones de seguridad.

- CI / Coverage
  - `.github/workflows/ci.yml`: genera `coverage.xml` y sube datos a Codecov (acción añadida).
  - `README.md`: badge placeholder de Codecov (reemplazar OWNER/REPO).

- Tests
  - `tests/test_crm_routes.py`: nuevos tests de integración para `app/crm/routes.py` (crear cliente, exportar CSV, cambiar estado AJAX).

Archivos modificados / creados
- Modified: `config.py`, `app/__init__.py`, `Dockerfile`, `.github/workflows/ci.yml`, `README.md`
- Created: `docker-entrypoint.sh`, `DEPLOYMENT.md`, `PR_DRAFT.md`, `tests/test_crm_routes.py`

Cómo verificar localmente

1. Ejecutar tests y generar coverage:

```bash
.venv\Scripts\activate
python -m pytest --cov=app --cov-report=xml:coverage.xml -q
```

2. Construir imagen Docker (opcional):

```bash
docker build -t mini_crm:local .
docker run -p 5010:5010 --env-file .env --rm mini_crm:local
```

3. Reemplazar badge en `README.md` con la ruta real de Codecov (ej: `OWNER/REPO`).

Notas y riesgos
- Se forzó `TALISMAN_FORCE_HTTPS` por defecto en `production`. Si tu proveedor no usa HTTPS directo, puedes configurar `FORCE_HTTPS=False` en las variables de entorno del entorno de despliegue.
- Añadí `HEALTHCHECK` que llama a `/health`; asegúrate de que la ruta sea accesible en tu entorno de contenedores.
- Tests locales pasaron: `13 passed`. Aún persiste un `ResourceWarning` detectado durante algunas ejecuciones; es necesario seguimiento adicional para eliminarlo por completo.

Siguiente paso
- Si estás de acuerdo, puedo crear un branch `hardening/ci-coverage-crm-tests` y generar los commits listos para PR. ¿Quieres que cree el branch y haga el commit automáticamente (requiere git configurado localmente) o prefieres que te entregue los comandos para que lo hagas manualmente?
