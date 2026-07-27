import logging
from datetime import datetime, timezone

from flask import request
from flask_login import current_user

from app.extensions import db
from app.models import Auditoria

logger = logging.getLogger(__name__)


def registrar_auditoria(accion, empresa_id=None):
    """
    Registra una acción de auditoría en la base de datos de manera autónoma.
    Fix #18: Usa logging estructurado en lugar de print().
    Fix #10: Usa datetime.now(timezone.utc) en lugar del deprecated utcnow().
    """
    from flask import has_request_context

    try:
        usuario_id = None
        if has_request_context() and current_user and current_user.is_authenticated:
            usuario_id = current_user.id
            if not empresa_id:
                empresa_id = current_user.empresa_id

        # Capturar IP real (el middleware ProxyFix se encarga de procesar X-Forwarded-For de forma segura)
        ip_address = request.remote_addr if has_request_context() else None

        log = Auditoria(
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            accion=accion,
            ip_address=ip_address,
            timestamp=datetime.now(timezone.utc),  # Fix #10
        )
        db.session.add(log)
        db.session.commit()
        logger.debug(
            f"Auditoría registrada: {accion} | usuario_id={usuario_id} | ip={ip_address}"
        )
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error al registrar auditoría: {e}")
