from functools import wraps
from flask import request, jsonify, g
from app.models import Usuario

def token_required(f):
    """
    Decorador para autenticar peticiones de la API REST mediante Bearer Token.
    Valida además si la empresa tiene acceso a la API según su plan.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth_header = request.headers.get("Authorization")
        
        if auth_header:
            parts = auth_header.split(" ")
            if len(parts) == 2 and parts[0].lower() == "bearer":
                token = parts[1]

        if not token:
            return jsonify({
                "status": "error",
                "message": "Token de acceso ausente. Provee la cabecera 'Authorization: Bearer <token>'"
            }), 401

        import hashlib
        from app.extensions import db

        hashed_token = hashlib.sha256(token.encode("utf-8")).hexdigest()
        usuario = Usuario.query.filter_by(api_token=hashed_token).first()
        if not usuario:
            # Compatibilidad hacia atrás: buscar token en texto plano
            usuario = Usuario.query.filter_by(api_token=token).first()
            if usuario:
                # Migración automática al primer uso exitoso
                try:
                    usuario.api_token = hashed_token
                    db.session.commit()
                except Exception as e:
                    db.session.rollback()
                    import logging
                    logging.getLogger(__name__).error(f"Error al migrar token de usuario {usuario.id}: {e}")
            else:
                return jsonify({
                    "status": "error",
                    "message": "Token de acceso inválido o revocado."
                }), 401

        # Validar acceso a la API según el plan del tenant (Pro y Enterprise tienen API, Free no)
        if usuario.rol != "superadmin":
            if not usuario.empresa or usuario.empresa.plan == "free":
                return jsonify({
                    "status": "error",
                    "message": "Acceso denegado: Tu plan actual (Free) no tiene habilitada la API REST. Actualiza tu suscripción."
                }), 403

        # Inyectar el contexto de la petición en flask.g
        g.api_user = usuario
        g.api_empresa = usuario.empresa

        return f(*args, **kwargs)
    return decorated
