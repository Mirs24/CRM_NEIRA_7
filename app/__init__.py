import logging
import os

from flask import Flask, render_template

from .admin.routes import admin_bp
from .api.routes import api_bp
from .auth.routes import auth_bp
from .billing.routes import billing_bp
from .crm.routes import crm_bp
from .dashboard.routes import dashboard_bp
from .extensions import csrf, db, limiter, login_manager, migrate


def _ensure_superadmin(app):
    """Bootstrap inicial del superadmin para facilitar el arranque desde cero."""
    with app.app_context():
        if app.config.get("ENVIRONMENT") == "development":
            db.create_all()

        from .models import Usuario

        superadmin_email = (
            os.environ.get("SUPERADMIN_EMAIL", "Administracion@sistema.com")
            .strip()
            .casefold()
        )
        superadmin_password = os.environ.get("SUPERADMIN_PASSWORD")

        if not superadmin_email:
            return

        usuario = Usuario.query.filter_by(email=superadmin_email).first()
        if usuario is None:
            if app.config.get("ENVIRONMENT") == "production" and not superadmin_password:
                raise ValueError(
                    "ERROR: En producción se requiere SUPERADMIN_PASSWORD para crear el superadmin global. "
                    "Configura esa variable de entorno antes de iniciar la aplicación."
                )

            usuario = Usuario(
                email=superadmin_email,
                password=superadmin_password or "Admin123!",
                rol="superadmin",
                empresa_id=None,
            )
            db.session.add(usuario)
            app.logger.info("Superadmin bootstrap creado en la base de datos.")
        elif usuario.rol != "superadmin":
            usuario.rol = "superadmin"
            app.logger.info("Rol del superadmin ajustado en la base de datos.")

        db.session.commit()


def create_app():
    app = Flask(__name__)

    # Aplicar ProxyFix para confiar de forma segura en cabeceras del proxy inverso (e.g. Render)
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # ── Carga de configuración según entorno ──────────────────────────────
    from config import get_config

    app.config.from_object(get_config())

    # ── Logging estructurado ──────────────────────────────────────────────
    _configure_logging(app)

    # ── Inicializar extensiones ───────────────────────────────────────────
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    _ensure_superadmin(app)

    # ── Flask-Talisman (cabeceras de seguridad HTTP) ──────────────────────
    # pyrefly: ignore [missing-import]
    from flask_talisman import Talisman

    Talisman(
        app,
        force_https=app.config.get("TALISMAN_FORCE_HTTPS", False),
        content_security_policy=app.config.get("TALISMAN_CONTENT_SECURITY_POLICY"),
        content_security_policy_nonce_in=["script-src"],
    )

    # ── Eximir la API REST de CSRF (usa autenticación Bearer Token) ───────
    csrf.exempt(api_bp)

    # ── Registrar Blueprints ──────────────────────────────────────────────
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(crm_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(billing_bp)

    # ── Ruta raíz: redirige según estado de autenticación ─────────────────
    @app.route("/")
    def index_root():
        from flask import redirect, url_for
        from flask_login import current_user

        if current_user.is_authenticated:
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("auth.login"))

    # ── Manejadores de error personalizados ───────────────────────────────
    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()  # Evitar sesiones corruptas en errores 500
        app.logger.error(f"Error 500: {e}")
        return render_template("errors/500.html"), 500

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.route("/health")
    def health_check():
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
        finally:
            try:
                # Garantizar limpieza de la sesión para evitar conexiones abiertas
                db.session.remove()
            except Exception:
                pass

        return app.response_class(
            response=app.json.dumps(status),
            status=http_code,
            mimetype="application/json",
        )

    @app.route("/ping")
    def ping():
        return "ok"

    return app


def _configure_logging(app):
    """Configura logging estructurado a consola y archivo."""
    log_level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO

    # Formato enriquecido
    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Handler de consola
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(log_level)

    # Handler de archivo (logs/app.log)
    log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)
    file_handler = logging.FileHandler(
        os.path.join(log_dir, "app.log"), encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.WARNING)  # Solo WARNING+ al archivo

    # Aplicar al logger de Flask
    app.logger.setLevel(log_level)
    app.logger.addHandler(console_handler)
    app.logger.addHandler(file_handler)
