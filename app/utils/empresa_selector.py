from app.models import Empresa


def buscar_empresas_para_selector(termino="", empresa_seleccionada_id=None, limite=50):
    query = Empresa.query.order_by(Empresa.nombre)
    if termino:
        query = query.filter(Empresa.nombre.ilike(f"%{termino}%"))

    empresas = query.limit(limite).all()
    if empresa_seleccionada_id and all(
        empresa.id != empresa_seleccionada_id for empresa in empresas
    ):
        empresa_seleccionada = Empresa.query.filter_by(
            id=empresa_seleccionada_id
        ).first()
        if empresa_seleccionada:
            empresas.insert(0, empresa_seleccionada)
    return empresas
