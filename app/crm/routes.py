import csv
import io
import json
import logging
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from email_validator import EmailNotValidError, validate_email
from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    stream_with_context,
    url_for,
)
from flask_login import current_user, login_required  # type: ignore
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload
from werkzeug.exceptions import HTTPException

from ..extensions import db
from ..models import (
    Cliente,
    ConfiguracionAutomatizacionEmpresa,
    Empresa,
    SeguimientoCliente,
    Usuario,
)
from ..utils.auditoria import registrar_auditoria
from ..utils.empresa_selector import buscar_empresas_para_selector
from ..utils.permisos_secciones import obtener_capacidades_seccion
from ..utils.permissions import user_has_permission, verificar_limite_clientes
from ..utils.seguimientos_acceso import (
    POLITICAS_SEGUIMIENTOS,
    aplicar_acceso_seguimientos,
    obtener_politica_empresa,
    usuario_pertenece_a_empresa,
)

logger = logging.getLogger(__name__)


crm_bp = Blueprint("crm", __name__, url_prefix="/crm")
CLIENTE_IMPORT_MAX_BYTES = 5 * 1024 * 1024
CLIENTE_IMPORT_MAX_FILAS = 5000
CLIENTE_IMPORT_SESSION_KEY = "client_import_preview"
CLIENTE_IMPORT_ESTADOS = {"prospecto", "activo", "inactivo"}
ESTRATEGIAS_ASIGNACION = {"menos_pendientes", "rotacion"}


def _empresa_id_segura():
    if current_user.rol == "superadmin":
        empresa_id = request.args.get("empresa_id", type=int)
        if empresa_id is not None and db.session.get(Empresa, empresa_id) is None:
            abort(404)
        return empresa_id
    if not current_user.empresa_id:
        abort(403)
    return current_user.empresa_id


def _cliente_del_tenant_o_404(cliente):
    if current_user.rol == "superadmin":
        return cliente
    if not current_user.empresa_id or cliente.empresa_id != current_user.empresa_id:
        abort(404)
    return cliente


def _telefono_llamada(telefono):
    if not telefono:
        return None
    telefono = str(telefono).strip()
    digitos = re.sub(r"[^0-9]", "", telefono)
    if not digitos:
        return None
    return ("+" if telefono.startswith("+") else "") + digitos


def _seleccionar_responsable_automatico(empresa_id):
    role_principal = type(
        "EmpresaAdminPrincipal",
        (),
        {"rol": "admin", "id": 0, "empresa_id": empresa_id},
    )()
    if not obtener_capacidades_seccion(role_principal, "automatizacion")["manage"]:
        return None

    usuarios = Usuario.query.filter_by(empresa_id=empresa_id).order_by(Usuario.id).all()
    if not usuarios:
        return None

    configuracion = (
        ConfiguracionAutomatizacionEmpresa.query.filter_by(empresa_id=empresa_id)
        .with_for_update()
        .first()
    )
    estrategia = (
        configuracion.estrategia_asignacion
        if configuracion
        and configuracion.estrategia_asignacion in ESTRATEGIAS_ASIGNACION
        else "menos_pendientes"
    )
    if estrategia == "rotacion" and configuracion:
        ultimo_id = configuracion.ultimo_responsable_auto_id or 0
        responsable = next(
            (usuario for usuario in usuarios if usuario.id > ultimo_id), usuarios[0]
        )
        configuracion.ultimo_responsable_auto_id = responsable.id
        configuracion.actualizado_en = datetime.now(timezone.utc)
        return responsable.id

    cargas = dict(
        db.session.query(
            SeguimientoCliente.responsable_id, func.count(SeguimientoCliente.id)
        )
        .join(Cliente, Cliente.id == SeguimientoCliente.cliente_id)
        .filter(
            SeguimientoCliente.empresa_id == empresa_id,
            Cliente.empresa_id == SeguimientoCliente.empresa_id,
            Cliente.deleted_at.is_(None),
            SeguimientoCliente.estado == "pendiente",
            SeguimientoCliente.responsable_id.isnot(None),
        )
        .group_by(SeguimientoCliente.responsable_id)
        .all()
    )
    return min(usuarios, key=lambda usuario: (cargas.get(usuario.id, 0), usuario.id)).id


def _normalizar_cabecera_csv(valor):
    sin_acentos = unicodedata.normalize("NFKD", (valor or "").strip().casefold())
    return "".join(
        caracter for caracter in sin_acentos if not unicodedata.combining(caracter)
    )


