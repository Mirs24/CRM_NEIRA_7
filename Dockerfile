# ── Etapa base: imagen ligera Python 3.12 ──────────────────────────────────
FROM python:3.12-slim AS base

# Variables de entorno para Python
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Directorio de trabajo
WORKDIR /app

# Instalar dependencias del sistema (psycopg2 necesita libpq)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq-dev \
        gcc \
    && rm -rf /var/lib/apt/lists/*

# ── Etapa de dependencias ──────────────────────────────────────────────────
FROM base AS dependencies

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Etapa de producción ────────────────────────────────────────────────────
FROM dependencies AS production

# Copiar código de la aplicación
COPY . .

# Usuario no privilegiado para seguridad
RUN addgroup --system crm && adduser --system --ingroup crm crm

# Copiar y preparar entrypoint
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh && chown -R crm:crm /app /usr/local/bin/docker-entrypoint.sh

USER crm

# Puerto de la aplicación
EXPOSE 5010

# Healthcheck para Docker: comprueba /health
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5010/health', timeout=2)"

# Entrypoint que permite sobrescribir variables de Gunicorn en runtime
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]

# Valores por defecto que pueden ser sobreescritos por compose/host
CMD [""]
