import os
from datetime import timedelta

# pyrefly: ignore [missing-import]
from dotenv import load_dotenv

# Carga las variables del archivo .env en desarrollo
load_dotenv()


class Config:
    """Configuración base compartida por todos los entornos."""

    # Seguridad: la SECRET_KEY DEBE definirse en variable de entorno.
    # Si no está definida, lanzamos un error explícito para evitar deployments inseguros.
    SECRET_KEY = os.environ.get("SECRET_KEY")
    if not SECRET_KEY:
        raise ValueError(
            "ERROR: La variable de entorno SECRET_KEY no está definida. "
            "Crea un archivo .env con SECRET_KEY=<clave-aleatoria-segura>. "
            'Genera una con: python -c "import secrets; print(secrets.token_hex(32))"'
        )

    ENVIRONMENT = os.environ.get("FLASK_ENV", "development")
    SESSION_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = (
        os.environ.get(
            "SESSION_COOKIE_SECURE", "true" if ENVIRONMENT == "production" else "false"
        ).lower()
        == "true"
    )
    REMEMBER_COOKIE_SECURE = (
        os.environ.get(
            "REMEMBER_COOKIE_SECURE", "true" if ENVIRONMENT == "production" else "false"
        ).lower()
        == "true"
    )
    PREFERRED_URL_SCHEME = "https" if ENVIRONMENT == "production" else "http"
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    REMEMBER_COOKIE_DURATION = timedelta(days=30)
    WTF_CSRF_TIME_LIMIT = None
    WTF_CSRF_HEADERS = ["X-CSRFToken", "X-CSRF-Token"]
    TALISMAN_STRICT_TRANSPORT_SECURITY = (
        os.environ.get(
            "TALISMAN_STRICT_TRANSPORT_SECURITY",
            "true" if ENVIRONMENT == "production" else "false",
        ).lower()
        == "true"
    )
    TALISMAN_STRICT_TRANSPORT_SECURITY_MAX_AGE = 31536000
    TALISMAN_STRICT_TRANSPORT_SECURITY_INCLUDE_SUBDOMAINS = True

    _db_url = os.environ.get("DATABASE_URL")
    if _db_url and _db_url.startswith("postgres://"):
        _db_url = _db_url.replace("postgres://", "postgresql://", 1)
    SQLALCHEMY_DATABASE_URI = _db_url or "sqlite:///mini_crm.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Flask-Talisman: configuración de cabeceras de seguridad HTTP
    # Forzar HTTPS por defecto en entornos de producción a menos que se indique lo contrario
    TALISMAN_FORCE_HTTPS = (
        os.environ.get(
            "FORCE_HTTPS",
            "true" if ENVIRONMENT == "production" else "false",
        ).lower()
        == "true"
    )
    TALISMAN_CONTENT_SECURITY_POLICY = {
        "default-src": "'self'",
        "connect-src": [
            "'self'",
            "https://cdn.jsdelivr.net",
        ],
        "script-src": [
            "'self'",
            "https://cdn.jsdelivr.net",
        ],
        "style-src": [
            "'self'",
            "https://cdn.jsdelivr.net",
            "https://fonts.googleapis.com",
        ],
        "font-src": [
            "'self'",
            "https://fonts.gstatic.com",
        ],
        "img-src": [
            "'self'",
            "data:",
            "https://images.unsplash.com",
        ],
    }


class DevelopmentConfig(Config):
    """Configuración de desarrollo: debug activado, SQLite local."""

    DEBUG = True
    SQLALCHEMY_DATABASE_URI = (
        os.environ.get("DATABASE_URL") or "sqlite:///mini_crm_dev.db"
    )


class ProductionConfig(Config):
    """Configuración de producción: debug desactivado, PostgreSQL recomendado."""

    DEBUG = False

    # En producción, DATABASE_URL debe estar definida obligatoriamente
    _prod_db_url = os.environ.get("DATABASE_URL")
    if not _prod_db_url:
        raise ValueError(
            "ERROR: La variable de entorno DATABASE_URL no está definida en el entorno de producción. "
            "Configure una base de datos PostgreSQL para evitar pérdida de datos en contenedores efímeros."
        )
    if _prod_db_url.startswith("postgres://"):
        _prod_db_url = _prod_db_url.replace("postgres://", "postgresql://", 1)
    SQLALCHEMY_DATABASE_URI = _prod_db_url


# Mapa de entornos para selección desde variable FLASK_ENV
config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}


def get_config():
    """Retorna la clase de configuración según FLASK_ENV."""
    env = os.environ.get("FLASK_ENV", "development")
    return config_map.get(env, DevelopmentConfig)