def _leer_csv_clientes(contenido):
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(
            "El archivo debe estar guardado como CSV UTF-8. En Excel, selecciona CSV UTF-8."
        ) from error

    muestra = texto[:4096]
    try:
        dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t|")
    except csv.Error:
        dialecto = csv.excel

    lector = csv.DictReader(io.StringIO(texto), dialect=dialecto)
    if not lector.fieldnames:
        raise ValueError("El archivo CSV está vacío o no contiene encabezados.")

    columnas = {}
    alias = {
        "nombre": "nombre",
        "name": "nombre",
        "email": "email",
        "correo": "email",
        "correo electronico": "email",
        "telefono": "telefono",
        "phone": "telefono",
        "estado": "estado",
        "status": "estado",
    }
    for encabezado in lector.fieldnames:
        destino = alias.get(_normalizar_cabecera_csv(encabezado))
        if destino:
            columnas[encabezado] = destino
    if "nombre" not in columnas.values():
        raise ValueError("Falta la columna obligatoria 'nombre' en el archivo.")

    filas = []
    errores = []
    for numero, datos in enumerate(lector, start=2):
        if numero > CLIENTE_IMPORT_MAX_FILAS + 1:
            raise ValueError(
                f"El archivo supera el máximo de {CLIENTE_IMPORT_MAX_FILAS} filas."
            )
        if not datos or all(not (valor or "").strip() for valor in datos.values()):
            continue
        if None in datos:
            errores.append(
                {
                    "fila": numero,
                    "error": "La fila tiene más columnas que los encabezados.",
                }
            )
            continue

        fila = {"fila": numero, "nombre": "", "email": "", "telefono": "", "estado": ""}
        for encabezado, valor in datos.items():
            destino = columnas.get(encabezado)
            if destino:
                fila[destino] = (valor or "").strip()

        nombre = fila["nombre"]
        email = fila["email"]
        telefono = fila["telefono"]
        estado = fila["estado"].strip().casefold()
        if not nombre:
            errores.append({"fila": numero, "error": "El nombre es obligatorio."})
            continue
        if len(nombre) > 150 or len(email) > 150 or len(telefono) > 50:
            errores.append(
                {"fila": numero, "error": "Un campo supera la longitud permitida."}
            )
            continue
        if email:
            try:
                fila["email"] = validate_email(
                    email, check_deliverability=False
                ).normalized.casefold()
            except EmailNotValidError:
                errores.append({"fila": numero, "error": "El correo no es válido."})
                continue
        if estado and estado not in CLIENTE_IMPORT_ESTADOS:
            errores.append(
                {
                    "fila": numero,
                    "error": "El estado debe ser prospecto, activo o inactivo.",
                }
            )
            continue
        fila["estado"] = estado
        filas.append(fila)
    return filas, errores


def _clasificar_filas_importacion(filas, empresa_id):
    existentes = Cliente.query.filter_by(empresa_id=empresa_id, deleted_at=None).all()
    por_email = {}
    por_telefono = {}
    for cliente in existentes:
        email = (cliente.email or "").strip().casefold()
        telefono = _telefono_llamada(cliente.telefono)
        if email:
            por_email.setdefault(email, set()).add(cliente.id)
        if telefono:
            por_telefono.setdefault(telefono, set()).add(cliente.id)

    elementos = []
    siguiente_nuevo = 0
    for fila in filas:
        email = fila["email"]
        telefono = _telefono_llamada(fila["telefono"])
        coincidencias = set()
        if email and email in por_email:
            coincidencias.update(por_email[email])
        if telefono and telefono in por_telefono:
            coincidencias.update(por_telefono[telefono])
        if len(coincidencias) > 1:
            elementos.append(
                {
                    "fila": fila["fila"],
                    "nombre": fila["nombre"],
                    "accion": "error",
                    "error": "El correo y el teléfono coinciden con clientes distintos.",
                }
            )
            continue

        if coincidencias:
            objetivo = next(iter(coincidencias))
            accion = (
                "actualizar" if isinstance(objetivo, int) else "actualizar en archivo"
            )
        else:
            siguiente_nuevo += 1
            objetivo = f"nuevo-{siguiente_nuevo}"
            accion = "crear"

        elemento = {
            "fila": fila["fila"],
            "nombre": fila["nombre"],
            "email": email,
            "telefono": fila["telefono"],
            "estado": fila["estado"],
            "accion": accion,
            "objetivo": objetivo,
        }
        elementos.append(elemento)
        if email:
            por_email.setdefault(email, set()).add(objetivo)
        if telefono:
            por_telefono.setdefault(telefono, set()).add(objetivo)

    return {
        "elementos": elementos,
        "crear": sum(item["accion"] == "crear" for item in elementos),
        "actualizar": sum(
            item["accion"] in {"actualizar", "actualizar en archivo"}
            for item in elementos
        ),
        "errores": sum(item["accion"] == "error" for item in elementos),
    }


def _directorio_previsualizaciones_clientes():
    directorio = current_app.config.get("CLIENT_IMPORT_DIR")
    if directorio:
        return Path(directorio)
    return Path(current_app.instance_path) / "uploads" / "client-import-previews"


def _limpiar_previsualizaciones_clientes():
    directorio = _directorio_previsualizaciones_clientes()
    if not directorio.exists():
        return
    limite = datetime.now(timezone.utc) - timedelta(days=1)
    for archivo in directorio.glob("*.json"):
        try:
            modificado = datetime.fromtimestamp(archivo.stat().st_mtime, timezone.utc)
            if modificado < limite:
                archivo.unlink()
        except OSError:
            logger.exception(
                "No se pudo limpiar el archivo temporal de importación %s", archivo
            )


def _empresa_destino_importacion(empresa_id):
    if current_user.rol == "superadmin":
        if not empresa_id:
            return None
        empresa = db.session.get(Empresa, empresa_id)
        if empresa is None:
            abort(404)
        return empresa
    if not current_user.empresa_id:
        abort(403)
    return current_user.empresa


def _renderizar_importacion_clientes(
    empresa, preview=None, errores_csv=None, token=None, error=None
):
    empresa_q = request.values.get("empresa_q", "", type=str).strip()
    empresas = (
        buscar_empresas_para_selector(empresa_q, empresa.id if empresa else None)
        if current_user.rol == "superadmin"
        else []
    )
    return render_template(
        "crm/importar_clientes.html",
        empresa=empresa,
        empresas=empresas,
        empresa_q=empresa_q,
        preview=preview,
        errores_csv=errores_csv or [],
        token=token,
        error=error,
        max_bytes=CLIENTE_IMPORT_MAX_BYTES,
        max_filas=CLIENTE_IMPORT_MAX_FILAS,
    )


