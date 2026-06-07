import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    # El modo debug se activa SOLO si FLASK_ENV=development
    # En producción, usa gunicorn: gunicorn -w 4 "run:app"
    debug_mode = os.environ.get("FLASK_ENV", "development") == "development"
    port = int(os.environ.get("PORT", 5010))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
    