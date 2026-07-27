from email_validator import EmailNotValidError, validate_email
from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required  # type: ignore

from ..extensions import db
from ..models import Auditoria, Cliente, Empresa, Usuario
from ..utils.auditoria import registrar_auditoria  # type: ignore
from ..utils.permissions import role_required  # type: ignore

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@dashboard_bp.route("/")
@login_required
def index():
    """
    Panel principal de bienvenida. Muestra métricas SaaS a Superadmins y métricas de empresa a otros roles.
    """
    if current_user.rol == "superadmin":
        total_empresas = Empresa.query.count()
        total_usuarios = Usuario.query.count()
        total_clientes = Cliente.query.count()
        return render_template(
            "dashboard/index.html",
            usuario=current_user,
            superadmin=True,
            total_empresas=total_empresas,
            total_usuarios=total_usuarios,
            total_clientes=total_clientes,
        )
    return render_template(
        "dashboard/index.html", usuario=current_user, superadmin=False
    )


@dashboard_bp.route("/usuarios")
@login_required
def listar_usuarios():
    """
    Muestra la lista de usuarios con paginación. El Superadmin ve a todos los usuarios del sistema,
    mientras que los administradores/usuarios ven únicamente a los de su propia empresa.
    """
    page = request.args.get("page", 1, type=int)
    per_page = 20
    if current_user.rol == "superadmin":
        pagination = Usuario.query.order_by(Usuario.fecha_creacion.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
    else:
        pagination = (
            Usuario.query.filter_by(empresa_id=current_user.empresa_id)
            .order_by(Usuario.fecha_creacion.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )
    return render_template(
        "dashboard/listar_usuarios.html",
        usuarios=pagination.items,
        pagination=pagination,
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
    if current_user.rol == "superadmin":
        empresas = Empresa.query.order_by(Empresa.nombre).all()

    return render_template("dashboard/crear_usuario.html", empresas=empresas)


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
        email_nuevo = request.form.get("email")

        existente = Usuario.query.filter_by(email=email_nuevo).first()
        if existente and existente.id != usuario.id:
            flash("El email ya está siendo utilizado por otra cuenta.", "danger")
            return redirect(url_for("dashboard.editar_usuario", id=id))

        usuario.email = email_nuevo

        # Evitar auto-degradación de rol (ej: admin propio no puede cambiarse a usuario)
        if usuario.id != current_user.id or current_user.rol == "superadmin":
            usuario.rol = request.form.get("rol") or usuario.rol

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
    if current_user.rol == "superadmin":
        empresas = Empresa.query.order_by(Empresa.nombre).all()

    return render_template(
        "dashboard/editar_usuario.html", usuario=usuario, empresas=empresas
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
        pagination = Auditoria.query.order_by(Auditoria.timestamp.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
    else:
        pagination = (
            Auditoria.query.filter_by(empresa_id=current_user.empresa_id)
            .order_by(Auditoria.timestamp.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )
    return render_template(
        "dashboard/auditoria_empresa.html",
        pagination=pagination,
        logs=pagination.items,
    )