@crm_bp.route("/clientes")
@login_required
def listar_clientes():
    """
    Lista clientes de la empresa seleccionada o del tenant actual.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    page = request.args.get("page", 1, type=int)
    per_page = 20
    q = request.args.get("q", "", type=str).strip()
    estado = request.args.get("estado", "", type=str).strip().lower()
    if estado not in {"activo", "prospecto", "inactivo"}:
        estado = ""
    empresa_id = _empresa_id_segura()
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    empresas = (
        buscar_empresas_para_selector(empresa_q, empresa_id)
        if current_user.rol == "superadmin"
        else []
    )
    empresa = db.session.get(Empresa, empresa_id) if empresa_id else None

    if current_user.rol == "superadmin" and empresa_id is None:
        pagination = None
        clientes = []
        total_eliminados = 0
    else:
        query = Cliente.query.filter_by(deleted_at=None, empresa_id=empresa_id)
        if q:
            patron = f"%{q}%"
            query = query.filter(
                or_(
                    Cliente.nombre.ilike(patron),
                    Cliente.email.ilike(patron),
                    Cliente.telefono.ilike(patron),
                )
            )
        if estado:
            query = query.filter_by(estado=estado)

        pagination = query.order_by(Cliente.fecha_creacion.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        clientes = pagination.items
        total_eliminados = (
            Cliente.query.filter_by(empresa_id=empresa_id)
            .filter(Cliente.deleted_at.isnot(None))
            .count()
        )

    return render_template(
        "crm/listar_clientes.html",
        clientes=clientes,
        pagination=pagination,
        total_eliminados=total_eliminados,
        q=q,
        estado=estado,
        empresa=empresa,
        empresa_id=empresa_id,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@crm_bp.route("/clientes/plantilla-importacion")
@login_required
def plantilla_importacion_clientes():
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)
    respuesta = Response(
        "nombre,email,telefono,estado\r\n",
        mimetype="text/csv; charset=utf-8",
    )
    respuesta.headers["Content-Disposition"] = (
        'attachment; filename="plantilla_clientes.csv"'
    )
    return respuesta


@crm_bp.route("/clientes/importar", methods=["GET", "POST"])
@login_required
def importar_clientes():
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    if request.method == "GET":
        _limpiar_previsualizaciones_clientes()
        empresa_id = request.args.get("empresa_id", type=int)
        empresa = _empresa_destino_importacion(empresa_id)
        return _renderizar_importacion_clientes(empresa)

    request.max_content_length = CLIENTE_IMPORT_MAX_BYTES + 128 * 1024
    modo = request.form.get("modo", "previsualizar")
    empresa_id = request.form.get("empresa_id", type=int)
    empresa = _empresa_destino_importacion(empresa_id)
    if empresa is None:
        return _renderizar_importacion_clientes(
            None, error="Selecciona la empresa a la que se cargarán los clientes."
        )

    if modo == "confirmar":
        token = request.form.get("token", "")
        if (
            not re.fullmatch(r"[0-9a-f]{32}", token)
            or session.get(CLIENTE_IMPORT_SESSION_KEY) != token
        ):
            abort(400)
        archivo_temporal = _directorio_previsualizaciones_clientes() / f"{token}.json"
        try:
            staged = json.loads(archivo_temporal.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.exception("No se pudo leer la previsualización de importación")
            session.pop(CLIENTE_IMPORT_SESSION_KEY, None)
            flash(
                "La previsualización venció o no pudo leerse. Carga el CSV nuevamente.",
                "danger",
            )
            return redirect(url_for("crm.importar_clientes", empresa_id=empresa.id))

        if (
            staged.get("usuario_id") != current_user.id
            or staged.get("empresa_id") != empresa.id
        ):
            abort(403)

        plan = _clasificar_filas_importacion(staged["filas"], empresa.id)
        cantidad_actual = Cliente.query.filter_by(
            empresa_id=empresa.id, deleted_at=None
        ).count()
        nuevos = plan["crear"]
        if current_user.rol != "superadmin" and (
            cantidad_actual + nuevos > empresa.limite_clientes
        ):
            return _renderizar_importacion_clientes(
                empresa,
                preview=plan,
                errores_csv=staged.get("errores", []),
                token=token,
                error=(
                    f"La carga agregaría {nuevos} clientes nuevos y superaría el límite "
                    f"de {empresa.limite_clientes} de tu plan. Actualiza el plan o reduce "
                    "las filas nuevas del archivo."
                ),
            )

        clientes_nuevos = {}
        clientes_actualizar = {}
        try:
            for item in plan["elementos"]:
                if item["accion"] == "error":
                    continue
                if item["accion"] == "crear":
                    cliente = Cliente(
                        nombre=item["nombre"],
                        email=item["email"] or None,
                        telefono=item["telefono"] or None,
                        estado=item["estado"] or "prospecto",
                        empresa_id=empresa.id,
                    )
                    db.session.add(cliente)
                    db.session.flush()
                    clientes_nuevos[item["objetivo"]] = cliente
                    continue

                if item["accion"] == "actualizar":
                    cliente = clientes_actualizar.get(item["objetivo"])
                    if cliente is None:
                        cliente = Cliente.query.filter_by(
                            id=item["objetivo"],
                            empresa_id=empresa.id,
                            deleted_at=None,
                        ).first()
                        if cliente is None:
                            raise ValueError(
                                "Un cliente duplicado ya no está disponible para actualizar."
                            )
                        clientes_actualizar[item["objetivo"]] = cliente
                else:
                    cliente = clientes_nuevos.get(item["objetivo"])
                    if cliente is None:
                        raise ValueError(
                            "No se pudo relacionar una fila repetida del archivo."
                        )

                cliente.nombre = item["nombre"]
                if item["email"]:
                    cliente.email = item["email"]
                if item["telefono"]:
                    cliente.telefono = item["telefono"]
                if item["estado"]:
                    cliente.estado = item["estado"]

            db.session.commit()
        except ValueError as error:
            db.session.rollback()
            return _renderizar_importacion_clientes(
                empresa,
                preview=plan,
                errores_csv=staged.get("errores", []),
                token=token,
                error=str(error),
            )
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception("Error al importar clientes para empresa %s", empresa.id)
            return _renderizar_importacion_clientes(
                empresa,
                preview=plan,
                errores_csv=staged.get("errores", []),
                token=token,
                error="No se pudo completar la carga. No se guardaron cambios; inténtalo nuevamente.",
            )

        creados = len(clientes_nuevos)
        actualizados = sum(
            item["accion"] in {"actualizar", "actualizar en archivo"}
            for item in plan["elementos"]
        )
        omitidos = plan["errores"] + len(staged.get("errores", []))
        registrar_auditoria(
            f"Importó clientes desde CSV: {creados} creados, "
            f"{actualizados} actualizados y {omitidos} omitidos",
            empresa_id=empresa.id,
        )
        try:
            archivo_temporal.unlink(missing_ok=True)
        except OSError:
            logger.exception(
                "No se pudo eliminar la previsualización importada %s",
                archivo_temporal,
            )
        session.pop(CLIENTE_IMPORT_SESSION_KEY, None)
        flash(
            f"Carga completada: {creados} creados, {actualizados} actualizados "
            f"y {omitidos} filas omitidas.",
            "success",
        )
        return redirect(url_for("crm.listar_clientes", empresa_id=empresa.id))

    archivo = request.files.get("archivo_csv")
    if archivo is None or not archivo.filename:
        return _renderizar_importacion_clientes(
            empresa, error="Selecciona un archivo CSV para previsualizar."
        )
    if Path(archivo.filename).suffix.casefold() != ".csv":
        return _renderizar_importacion_clientes(
            empresa, error="El formato no es válido. Selecciona un archivo .csv."
        )
    contenido = archivo.stream.read(CLIENTE_IMPORT_MAX_BYTES + 1)
    if len(contenido) > CLIENTE_IMPORT_MAX_BYTES:
        return _renderizar_importacion_clientes(
            empresa,
            error=f"El archivo supera el máximo de {CLIENTE_IMPORT_MAX_BYTES // (1024 * 1024)} MB.",
        )
    try:
        filas, errores_csv = _leer_csv_clientes(contenido)
    except (ValueError, csv.Error) as error:
        return _renderizar_importacion_clientes(
            empresa, error=f"No se pudo leer el CSV: {error}"
        )
    if not filas and not errores_csv:
        return _renderizar_importacion_clientes(
            empresa, error="El CSV no contiene filas de clientes."
        )

    token = uuid.uuid4().hex
    directorio = _directorio_previsualizaciones_clientes()
    try:
        directorio.mkdir(parents=True, exist_ok=True)
        (directorio / f"{token}.json").write_text(
            json.dumps(
                {
                    "usuario_id": current_user.id,
                    "empresa_id": empresa.id,
                    "filas": filas,
                    "errores": errores_csv,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError:
        logger.exception("No se pudo guardar la previsualización del CSV")
        return _renderizar_importacion_clientes(
            empresa,
            error="No se pudo preparar la previsualización. Intenta nuevamente.",
        )

    anterior = session.get(CLIENTE_IMPORT_SESSION_KEY)
    if isinstance(anterior, str) and re.fullmatch(r"[0-9a-f]{32}", anterior):
        anterior_path = directorio / f"{anterior}.json"
        if anterior_path != directorio / f"{token}.json":
            try:
                anterior_path.unlink(missing_ok=True)
            except OSError:
                logger.exception("No se pudo limpiar una previsualización anterior")
    session[CLIENTE_IMPORT_SESSION_KEY] = token
    plan = _clasificar_filas_importacion(filas, empresa.id)
    cantidad_actual = Cliente.query.filter_by(
        empresa_id=empresa.id, deleted_at=None
    ).count()
    error_capacidad = None
    if current_user.rol != "superadmin" and (
        cantidad_actual + plan["crear"] > empresa.limite_clientes
    ):
        error_capacidad = (
            f"La carga agregaría {plan['crear']} clientes nuevos y superaría el límite "
            f"de {empresa.limite_clientes} de tu plan."
        )
    return _renderizar_importacion_clientes(
        empresa,
        preview=plan,
        errores_csv=errores_csv,
        token=token,
        error=error_capacidad,
    )


@crm_bp.route("/clientes/nuevo", methods=["GET", "POST"])
@login_required
def crear_cliente():
    """
    Registra un nuevo cliente validando que el inquilino no supere el límite de su plan.
    """
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    # Superadmins no tienen límite de inquilinos
    if current_user.rol != "superadmin" and not verificar_limite_clientes(
        current_user.empresa
    ):
        flash(
            f"Límite alcanzado: Tu plan ({current_user.empresa.plan.upper()}) tiene un límite de "
            f"{current_user.empresa.limite_clientes} clientes. Adquiere un plan Pro o Enterprise para agregar más.",
            "danger",
        )
        return redirect(url_for("crm.listar_clientes"))

    if request.method == "POST":
        nombre = request.form.get("nombre")
        email = request.form.get("email")
        telefono = request.form.get("telefono")
        estado = request.form.get("estado") or "prospecto"
        empresa_id = current_user.empresa_id

        # El Superadmin puede asociar el cliente a cualquier empresa
        if current_user.rol == "superadmin":
            emp_id_form = request.form.get("empresa_id")
            if not emp_id_form:
                flash(
                    "Debes seleccionar una empresa para asociar este cliente.", "danger"
                )
                return redirect(url_for("crm.crear_cliente"))
            empresa_id = int(emp_id_form)

        if not nombre:
            flash("El campo nombre es de carácter obligatorio.", "danger")
            return redirect(url_for("crm.crear_cliente"))

        try:
            nuevo_cliente = Cliente(
                nombre=nombre,
                email=email,
                telefono=telefono,
                estado=estado,
                empresa_id=empresa_id,
            )
            db.session.add(nuevo_cliente)
            db.session.commit()

            registrar_auditoria(f"Registró cliente: {nombre}", empresa_id=empresa_id)
            flash("Cliente registrado con éxito.", "success")
            return redirect(url_for("crm.listar_clientes", empresa_id=empresa_id))
        except Exception:
            db.session.rollback()
            logger.error("Error al registrar cliente '%s'", nombre)
            flash("Error al registrar cliente en la base de datos.", "danger")
            return redirect(url_for("crm.crear_cliente"))

    empresas = []
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    empresa_seleccionada_id = request.args.get("empresa_id", type=int)
    if current_user.rol == "superadmin":
        empresas = buscar_empresas_para_selector(empresa_q, empresa_seleccionada_id)

    return render_template(
        "crm/crear_cliente.html",
        empresas=empresas,
        empresa_q=empresa_q,
        empresa_seleccionada_id=empresa_seleccionada_id,
    )


@crm_bp.route("/clientes/editar/<int:id>", methods=["GET", "POST"])
@login_required
def editar_cliente(id):
    """
    Edita la información del cliente validando pertenencia al inquilino.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)

    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado: Este cliente pertenece a otra organización.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    required_permission = (
        "clients.manage_own" if request.method == "POST" else "clients.view_own"
    )
    if not user_has_permission(current_user, required_permission):
        abort(403)

    if request.method == "POST":
        cliente.nombre = request.form.get("nombre")
        cliente.email = request.form.get("email")
        cliente.telefono = request.form.get("telefono")
        cliente.estado = request.form.get("estado") or "prospecto"

        if current_user.rol == "superadmin":
            emp_id_form = request.form.get("empresa_id")
            if emp_id_form:
                cliente.empresa_id = int(emp_id_form)

        try:
            db.session.commit()
            registrar_auditoria(
                f"Actualizó cliente ID {cliente.id}: {cliente.nombre}",
                empresa_id=cliente.empresa_id,
            )
            flash("Cliente actualizado con éxito.", "success")
            return redirect(
                url_for("crm.listar_clientes", empresa_id=cliente.empresa_id)
            )
        except Exception:
            db.session.rollback()
            flash("Ocurrió un error al actualizar los datos.", "danger")
            return redirect(url_for("crm.editar_cliente", id=id))

    empresas = []
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    if current_user.rol == "superadmin":
        empresas = buscar_empresas_para_selector(empresa_q, cliente.empresa_id)

    return render_template(
        "crm/editar_cliente.html",
        cliente=cliente,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@crm_bp.route("/clientes/eliminar/<int:id>", methods=["POST"])
@login_required
def eliminar_cliente(id):
    """
    Elimina lógicamente un cliente (Soft Delete).
    Fix #10: Usa datetime.now(timezone.utc) en lugar del deprecated utcnow().
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)

    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    try:
        nombre = cliente.nombre
        emp_id = cliente.empresa_id
        cliente.deleted_at = datetime.now(timezone.utc)  # Fix #10
        db.session.commit()
        registrar_auditoria(f"Eliminó lógicamente cliente: {nombre}", empresa_id=emp_id)
        flash("Cliente enviado a la papelera con éxito.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error al eliminar cliente {id}: {e}")
        flash("Error al intentar eliminar el cliente.", "danger")

    return redirect(url_for("crm.listar_clientes", empresa_id=emp_id))


@crm_bp.route("/clientes/papelera")
@login_required
def papelera():
    """
    Muestra la papelera de reciclaje con los clientes eliminados lógicamente.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    empresa_id = _empresa_id_segura()
    if current_user.rol == "superadmin" and empresa_id is None:
        return redirect(url_for("crm.listar_clientes"))
    page = max(request.args.get("page", 1, type=int), 1)
    query = Cliente.query.filter(Cliente.deleted_at.isnot(None))
    if current_user.rol == "superadmin":
        query = query.options(selectinload(Cliente.empresa))
    query = query.filter_by(empresa_id=empresa_id)
    pagination = query.order_by(Cliente.deleted_at.desc(), Cliente.id.desc()).paginate(
        page=page, per_page=50, error_out=False
    )
    return render_template(
        "crm/papelera.html",
        clientes=pagination.items,
        pagination=pagination,
        empresa_id=empresa_id,
    )


@crm_bp.route("/clientes/restaurar/<int:id>", methods=["POST"])
@login_required
def restaurar_cliente(id):
    """
    Restaura un cliente eliminado lógicamente.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)
    if (
        cliente.deleted_at is not None
        and current_user.rol != "superadmin"
        and not verificar_limite_clientes(cliente.empresa)
    ):
        flash("No puedes restaurar: alcanzaste el límite de tu plan.", "danger")
        return redirect(url_for("crm.papelera"))
    try:
        cliente.deleted_at = None
        db.session.commit()
        registrar_auditoria(
            f"Restauró cliente: {cliente.nombre}", empresa_id=cliente.empresa_id
        )
        flash("Cliente restaurado con éxito.", "success")
    except Exception:
        db.session.rollback()
        flash("Error al intentar restaurar el cliente.", "danger")
    return redirect(url_for("crm.papelera", empresa_id=cliente.empresa_id))


@crm_bp.route("/clientes/eliminar_permanente/<int:id>", methods=["POST"])
@login_required
def eliminar_permanente(id):
    """
    Elimina un cliente de forma definitiva de la base de datos.
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        flash("Acceso denegado.", "danger")
        return redirect(url_for("crm.listar_clientes"))
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)
    try:
        nombre = cliente.nombre
        emp_id = cliente.empresa_id
        db.session.delete(cliente)
        db.session.commit()
        registrar_auditoria(
            f"Eliminó permanentemente cliente: {nombre}", empresa_id=emp_id
        )
        flash("Cliente eliminado definitivamente.", "success")
    except Exception:
        db.session.rollback()
        flash("Error al eliminar el cliente de forma permanente.", "danger")
    return redirect(url_for("crm.papelera", empresa_id=emp_id))


