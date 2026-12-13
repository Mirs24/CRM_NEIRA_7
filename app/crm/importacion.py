import csv
import io
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from email_validator import EmailNotValidError, validate_email
from flask import (
    Response,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required  # type: ignore
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import (
    Cliente,
    Empresa,
)
from ..utils.auditoria import registrar_auditoria
from ..utils.empresa_selector import buscar_empresas_para_selector
from ..utils.permissions import user_has_permission
from .comun import _normalizar_cabecera_csv, _telefono_llamada, crm_bp

logger = logging.getLogger(__name__)

CLIENTE_IMPORT_MAX_BYTES = 5 * 1024 * 1024


CLIENTE_IMPORT_MAX_FILAS = 5000


CLIENTE_IMPORT_SESSION_KEY = "client_import_preview"


CLIENTE_IMPORT_ESTADOS = {"prospecto", "activo", "inactivo"}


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
