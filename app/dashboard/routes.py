from datetime import date, datetime, timedelta, timezone

from email_validator import EmailNotValidError, validate_email
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required  # type: ignore
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import (
    Auditoria,
    Cliente,
    Empresa,
    OrdenTrabajo,
    SeguimientoCliente,
    Usuario,
)
from ..utils.auditoria import registrar_auditoria  # type: ignore
from ..utils.empresa_selector import buscar_empresas_para_selector
from ..utils.permissions import role_required  # type: ignore
from ..utils.permissions import user_has_permission
from ..utils.seguimientos_acceso import aplicar_acceso_seguimientos

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@dashboard_bp.route("/")
@login_required
def index():
    """
    Panel principal de bienvenida. Muestra métricas SaaS a Superadmins y métricas de empresa a otros roles.
    """
    if not user_has_permission(current_user, "dashboard.view"):
        abort(403)
    if current_user.rol == "superadmin":
        total_empresas = Empresa.query.count()
        total_usuarios = Usuario.query.count()
        return render_template(
            "dashboard/index.html",
            usuario=current_user,
            superadmin=True,
            total_empresas=total_empresas,
            total_usuarios=total_usuarios,
        )
    hoy = date.today()
    clientes_por_estado = {}
    if user_has_permission(current_user, "clients.view_own"):
        clientes_por_estado = dict(
            db.session.query(Cliente.estado, func.count(Cliente.id))
            .filter(
                Cliente.empresa_id == current_user.empresa_id,
                Cliente.deleted_at.is_(None),
            )
            .group_by(Cliente.estado)
            .all()
        )
    puede_ver_seguimientos = user_has_permission(current_user, "followups.view")
    puede_ver_clientes = user_has_permission(current_user, "clients.view_own")
    tareas_pendientes = []
    tareas_vencidas = 0
    tareas_proximas = 0
    clientes_sin_seguimiento = []
    clientes_sin_seguimiento_total = 0
    if puede_ver_seguimientos:
        consulta_tareas = SeguimientoCliente.query.join(Cliente).filter(
            SeguimientoCliente.empresa_id == current_user.empresa_id,
            Cliente.empresa_id == SeguimientoCliente.empresa_id,
            SeguimientoCliente.estado == "pendiente",
            Cliente.deleted_at.is_(None),
        )
        consulta_tareas = aplicar_acceso_seguimientos(
            consulta_tareas, current_user, current_user.empresa_id
        )
        tareas_vencidas = consulta_tareas.filter(
            SeguimientoCliente.fecha_vencimiento < hoy
        ).count()
        tareas_proximas = consulta_tareas.filter(
            SeguimientoCliente.fecha_vencimiento.between(hoy, hoy + timedelta(days=7))
        ).count()
        tareas_pendientes = (
            consulta_tareas.filter(
                SeguimientoCliente.fecha_vencimiento <= hoy + timedelta(days=7)
            )
            .options(
                selectinload(SeguimientoCliente.cliente),
                selectinload(SeguimientoCliente.responsable),
            )
            .order_by(
                SeguimientoCliente.fecha_vencimiento.asc(),
                SeguimientoCliente.id.asc(),
            )
            .limit(5)
            .all()
        )
    if puede_ver_seguimientos and puede_ver_clientes:
        ultimo_seguimiento = (
            db.session.query(
                SeguimientoCliente.cliente_id.label("cliente_id"),
                func.max(SeguimientoCliente.fecha_creacion).label("ultima_fecha"),
            )
            .join(Cliente, Cliente.id == SeguimientoCliente.cliente_id)
            .filter(
                SeguimientoCliente.empresa_id == current_user.empresa_id,
                Cliente.empresa_id == SeguimientoCliente.empresa_id,
            )
            .group_by(SeguimientoCliente.cliente_id)
            .subquery()
        )
        fecha_actividad = func.coalesce(
            ultimo_seguimiento.c.ultima_fecha, Cliente.fecha_creacion
        )
        consulta_clientes_sin_seguimiento = (
            db.session.query(
                Cliente,
                ultimo_seguimiento.c.ultima_fecha,
                fecha_actividad.label("fecha_actividad"),
            )
            .outerjoin(
                ultimo_seguimiento,
                ultimo_seguimiento.c.cliente_id == Cliente.id,
            )
            .filter(
                Cliente.empresa_id == current_user.empresa_id,
                Cliente.deleted_at.is_(None),
                Cliente.estado.in_(("activo", "prospecto")),
                fecha_actividad < datetime.now(timezone.utc) - timedelta(days=7),
            )
        )
        clientes_sin_seguimiento_total = consulta_clientes_sin_seguimiento.count()
        clientes_sin_seguimiento = (
            consulta_clientes_sin_seguimiento.order_by(
                fecha_actividad.asc(), Cliente.id.asc()
            )
            .limit(10)
            .all()
        )
    return render_template(
        "dashboard/index.html",
        clientes_por_estado=clientes_por_estado,
        usuario=current_user,
        superadmin=False,
        hoy=hoy,
        puede_ver_seguimientos=puede_ver_seguimientos,
        tareas_vencidas=tareas_vencidas,
        tareas_proximas=tareas_proximas,
        tareas_pendientes=tareas_pendientes,
        clientes_sin_seguimiento=clientes_sin_seguimiento,
        clientes_sin_seguimiento_total=clientes_sin_seguimiento_total,
    )