@crm_bp.route("/clientes/kanban")
@login_required
def kanban():
    """
    Vista de pipeline visual (Tablero Kanban) de clientes.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    empresa_id = _empresa_id_segura()
    if current_user.rol == "superadmin" and empresa_id is None:
        return redirect(url_for("crm.listar_clientes"))
    per_page = 20

    def paginar_estado(estado):
        query = Cliente.query.options(selectinload(Cliente.empresa)).filter_by(
            estado=estado, deleted_at=None, empresa_id=empresa_id
        )
        page = max(request.args.get(f"{estado}_page", 1, type=int), 1)
        return query.order_by(
            Cliente.fecha_creacion.desc(), Cliente.id.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)

    prospectos = paginar_estado("prospecto")
    activos = paginar_estado("activo")
    inactivos = paginar_estado("inactivo")

    eliminados_query = Cliente.query.filter(Cliente.deleted_at.isnot(None))
    eliminados_query = eliminados_query.filter_by(empresa_id=empresa_id)
    total_eliminados = eliminados_query.count()
    return render_template(
        "crm/kanban.html",
        prospectos=prospectos,
        activos=activos,
        inactivos=inactivos,
        total_eliminados=total_eliminados,
        empresa_id=empresa_id,
    )


@crm_bp.route("/clientes/cambiar_estado/<int:id>", methods=["POST"])
@login_required
def cambiar_estado(id):
    """
    Actualiza el estado de un cliente vía AJAX (usado en el tablero Kanban).
    """
    cliente = db.session.get(Cliente, id)
    if not cliente:
        abort(404)
    try:
        cliente = _cliente_del_tenant_o_404(cliente)
    except HTTPException:
        return jsonify({"status": "error", "message": "Acceso denegado"}), 403
    if not user_has_permission(current_user, "clients.manage_own"):
        abort(403)

    data = request.get_json() or {}
    nuevo_estado = data.get("estado")
    if nuevo_estado not in ["prospecto", "activo", "inactivo"]:
        return jsonify({"status": "error", "message": "Estado inválido"}), 400

    estado_anterior = cliente.estado
    cliente.estado = nuevo_estado
    try:
        db.session.commit()
        registrar_auditoria(
            f"Cambió estado de cliente '{cliente.nombre}' de '{estado_anterior}' a '{nuevo_estado}'",
            empresa_id=cliente.empresa_id,
        )
        return jsonify(
            {"status": "success", "message": "Estado actualizado correctamente"}
        )
    except Exception:
        db.session.rollback()
        return (
            jsonify(
                {"status": "error", "message": "Error al guardar en base de datos"}
            ),
            500,
        )


@crm_bp.route("/clientes/exportar/csv")
@login_required
def exportar_csv():
    """
    Exporta la lista de clientes del tenant en formato CSV.
    Fix #17: Nueva funcionalidad de exportación.
    """
    if not user_has_permission(current_user, "clients.view_own"):
        abort(403)
    empresa_id = _empresa_id_segura()
    if current_user.rol == "superadmin" and empresa_id is None:
        return redirect(url_for("crm.listar_clientes"))
    query = Cliente.query.filter_by(deleted_at=None, empresa_id=empresa_id)

    registrar_auditoria("Exportó lista de clientes en CSV", empresa_id=empresa_id)

    def generar_csv():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["ID", "Nombre", "Email", "Teléfono", "Estado", "Fecha de Registro"]
        )
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for index, cliente in enumerate(
            query.order_by(Cliente.id.asc()).yield_per(500), start=1
        ):
            writer.writerow(
                [
                    cliente.id,
                    cliente.nombre,
                    cliente.email or "",
                    cliente.telefono or "",
                    cliente.estado,
                    (
                        cliente.fecha_creacion.strftime("%Y-%m-%d %H:%M")
                        if cliente.fecha_creacion
                        else ""
                    ),
                ]
            )
            if index % 500 == 0:
                yield output.getvalue()
                output.seek(0)
                output.truncate(0)

        if output.tell():
            yield output.getvalue()

    return Response(
        stream_with_context(generar_csv()),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=clientes_export.csv"},
    )


@crm_bp.route("/seguimientos")
@login_required
def listar_seguimientos():
    if not user_has_permission(current_user, "followups.view"):
        abort(403)
    page = max(request.args.get("page", 1, type=int), 1)
    estado = request.args.get("estado", "pendiente", type=str)
    if estado not in {"pendiente", "completada", "todos"}:
        estado = "pendiente"

    query = (
        SeguimientoCliente.query.join(Cliente)
        .filter(Cliente.deleted_at.is_(None))
        .filter(Cliente.empresa_id == SeguimientoCliente.empresa_id)
        .options(
            selectinload(SeguimientoCliente.cliente),
            selectinload(SeguimientoCliente.responsable),
            selectinload(SeguimientoCliente.empresa),
        )
    )
    empresa_id = _empresa_id_segura()
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    empresas = (
        buscar_empresas_para_selector(empresa_q, empresa_id)
        if current_user.rol == "superadmin"
        else []
    )
    if current_user.rol == "superadmin" and empresa_id is None:
        pagination = None
    else:
        query = query.filter(SeguimientoCliente.empresa_id == empresa_id)
        query = aplicar_acceso_seguimientos(query, current_user, empresa_id)
        if estado != "todos":
            query = query.filter(SeguimientoCliente.estado == estado)

        pagination = query.order_by(
            SeguimientoCliente.fecha_vencimiento.asc().nullslast(),
            SeguimientoCliente.fecha_creacion.desc(),
        ).paginate(page=page, per_page=20, error_out=False)
    return render_template(
        "crm/seguimientos.html",
        pagination=pagination,
        estado=estado,
        hoy=date.today(),
        empresa_id=empresa_id,
        empresa=db.session.get(Empresa, empresa_id) if empresa_id else None,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@crm_bp.route("/clientes/<int:id>/seguimientos", methods=["GET", "POST"])
@login_required
def seguimientos_cliente(id):
    cliente = db.session.get(Cliente, id)
    if not cliente or cliente.deleted_at is not None:
        abort(404)
    _cliente_del_tenant_o_404(cliente)
    required_permission = (
        "followups.manage" if request.method == "POST" else "followups.view"
    )
    if not user_has_permission(current_user, required_permission):
        abort(403)
    politica_acceso = obtener_politica_empresa(cliente.empresa_id)
    puede_asignar = current_user.rol in {"admin", "superadmin"}

    if request.method == "POST":
        tipo = request.form.get("tipo", "", type=str)
        titulo = request.form.get("titulo", "", type=str).strip()
        descripcion = request.form.get("descripcion", "", type=str).strip()
        fecha_texto = request.form.get("fecha_vencimiento", "", type=str).strip()
        if tipo not in {"tarea", "llamada", "reunion", "correo", "nota"}:
            flash("Selecciona un tipo de seguimiento válido.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))
        if not titulo:
            flash("El título es obligatorio.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))
        if len(titulo) > 200 or len(descripcion) > 4000:
            flash("El título o los detalles superan el máximo permitido.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))

        fecha_vencimiento = None
        if fecha_texto:
            try:
                fecha_vencimiento = date.fromisoformat(fecha_texto)
            except ValueError:
                flash("La fecha de vencimiento no es válida.", "danger")
                return redirect(url_for("crm.seguimientos_cliente", id=id))
        if tipo == "tarea" and not fecha_vencimiento:
            flash("Las tareas necesitan una fecha de vencimiento.", "danger")
            return redirect(url_for("crm.seguimientos_cliente", id=id))

        responsable_texto = (
            request.form.get("responsable_id", "", type=str).strip()
            if puede_asignar
            else ""
        )
        responsable_id = None
        if responsable_texto:
            try:
                responsable_id = int(responsable_texto)
            except ValueError:
                flash("Selecciona un responsable válido.", "danger")
                return redirect(url_for("crm.seguimientos_cliente", id=id))
            if not usuario_pertenece_a_empresa(responsable_id, cliente.empresa_id):
                flash(
                    "El responsable debe pertenecer a la empresa del cliente.", "danger"
                )
                return redirect(url_for("crm.seguimientos_cliente", id=id))
        elif tipo == "tarea":
            responsable_id = _seleccionar_responsable_automatico(cliente.empresa_id)
        elif current_user.empresa_id == cliente.empresa_id:
            responsable_id = current_user.id

        usuarios_compartidos_ids = set()
        if puede_asignar and politica_acceso == "usuarios_seleccionados":
            usuarios_texto = request.form.getlist("usuarios_compartidos")
            if len(usuarios_texto) > 50:
                flash(
                    "Puedes compartir un seguimiento con hasta 50 usuarios.", "danger"
                )
                return redirect(url_for("crm.seguimientos_cliente", id=id))
            for usuario_texto in usuarios_texto:
                try:
                    usuario_id = int(usuario_texto)
                except ValueError:
                    flash("La lista de usuarios compartidos no es válida.", "danger")
                    return redirect(url_for("crm.seguimientos_cliente", id=id))
                if not usuario_pertenece_a_empresa(usuario_id, cliente.empresa_id):
                    flash(
                        "Solo puedes compartir con usuarios de la misma empresa.",
                        "danger",
                    )
                    return redirect(url_for("crm.seguimientos_cliente", id=id))
                usuarios_compartidos_ids.add(usuario_id)
            miembros_validos = {
                usuario_id
                for (usuario_id,) in db.session.query(Usuario.id)
                .filter(
                    Usuario.id.in_(usuarios_compartidos_ids),
                    Usuario.empresa_id == cliente.empresa_id,
                )
                .all()
            }
            if miembros_validos != usuarios_compartidos_ids:
                flash(
                    "Solo puedes compartir con usuarios de la misma empresa.", "danger"
                )
                return redirect(url_for("crm.seguimientos_cliente", id=id))

        ahora = datetime.now(timezone.utc)
        seguimiento = SeguimientoCliente(
            empresa_id=cliente.empresa_id,
            cliente_id=cliente.id,
            creado_por_id=current_user.id,
            responsable_id=responsable_id,
            tipo=tipo,
            titulo=titulo,
            descripcion=descripcion or None,
            estado="pendiente" if tipo == "tarea" else "completada",
            fecha_vencimiento=fecha_vencimiento,
            completado_en=ahora if tipo != "tarea" else None,
        )
        if usuarios_compartidos_ids:
            seguimiento.usuarios_compartidos = Usuario.query.filter(
                Usuario.id.in_(usuarios_compartidos_ids),
                Usuario.empresa_id == cliente.empresa_id,
            ).all()
        db.session.add(seguimiento)
        try:
            db.session.commit()
            registrar_auditoria(
                f"Registró seguimiento para cliente '{cliente.nombre}': {titulo}",
                empresa_id=cliente.empresa_id,
            )
            flash("Seguimiento registrado.", "success")
        except Exception:
            db.session.rollback()
            logger.exception("No se pudo registrar seguimiento para cliente %s", id)
            flash("No se pudo guardar el seguimiento.", "danger")
        return redirect(url_for("crm.seguimientos_cliente", id=id))

    page = max(request.args.get("page", 1, type=int), 1)
    query = (
        SeguimientoCliente.query.filter_by(
            empresa_id=cliente.empresa_id, cliente_id=cliente.id
        )
        .join(Cliente)
        .filter(Cliente.empresa_id == SeguimientoCliente.empresa_id)
    )
    query = aplicar_acceso_seguimientos(query, current_user, cliente.empresa_id)
    usuarios_q = (
        request.args.get("usuario_q", "", type=str).strip() if puede_asignar else ""
    )
    usuarios = []
    if puede_asignar:
        usuarios_query = Usuario.query.filter_by(empresa_id=cliente.empresa_id)
        if usuarios_q:
            usuarios_query = usuarios_query.filter(
                Usuario.email.ilike(f"%{usuarios_q}%")
            )
        usuarios = usuarios_query.order_by(Usuario.email).limit(50).all()
        if current_user.empresa_id == cliente.empresa_id and all(
            usuario.id != current_user.id for usuario in usuarios
        ):
            usuarios.append(current_user._get_current_object())
    pagination = (
        query.options(
            selectinload(SeguimientoCliente.responsable),
            selectinload(SeguimientoCliente.creador),
        )
        .order_by(
            SeguimientoCliente.fecha_creacion.desc(), SeguimientoCliente.id.desc()
        )
        .paginate(page=page, per_page=20, error_out=False)
    )
    return render_template(
        "crm/seguimiento_cliente.html",
        cliente=cliente,
        telefono_llamada=_telefono_llamada(cliente.telefono),
        pagination=pagination,
        hoy=date.today(),
        usuarios=usuarios,
        usuarios_q=usuarios_q,
        politica_acceso=politica_acceso,
        politica_etiqueta=POLITICAS_SEGUIMIENTOS[politica_acceso],
        puede_asignar=puede_asignar,
    )


@crm_bp.route("/seguimientos/<int:id>/completar", methods=["POST"])
@login_required
def completar_seguimiento(id):
    if not user_has_permission(current_user, "followups.manage"):
        abort(403)
    query = (
        SeguimientoCliente.query.join(Cliente)
        .filter(SeguimientoCliente.id == id)
        .filter(Cliente.deleted_at.is_(None))
        .filter(Cliente.empresa_id == SeguimientoCliente.empresa_id)
    )
    empresa_id = _empresa_id_segura()
    if empresa_id is not None:
        query = query.filter_by(empresa_id=empresa_id)
        query = aplicar_acceso_seguimientos(query, current_user, empresa_id)
    seguimiento = query.first_or_404()
    if seguimiento.tipo != "tarea":
        abort(400)

    seguimiento.estado = "completada"
    seguimiento.completado_en = datetime.now(timezone.utc)
    db.session.commit()
    registrar_auditoria(
        f"Completó seguimiento '{seguimiento.titulo}' para cliente '{seguimiento.cliente.nombre}'",
        empresa_id=seguimiento.empresa_id,
    )
    flash("Tarea marcada como completada.", "success")
    return redirect(url_for("crm.seguimientos_cliente", id=seguimiento.cliente_id))
