from sqlalchemy import or_

from app.extensions import db
from app.models import ConfiguracionSistema, Empresa, SeguimientoCliente, Usuario

POLITICAS_SEGUIMIENTOS = {
    "creador_responsable": "Creador y responsable",
    "administradores_responsables": "Administradores, creador y responsable",
    "empresa_completa": "Toda la empresa",
    "usuarios_seleccionados": "Usuarios seleccionados",
}
POLITICA_SEGUIMIENTOS_PREDETERMINADA = "administradores_responsables"


def obtener_politica_global():
    configuracion = db.session.get(ConfiguracionSistema, 1)
    if (
        configuracion
        and configuracion.politica_acceso_seguimientos in POLITICAS_SEGUIMIENTOS
    ):
        return configuracion.politica_acceso_seguimientos
    return POLITICA_SEGUIMIENTOS_PREDETERMINADA


def obtener_politica_empresa(empresa_id):
    empresa = db.session.get(Empresa, empresa_id)
    if empresa and empresa.politica_acceso_seguimientos in POLITICAS_SEGUIMIENTOS:
        return empresa.politica_acceso_seguimientos
    return obtener_politica_global()


def aplicar_acceso_seguimientos(query, usuario, empresa_id):
    if usuario.rol == "superadmin":
        return query

    politica = obtener_politica_empresa(empresa_id)
    if politica == "empresa_completa":
        return query
    if politica == "administradores_responsables" and usuario.rol == "admin":
        return query

    acceso_directo = or_(
        SeguimientoCliente.creado_por_id == usuario.id,
        SeguimientoCliente.responsable_id == usuario.id,
    )
    if politica == "usuarios_seleccionados":
        acceso_directo = or_(
            acceso_directo,
            SeguimientoCliente.usuarios_compartidos.any(Usuario.id == usuario.id),
        )
    return query.filter(acceso_directo)


def usuario_pertenece_a_empresa(usuario_id, empresa_id):
    return (
        Usuario.query.filter_by(id=usuario_id, empresa_id=empresa_id).first()
        is not None
    )
