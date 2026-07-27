Despliegue seguro y recomendaciones para Mini CRM SaaS

Resumen rápido
- Aplicación Flask (Gunicorn) + PostgreSQL + Redis (opcional para rate-limiting).
- En producción forzar HTTPS, cookies seguras y variables de entorno obligatorias.

Variables de entorno críticas
- SECRET_KEY: Obligatoria. Genera con: python -c "import secrets; print(secrets.token_hex(32))"
- DATABASE_URL: Obligatoria en producción (Postgres). Evita SQLite en producción.
- REDIS_URL: Recomendado para Flask-Limiter en producción.
- SUPERADMIN_EMAIL y SUPERADMIN_PASSWORD: Proveer en entornos cerrados y rotar la contraseña.
- FORCE_HTTPS: True en producción para permitir HTTP->HTTPS redirects de Talisman.

Gunicorn y proceso
- Usa Gunicorn con al menos 2-4 workers por CPU.
- Bandera recomendada en Procfile (ya incluida):
  web: gunicorn run:app --workers 4 --timeout 60 --preload --bind 0.0.0.0:$PORT
- Ejecuta migraciones durante el build/deploy: `flask db upgrade`.

Seguridad de contenedores
- No ejecutar como root (Dockerfile ya crea usuario no privilegiado).
- Escanea la imagen con herramientas como Trivy o Snyk antes de publicar.
- Reduce la superficie instalando solo dependencias necesarias.

Talisman / CSP
- `Talisman` ya está configurado; confirmar `FORCE_HTTPS=True` en producción.
- Mantén `content_security_policy_nonce_in=['script-src']` y evita `unsafe-inline`.

Superadmin y manejo de secretos
- No uses el mismo `SUPERADMIN_PASSWORD` en producción que en desarrollo.
- Guarda secretos en el gestor de secretos del proveedor (Render/Heroku/Cloud).
- Audita accesos: habilita logs y rotación periódica de credenciales.

Database migrations y backups
- Asegura backups regulares de la base de datos (snapshots/pg_dump).
- Ejecuta migraciones en ventana de mantenimiento cuando sea necesario.

CI/CD
- La acción de GitHub CI ya ejecuta linters y tests; añade `codecov` si quieres métricas.
- Considera publicar artefactos de build (imágenes Docker) en un registry privado.

Monitoreo y alertas
- Exporta métricas y logs (Prometheus/CloudWatch) en producción.
- Configura alertas para errores 5xx, uso CPU/Memory, y latencia alta.

Notas finales
- Antes de exponer el servicio al público, realiza un security review y escaneo SCA.
- Revisa dependencias periódicamente y actualiza `requirements.txt`.

