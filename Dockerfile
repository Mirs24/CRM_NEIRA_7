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
RUN chown -R crm:crm /app
USER crm

# Puerto de la aplicación
EXPOSE 5010

# Comando de producción
CMD ["gunicorn", "run:app", "--workers", "4", "--timeout", "60", "--preload", "--bind", "0.0.0.0:5010"]
