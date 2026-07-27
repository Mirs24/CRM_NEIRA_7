import os

from flask import jsonify

from app import create_app

app = create_app()

@app.route("/health")
def health_check():
    """Health check robusto: verifica conexión a DB y estado de la app."""
    from sqlalchemy import text

    from app.extensions import db
    status = {"status": "ok", "db": "ok"}
    http_code = 200
    try:
        db.session.execute(text("SELECT 1"))
    except Exception as e:
        status["db"] = f"error: {str(e)}"
        status["status"] = "degraded"
        http_code = 503
    return jsonify(status), http_code

# Mantener /ping por compatibilidad con Heroku/Render
@app.route("/ping")
def ping():
    return "ok"

if __name__ == "__main__":
    # El modo debug se activa SOLO si FLASK_ENV=development
    # En producción, usa gunicorn: gunicorn -w 4 -t 60 --preload run:app
    debug_mode = os.getenv("FLASK_ENV") == "development"
    port = int(os.environ.get("PORT", 5010))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
