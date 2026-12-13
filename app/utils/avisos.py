from app.extensions import db
from app.models import ConfiguracionAvisosEmpresa


def avisos_locales_habilitados(empresa_id):
    if not empresa_id:
        return False
    configuracion = db.session.get(ConfiguracionAvisosEmpresa, empresa_id)
    return bool(configuracion and configuracion.habilitado)
