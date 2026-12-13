import hashlib
import hmac
import logging
import os
import secrets
from urllib.parse import urlparse

from email_validator import EmailNotValidError, validate_email
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf.csrf import generate_csrf
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db, limiter, login_manager
from ..models import Empresa, Usuario
from ..utils.auditoria import registrar_auditoria

logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

# Definir UNA sola vez para evitar inconsistencias entre registro y login
_SUPERADMIN_EMAIL = (
    os.environ.get("SUPERADMIN_EMAIL", "Administracion@sistema.com").strip().casefold()
)
_LOGIN_DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))
_LOGIN_MAX_PASSWORD_LENGTH = 1024


def _login_account_rate_limit_key():
    email = request.form.get("email", "")[:320].strip().casefold() or "<empty>"
    secret_key = current_app.secret_key
    if not isinstance(secret_key, str):
        raise RuntimeError("SECRET_KEY debe ser una cadena.")
    email_digest = hmac.new(
        secret_key.encode("utf-8"), email.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"login-account:{email_digest}"


@login_manager.user_loader
def load_user(user_id):
    # Fix #11: db.session.get() en lugar de .query.get() (deprecated en SQLAlchemy 2.x)
    return db.session.get(Usuario, int(user_id))


def _es_url_segura(url):
    """
    Valida que la URL de redirección (next) sea relativa al sitio actual.
    Previene ataques de Open Redirect (#4).
    """
    if not url:
        return False
    parsed = urlparse(url)
    # Una URL segura no tiene dominio externo (netloc vacío) y es una ruta relativa
    return parsed.netloc == "" and parsed.scheme == ""  # type: ignore


def _validar_email(email):
    """Valida el formato del email usando email-validator. Retorna email normalizado o None."""
    try:
        info = validate_email(email, check_deliverability=False)
        return info.normalized
    except EmailNotValidError:
        return None


@auth_bp.route("/registro", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def registro():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        nombre_empresa = request.form.get("nombre_empresa", "").strip()
        email_raw = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # Validaciones básicas
        if not nombre_empresa or not email_raw or not password or not confirm_password:
            flash("Completa todos los campos.", "danger")
            return redirect(url_for("auth.registro"))

        # Fix #9: Validar formato del email
        email = _validar_email(email_raw)
        if not email:
            flash("El email no tiene un formato válido.", "danger")
            return redirect(url_for("auth.registro"))
        email = email.casefold()

        # Evitar registro con el email de superadmin
        if email.strip().casefold() == _SUPERADMIN_EMAIL.strip().casefold():
            flash(
                "El correo de administración global no puede registrarse desde este formulario.",
                "danger",
            )
            return redirect(url_for("auth.registro"))

        # Fix #8: Confirmar contraseña
        if password != confirm_password:
            flash("Las contraseñas no coinciden.", "danger")
            return redirect(url_for("auth.registro"))

        if len(password) < 8:
            flash("La contraseña debe tener al menos 8 caracteres.", "danger")
            return redirect(url_for("auth.registro"))

        if Empresa.query.filter_by(nombre=nombre_empresa).first():
            flash("El nombre de empresa ya está registrado.", "danger")
            return redirect(url_for("auth.registro"))

        if Usuario.query.filter_by(email=email).first():
            flash("El email ya está registrado.", "danger")
            return redirect(url_for("auth.registro"))

        try:
            empresa = Empresa(nombre=nombre_empresa, plan="free", limite_clientes=5)
            db.session.add(empresa)
            db.session.commit()

            usuario = Usuario(
                email=email,  # type: ignore
                password=password,
                rol="admin",
                empresa_id=empresa.id,
            )
            db.session.add(usuario)
            db.session.commit()

            registrar_auditoria(
                "Registro de nueva empresa y cuenta administradora",
                empresa_id=empresa.id,
            )
            flash("Registro exitoso. Ya puedes iniciar sesión.", "success")
            return redirect(url_for("auth.login"))
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error en registro: {e}")
            flash("Ocurrió un error inesperado. Intenta de nuevo.", "danger")
            return redirect(url_for("auth.registro"))

    return render_template("auth/registro.html")


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
@limiter.limit("5 per minute", key_func=_login_account_rate_limit_key, methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        email_input = request.form.get("email", "")
        email_raw = email_input.strip() if len(email_input) <= 320 else ""
        password = request.form.get("password", "")

        email = _validar_email(email_raw)
        usuario = None

        if email:
            email = email.casefold()
            usuario = Usuario.query.filter_by(email=email).first()

        if len(password) > _LOGIN_MAX_PASSWORD_LENGTH:
            password_matches = False
            check_password_hash(_LOGIN_DUMMY_PASSWORD_HASH, "oversized-login-password")
        elif usuario:
            password_matches = usuario.verify_password(password)
        else:
            password_matches = check_password_hash(_LOGIN_DUMMY_PASSWORD_HASH, password)

        if usuario and password_matches:

            if usuario.email.strip().casefold() == _SUPERADMIN_EMAIL.strip().casefold():
                if usuario.rol != "superadmin":
                    usuario.rol = "superadmin"
                    db.session.commit()

            session.clear()
            g.pop("csrf_token", None)
            generate_csrf()
            login_user(usuario)

            registrar_auditoria(
                "Inicio de sesión exitoso", empresa_id=usuario.empresa_id
            )

            flash("Bienvenido de nuevo.", "success")

            next_page = request.args.get("next")
            if not _es_url_segura(next_page):
                next_page = url_for("dashboard.index")

            return redirect(next_page)

        if usuario:
            registrar_auditoria(
                "Intento fallido de inicio de sesión", empresa_id=usuario.empresa_id
            )

        flash("Email o contraseña incorrectos.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    registrar_auditoria("Cierre de sesión", empresa_id=current_user.empresa_id)
    logout_user()
    flash("Sesión cerrada correctamente.", "success")
    return redirect(url_for("auth.login"))
