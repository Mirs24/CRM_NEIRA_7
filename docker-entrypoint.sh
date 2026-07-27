#!/bin/sh
set -e

# Valores por defecto que se pueden sobrescribir vía variables de entorno
: "${GUNICORN_BIND:=0.0.0.0:5010}"
: "${GUNICORN_WORKERS:=4}"
: "${GUNICORN_TIMEOUT:=60}"
: "${GUNICORN_PRELOAD:=--preload}"

# Construir comando de gunicorn
exec gunicorn run:app \
  --bind "$GUNICORN_BIND" \
  --workers "$GUNICORN_WORKERS" \
  --timeout "$GUNICORN_TIMEOUT" \
  $GUNICORN_PRELOAD
