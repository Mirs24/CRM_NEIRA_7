import logging
import os
from datetime import date

from flask import Flask, render_template, url_for
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from .admin.routes import admin_bp
from .api.routes import api_bp
from .auth.routes import auth_bp
from .billing.routes import billing_bp
from .crm.routes import crm_bp
from .dashboard.routes import dashboard_bp
from .extensions import csrf, db, limiter, login_manager, migrate
from .utils.permissions import user_has_permission


def _ensure_superadmin(app):
    """Bootstrap inicial del superadmin para facilitar el arranque desde cero."""
    with app.app_context():
        if app.config.get("ENVIRONMENT") == "development":
            db.create_all()
            _ensure_development_company_policy_column(db.engine)
            _ensure_development_background_columns(db.engine)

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
            if (
                not superadmin_password
                and app.config.get("ENVIRONMENT") != "production"
            ):
                app.logger.warning(
                    "Define SUPERADMIN_PASSWORD para crear el superadmin."
                )
                return
            if not superadmin_password:
                raise ValueError(
                    "ERROR: En producción se requiere SUPERADMIN_PASSWORD para crear el superadmin global. "
                    "Configura esa variable de entorno antes de iniciar la aplicación."
                )

            usuario = Usuario(
                email=superadmin_email,
                password=superadmin_password,
                rol="superadmin",
                empresa_id=None,
            )
            db.session.add(usuario)
            app.logger.info("Superadmin bootstrap creado en la base de datos.")
        elif usuario.rol != "superadmin":
            usuario.rol = "superadmin"
            app.logger.info("Rol del superadmin ajustado en la base de datos.")

        db.session.commit()


def _validate_runtime_dependencies(environment, redis_url):
    if environment == "production" and not redis_url:
        raise ValueError(
            "REDIS_URL es obligatorio en producción para compartir los límites "
            "entre workers."
        )


def _ensure_development_company_policy_column(engine):
    inspector = inspect(engine)
    if not inspector.has_table("empresas"):
        return
    columns = {column["name"] for column in inspector.get_columns("empresas")}
    if "politica_acceso_seguimientos" in columns:
        return

    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE empresas "
                    "ADD COLUMN politica_acceso_seguimientos VARCHAR(40)"
                )
            )
    except SQLAlchemyError:
        refreshed_columns = {
            column["name"] for column in inspect(engine).get_columns("empresas")
        }
        if "politica_acceso_seguimientos" not in refreshed_columns:
            raise


def _ensure_development_background_columns(engine):
    inspector = inspect(engine)
    if not inspector.has_table("configuracion_sistema"):
        return
    columns = {
        column["name"] for column in inspector.get_columns("configuracion_sistema")
    }
    missing_columns = {
        "fondo_archivo": "VARCHAR(80)",
        "fondo_tipo": "VARCHAR(10)",
    }
    for column, column_type in missing_columns.items():
        if column in columns:
            continue
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        f"ALTER TABLE configuracion_sistema "
                        f"ADD COLUMN {column} {column_type}"
                    )
                )
        except SQLAlchemyError:
            refreshed_columns = {
                item["name"]
                for item in inspect(engine).get_columns("configuracion_sistema")
            }
            if column not in refreshed_columns:
                raise


def create_app():
    app = Flask(__name__)

    # Aplicar ProxyFix para confiar de forma segura en cabeceras del proxy inverso (e.g. Render)
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # ── Carga de configuración según entorno ──────────────────────────────
    from config import get_config

    app.config.from_object(get_config())
    app.config.setdefault(
        "SYSTEM_BACKGROUND_UPLOAD_DIR",
        os.environ.get(
            "SYSTEM_BACKGROUND_UPLOAD_DIR",
            os.path.join(app.instance_path, "uploads", "system-background"),
        ),
    )
    _validate_runtime_dependencies(
        app.config.get("ENVIRONMENT"), os.environ.get("REDIS_URL")
    )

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
        strict_transport_security=app.config.get(
            "TALISMAN_STRICT_TRANSPORT_SECURITY", False
        ),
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

    def _contar_vencidos():
        """Cuenta los seguimientos vencidos que el usuario puede ver."""
        from flask_login import current_user

        from .models import Cliente, SeguimientoCliente
        from .utils.seguimientos_acceso import aplicar_acceso_seguimientos

        if (
            not current_user.is_authenticated
            or current_user.rol == "superadmin"
            or not current_user.empresa_id
            or not user_has_permission(current_user, "followups.view")
        ):
            return 0

        empresa_id = current_user.empresa_id
        query = (
            SeguimientoCliente.query.join(Cliente)
            .filter(
                SeguimientoCliente.empresa_id == empresa_id,
                Cliente.empresa_id == SeguimientoCliente.empresa_id,
                SeguimientoCliente.estado == "pendiente",
                SeguimientoCliente.fecha_vencimiento < date.today(),
                Cliente.deleted_at.is_(None),
            )
        )
        return aplicar_acceso_seguimientos(query, current_user, empresa_id).count()

    @app.context_processor
    def inject_permissions():
        from flask_login import current_user

        from .models import AvisoSistema, ConfiguracionSistema
        from .utils.avisos import avisos_locales_habilitados

        configuracion = db.session.get(ConfiguracionSistema, 1)
        avisos_sistema = []
        puede_publicar_aviso_empresa = False
        if current_user.is_authenticated:
            aviso_global = (
                AvisoSistema.query.filter_by(
                    audiencia="global", empresa_id=None, activo=True
                )
                .order_by(AvisoSistema.fecha_creacion.desc())
                .first()
            )
            if aviso_global:
                avisos_sistema.append(aviso_global)
            puede_publicar_aviso_empresa = avisos_locales_habilitados(
                current_user.empresa_id
            )
            if current_user.empresa_id and puede_publicar_aviso_empresa:
                aviso_empresa = (
                    AvisoSistema.query.filter_by(
                        audiencia="empresa",
                        empresa_id=current_user.empresa_id,
                        activo=True,
                    )
                    .order_by(AvisoSistema.fecha_creacion.desc())
                    .first()
                )
                if aviso_empresa:
                    avisos_sistema.append(aviso_empresa)
        return {
            "can_access": user_has_permission,
            "has_permission": user_has_permission,
            "avisos_sistema": avisos_sistema,
            "can_manage_company_announcements": bool(
                current_user.is_authenticated
                and current_user.rol == "admin"
                and puede_publicar_aviso_empresa
                and user_has_permission(current_user, "activity.manage")
            ),
            "seguimientos_vencidos": _contar_vencidos(),
            "system_background_type": (
                configuracion.fondo_tipo if configuracion else None
            ),
            "system_background_url": (
                url_for(
                    "admin.servir_fondo_sistema", filename=configuracion.fondo_archivo
                )
                if configuracion and configuracion.fondo_archivo
                else None
            ),
        }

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
            app.logger.error(f"Health check: {e}")
            status["db"] = "error"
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

        with app.app_context():
            if app.config.get("ENVIRONMENT") == "development":
                db.create_all()
                _ensure_development_company_policy_column(db.engine)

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