@dashboard_bp.route("/usuarios")
@login_required
def listar_usuarios():
    """
    Muestra la lista de usuarios con paginación. El Superadmin ve a todos los usuarios del sistema,
    mientras que los administradores/usuarios ven únicamente a los de su propia empresa.
    """
    if not user_has_permission(current_user, "users.view"):
        abort(403)
    page = request.args.get("page", 1, type=int)
    per_page = 20
    q = request.args.get("q", "", type=str).strip()
    rol = request.args.get("rol", "", type=str).strip().lower()
    if rol not in {"admin", "usuario", "superadmin"}:
        rol = ""
    empresa_id = request.args.get("empresa_id", type=int)
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    if current_user.rol == "superadmin":
        query = Usuario.query.options(selectinload(Usuario.empresa))
        if empresa_id is not None:
            if db.session.get(Empresa, empresa_id) is None:
                abort(404)
            query = query.filter_by(empresa_id=empresa_id)
        empresas = buscar_empresas_para_selector(empresa_q, empresa_id)
    else:
        empresa_id = current_user.empresa_id
        empresas = []
        query = Usuario.query.filter_by(empresa_id=empresa_id)
    if q:
        query = query.filter(Usuario.email.ilike(f"%{q}%"))
    if rol:
        query = query.filter_by(rol=rol)
    pagination = query.order_by(Usuario.fecha_creacion.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return render_template(
        "dashboard/listar_usuarios.html",
        usuarios=pagination.items,
        pagination=pagination,
        q=q,
        rol=rol,
        empresa_id=empresa_id,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@dashboard_bp.route("/usuarios/nuevo", methods=["GET", "POST"])
@login_required
@role_required("admin", "superadmin")
def crear_usuario():
    """
    Crea un nuevo usuario en la empresa actual. El Superadmin puede asignarlo a cualquier empresa.
    """
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        rol = request.form.get("rol") or "usuario"
        roles_permitidos = {"usuario"}
        if current_user.rol in {"admin", "superadmin"}:
            roles_permitidos.add("admin")
        if current_user.rol == "superadmin":
            roles_permitidos.add("superadmin")
        if rol not in roles_permitidos:
            flash("No tienes permiso para asignar ese rol.", "danger")
            return redirect(url_for("dashboard.crear_usuario"))

        empresa_id = current_user.empresa_id

        if current_user.rol == "superadmin":
            emp_id_form = request.form.get("empresa_id")
            empresa_id = int(emp_id_form) if emp_id_form else None

        if not email or not password:
            flash("Completa todos los campos obligatorios.", "danger")
            return redirect(url_for("dashboard.crear_usuario"))

        # Validar formato de email
        try:
            email = validate_email(email, check_deliverability=False).normalized
        except EmailNotValidError:
            flash("El formato del email no es válido.", "danger")
            return redirect(url_for("dashboard.crear_usuario"))

        # Validar longitud mínima de contraseña
        if len(password) < 8:
            flash("La contraseña debe tener al menos 8 caracteres.", "danger")
            return redirect(url_for("dashboard.crear_usuario"))

        # VALIDACIÓN CORREGIDA: Email único de manera global
        if Usuario.query.filter_by(email=email).first():
            flash("El email ya está registrado en el sistema.", "danger")
            return redirect(url_for("dashboard.crear_usuario"))

        try:
            nuevo = Usuario(
                email=email,
                password=password,  # Setter encapsulado
                rol=rol,
                empresa_id=empresa_id,
            )
            db.session.add(nuevo)
            db.session.commit()

            registrar_auditoria(f"Creó usuario: {email}", empresa_id=empresa_id)
            flash("Usuario creado correctamente.", "success")
            return redirect(url_for("dashboard.listar_usuarios"))
        except Exception:
            db.session.rollback()
            flash("Ocurrió un error al guardar el usuario en base de datos.", "danger")
            return redirect(url_for("dashboard.crear_usuario"))

    empresas = []
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    if current_user.rol == "superadmin":
        empresas = buscar_empresas_para_selector(empresa_q)

    return render_template(
        "dashboard/crear_usuario.html", empresas=empresas, empresa_q=empresa_q
    )


@dashboard_bp.route("/usuarios/editar/<int:id>", methods=["GET", "POST"])
@login_required
@role_required("admin", "superadmin")
def editar_usuario(id):
    """
    Modifica la información de un usuario (con validación estricta de tenant y rol).
    """
    usuario = db.session.get(Usuario, id)
    if not usuario:
        abort(404)

    # Validar que no se editen usuarios de otras empresas si no es Superadmin
    if (
        current_user.rol != "superadmin"
        and usuario.empresa_id != current_user.empresa_id
    ):
        flash(
            "Acceso denegado: No puedes editar usuarios de otros inquilinos.", "danger"
        )
        return redirect(url_for("dashboard.listar_usuarios"))

    if request.method == "POST":
        if current_user.rol != "superadmin" and usuario.rol == "superadmin":
            abort(404)

        rol_nuevo = request.form.get("rol") or usuario.rol
        roles_permitidos = {"usuario"}
        if current_user.rol in {"admin", "superadmin"}:
            roles_permitidos.add("admin")
        if current_user.rol == "superadmin":
            roles_permitidos.add("superadmin")
        if rol_nuevo not in roles_permitidos:
            flash("No tienes permiso para asignar ese rol.", "danger")
            return redirect(url_for("dashboard.editar_usuario", id=id))

        email_nuevo = request.form.get("email")

        existente = Usuario.query.filter_by(email=email_nuevo).first()
        if existente and existente.id != usuario.id:
            flash("El email ya está siendo utilizado por otra cuenta.", "danger")
            return redirect(url_for("dashboard.editar_usuario", id=id))

        usuario.email = email_nuevo

        # Evitar auto-degradación de rol (ej: admin propio no puede cambiarse a usuario)
        if usuario.id != current_user.id or current_user.rol == "superadmin":
            usuario.rol = rol_nuevo

        if current_user.rol == "superadmin":
            emp_id = request.form.get("empresa_id")
            usuario.empresa_id = int(emp_id) if emp_id else None

        password = request.form.get("password")
        if password:
            usuario.password = password

        try:
            db.session.commit()
            registrar_auditoria(
                f"Actualizó datos de usuario: {usuario.email}",
                empresa_id=usuario.empresa_id,
            )
            flash("Usuario actualizado correctamente.", "success")
            return redirect(url_for("dashboard.listar_usuarios"))
        except Exception:
            db.session.rollback()
            flash("Error al actualizar la base de datos.", "danger")
            return redirect(url_for("dashboard.editar_usuario", id=id))

    empresas = []
    empresa_q = request.args.get("empresa_q", "", type=str).strip()
    if current_user.rol == "superadmin":
        empresas = buscar_empresas_para_selector(empresa_q, usuario.empresa_id)

    return render_template(
        "dashboard/editar_usuario.html",
        usuario=usuario,
        empresas=empresas,
        empresa_q=empresa_q,
    )


@dashboard_bp.route("/usuarios/eliminar/<int:id>", methods=["POST"])
@login_required
@role_required("admin", "superadmin")
def eliminar_usuario(id):
    """
    Elimina un usuario. Valida que pertenezca al tenant del administrador y que no sea su propio usuario.
    """
    usuario = db.session.get(Usuario, id)
    if not usuario:
        abort(404)

    if (
        current_user.rol != "superadmin"
        and usuario.empresa_id != current_user.empresa_id
    ):
        flash("Acceso denegado.", "danger")
        return redirect(url_for("dashboard.listar_usuarios"))

    if usuario.id == current_user.id:
        flash("No puedes eliminar tu propio usuario de sesión.", "warning")
        return redirect(url_for("dashboard.listar_usuarios"))

    try:
        email = usuario.email
        emp_id = usuario.empresa_id
        OrdenTrabajo.query.filter_by(tecnico_id=usuario.id).update(
            {"tecnico_id": None}, synchronize_session=False
        )
        db.session.delete(usuario)
        db.session.commit()
        registrar_auditoria(f"Eliminó usuario: {email}", empresa_id=emp_id)
        flash("Usuario eliminado correctamente.", "success")
    except Exception:
        db.session.rollback()
        flash("Error al eliminar el usuario.", "danger")

    return redirect(url_for("dashboard.listar_usuarios"))


@dashboard_bp.route("/reportes")
@login_required
def reportes():
    """
    Genera reportes y métricas visuales. Carga reportes SaaS globales si es Superadmin.
    """
    if not user_has_permission(current_user, "reports.view"):
        abort(403)
    if current_user.rol == "superadmin":
        total_empresas = Empresa.query.count()
        free_empresas = Empresa.query.filter_by(plan="free").count()
        pro_empresas = Empresa.query.filter_by(plan="pro").count()
        enterprise_empresas = Empresa.query.filter_by(plan="enterprise").count()
        planes_labels = ["Free", "Pro", "Enterprise"]
        planes_data = [free_empresas, pro_empresas, enterprise_empresas]
        return render_template(
            "dashboard/reportes.html",
            superadmin=True,
            total_empresas=total_empresas,
            free_empresas=free_empresas,
            pro_empresas=pro_empresas,
            enterprise_empresas=enterprise_empresas,
            planes_labels=planes_labels,
            planes_data=planes_data,
            has_saas_data=any(planes_data),
        )

    activos = Cliente.query.filter_by(
        empresa_id=current_user.empresa_id, estado="activo"
    ).count()
    prospectos = Cliente.query.filter_by(
        empresa_id=current_user.empresa_id, estado="prospecto"
    ).count()
    usuarios_normales = Usuario.query.filter_by(
        empresa_id=current_user.empresa_id, rol="usuario"
    ).count()
    usuarios_admin = Usuario.query.filter_by(
        empresa_id=current_user.empresa_id, rol="admin"
    ).count()
    total_clientes = activos + prospectos
    total_usuarios = usuarios_normales + usuarios_admin

    return render_template(
        "dashboard/reportes.html",
        superadmin=False,
        total_clientes=total_clientes,
        activos=activos,
        prospectos=prospectos,
        total_usuarios=total_usuarios,
        usuarios_normales=usuarios_normales,
        usuarios_admin=usuarios_admin,
        clientes_labels=["Activos", "Prospectos"],
        clientes_data=[activos, prospectos],
        usuarios_labels=["Usuario", "Admin"],
        usuarios_data=[usuarios_normales, usuarios_admin],
        has_clientes_data=total_clientes > 0,
        has_usuarios_data=total_usuarios > 0,
    )


@dashboard_bp.route("/auditoria")
@login_required
@role_required("admin", "superadmin")
def auditoria():
    """
    Historial de auditoría con paginación (Fix #13).
    """
    page = request.args.get("page", 1, type=int)
    per_page = 50

    if current_user.rol == "superadmin":
        query = Auditoria.query.options(
            selectinload(Auditoria.empresa), selectinload(Auditoria.usuario)
        )
        pagination = query.order_by(Auditoria.timestamp.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
    else:
        query = Auditoria.query.options(selectinload(Auditoria.usuario)).filter_by(
            empresa_id=current_user.empresa_id
        )
        pagination = query.order_by(Auditoria.timestamp.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
    return render_template(
        "dashboard/auditoria_empresa.html",
        pagination=pagination,
        logs=pagination.items,
    )
