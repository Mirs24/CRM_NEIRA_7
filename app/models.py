from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

seguimientos_compartidos = db.Table(
    "seguimientos_compartidos",
    db.Column(
        "seguimiento_id",
        db.Integer,
        db.ForeignKey("seguimientos_cliente.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column(
        "usuario_id",
        db.Integer,
        db.ForeignKey("usuarios.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Empresa(db.Model):
    __tablename__ = "empresas"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), unique=True, nullable=False)
    plan = db.Column(db.String(50), nullable=False, default="free")
    limite_clientes = db.Column(db.Integer, nullable=False, default=5)
    politica_acceso_seguimientos = db.Column(db.String(40), nullable=True)
    fecha_creacion = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    usuarios = db.relationship(
        "Usuario", backref="empresa", lazy=True, cascade="all, delete-orphan"
    )
    clientes = db.relationship(
        "Cliente", backref="empresa", lazy=True, cascade="all, delete-orphan"
    )
    auditorias = db.relationship(
        "Auditoria", backref="empresa", lazy=True, cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Empresa {self.nombre}>"


class Usuario(db.Model, UserMixin):
    __tablename__ = "usuarios"
    __table_args__ = (
        Index("ix_usuarios_empresa_fecha", "empresa_id", "fecha_creacion"),
        Index("ix_usuarios_fecha", "fecha_creacion"),
    )
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(50), nullable=False, default="usuario")
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=True)
    api_token = db.Column(db.String(150), unique=True, nullable=True, index=True)
    fecha_creacion = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    auditorias = db.relationship("Auditoria", backref="usuario", lazy=True)

    @property
    def password(self):
        raise AttributeError("La contraseña no es un atributo de lectura.")

    @password.setter
    def password(self, password):
        self.password_hash = generate_password_hash(password)

    @validates("email")
    def validate_email(self, key, email):
        return email.strip().casefold() if email else None

    def verify_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<Usuario {self.email}>"


class Cliente(db.Model):
    __tablename__ = "clientes"
    __table_args__ = (
        Index(
            "ix_clientes_empresa_deleted_fecha",
            "empresa_id",
            "deleted_at",
            "fecha_creacion",
        ),
        Index(
            "ix_clientes_empresa_estado_deleted_fecha",
            "empresa_id",
            "estado",
            "deleted_at",
            "fecha_creacion",
        ),
        Index("ix_clientes_deleted_fecha", "deleted_at", "fecha_creacion"),
    )
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=True)
    telefono = db.Column(db.String(50), nullable=True)
    estado = db.Column(db.String(50), nullable=False, default="prospecto")
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    fecha_creacion = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    seguimientos = db.relationship(
        "SeguimientoCliente",
        back_populates="cliente",
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"<Cliente {self.nombre}>"


class SeguimientoCliente(db.Model):
    __tablename__ = "seguimientos_cliente"
    __table_args__ = (
        Index(
            "ix_seguimientos_empresa_estado_vencimiento",
            "empresa_id",
            "estado",
            "fecha_vencimiento",
        ),
        Index(
            "ix_seguimientos_cliente_fecha",
            "cliente_id",
            "fecha_creacion",
        ),
        Index(
            "ix_seguimientos_responsable_estado_vencimiento",
            "responsable_id",
            "estado",
            "fecha_vencimiento",
        ),
    )
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        nullable=False,
    )
    cliente_id = db.Column(
        db.Integer,
        db.ForeignKey("clientes.id", ondelete="CASCADE"),
        nullable=False,
    )
    creado_por_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    responsable_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    tipo = db.Column(db.String(20), nullable=False)
    titulo = db.Column(db.String(200), nullable=False)
    descripcion = db.Column(db.Text, nullable=True)
    estado = db.Column(db.String(20), nullable=False, default="pendiente")
    fecha_vencimiento = db.Column(db.Date, nullable=True)
    fecha_creacion = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    completado_en = db.Column(db.DateTime(timezone=True), nullable=True)

    cliente = db.relationship("Cliente", back_populates="seguimientos")
    empresa = db.relationship("Empresa")
    creador = db.relationship("Usuario", foreign_keys=[creado_por_id])
    responsable = db.relationship("Usuario", foreign_keys=[responsable_id])
    usuarios_compartidos = db.relationship(
        "Usuario", secondary=seguimientos_compartidos, lazy="selectin"
    )


class ConfiguracionAutomatizacionEmpresa(db.Model):
    __tablename__ = "configuracion_automatizacion_empresa"
    __table_args__ = (
        CheckConstraint(
            "estrategia_asignacion IN ('menos_pendientes', 'rotacion')",
            name="ck_config_automatizacion_estrategia",
        ),
    )
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        primary_key=True,
    )
    estrategia_asignacion = db.Column(
        db.String(30), nullable=False, default="menos_pendientes"
    )
    ultimo_responsable_auto_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    actualizado_en = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class ConfiguracionSistema(db.Model):
    __tablename__ = "configuracion_sistema"
    id = db.Column(db.Integer, primary_key=True, default=1)
    politica_acceso_seguimientos = db.Column(
        db.String(40), nullable=False, default="administradores_responsables"
    )
    fondo_archivo = db.Column(db.String(80), nullable=True)
    fondo_tipo = db.Column(db.String(10), nullable=True)


class ConfiguracionAvisosEmpresa(db.Model):
    __tablename__ = "configuracion_avisos_empresa"
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        primary_key=True,
    )
    habilitado = db.Column(db.Boolean, nullable=False, default=False)
    actualizado_en = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class AvisoSistema(db.Model):
    __tablename__ = "avisos_sistema"
    __table_args__ = (
        CheckConstraint(
            "(audiencia = 'global' AND empresa_id IS NULL) "
            "OR (audiencia = 'empresa' AND empresa_id IS NOT NULL)",
            name="ck_avisos_sistema_audiencia_empresa",
        ),
        CheckConstraint(
            "duracion_segundos IN (0, 5, 10)",
            name="ck_avisos_sistema_duracion",
        ),
        Index(
            "ix_avisos_sistema_audiencia_empresa_activo",
            "audiencia",
            "empresa_id",
            "activo",
        ),
    )
    id = db.Column(db.Integer, primary_key=True)
    audiencia = db.Column(db.String(10), nullable=False)
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        nullable=True,
    )
    mensaje = db.Column(db.String(300), nullable=False)
    duracion_segundos = db.Column(db.Integer, nullable=False, default=10)
    activo = db.Column(db.Boolean, nullable=False, default=True)
    creado_por_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    fecha_creacion = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class PermisoSeccion(db.Model):
    __tablename__ = "permisos_seccion"
    __table_args__ = (
        UniqueConstraint(
            "nivel", "scope_id", "rol", "seccion", name="uq_permisos_seccion_scope"
        ),
        Index("ix_permisos_seccion_lookup", "nivel", "scope_id", "rol", "seccion"),
    )
    id = db.Column(db.Integer, primary_key=True)
    nivel = db.Column(db.String(20), nullable=False)
    scope_id = db.Column(db.Integer, nullable=False, default=0)
    rol = db.Column(db.String(20), nullable=False, default="")
    seccion = db.Column(db.String(40), nullable=False)
    puede_ver = db.Column(db.Boolean, nullable=True)
    puede_gestionar = db.Column(db.Boolean, nullable=True)


class Auditoria(db.Model):
    __tablename__ = "auditorias"
    __table_args__ = (
        Index("ix_auditorias_empresa_timestamp", "empresa_id", "timestamp"),
        Index("ix_auditorias_timestamp", "timestamp"),
    )
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True
    )
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=True)
    accion = db.Column(db.String(255), nullable=False)
    ip_address = db.Column(db.String(50), nullable=True)
    timestamp = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    def __repr__(self):
        return f"<Auditoria {self.accion} por Usuario {self.usuario_id}>"


class Cotizacion(db.Model):
    __tablename__ = "cotizaciones"
    __table_args__ = (
        UniqueConstraint("empresa_id", "numero", name="uq_cotizacion_numero"),
    )
    ESTADOS = ("borrador", "enviada", "aprobada", "rechazada")

    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        nullable=False,
    )
    cliente_id = db.Column(
        db.Integer,
        db.ForeignKey("clientes.id", ondelete="CASCADE"),
        nullable=False,
    )
    numero = db.Column(db.Integer, nullable=False)
    estado = db.Column(db.String(20), nullable=False, default="borrador")
    notas = db.Column(db.Text, nullable=True)
    fecha = db.Column(db.Date, nullable=False, default=date.today)

    cliente = db.relationship(
        "Cliente",
        backref=db.backref("cotizaciones", cascade="all, delete-orphan"),
    )
    empresa = db.relationship("Empresa")
    items = db.relationship("CotizacionItem", cascade="all, delete-orphan")

    @property
    def codigo(self):
        return f"COT-{self.numero:04d}"

    @property
    def subtotal(self):
        return sum((item.importe for item in self.items), Decimal("0"))

    @property
    def igv(self):
        return (self.subtotal * Decimal("0.18")).quantize(
            Decimal("0.01"), ROUND_HALF_UP
        )

    @property
    def total(self):
        return self.subtotal + self.igv


class CotizacionItem(db.Model):
    __tablename__ = "cotizacion_items"
    id = db.Column(db.Integer, primary_key=True)
    cotizacion_id = db.Column(
        db.Integer,
        db.ForeignKey("cotizaciones.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    descripcion = db.Column(db.String(250), nullable=False)
    cantidad = db.Column(db.Numeric(10, 2), nullable=False)
    precio = db.Column(db.Numeric(12, 2), nullable=False)

    @property
    def importe(self):
        return (self.cantidad * self.precio).quantize(Decimal("0.01"), ROUND_HALF_UP)


class Servicio(db.Model):
    __tablename__ = "servicios"
    __table_args__ = (
        db.UniqueConstraint("empresa_id", "nombre", name="uq_servicio_nombre"),
    )

    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        nullable=False,
    )
    nombre = db.Column(db.String(250), nullable=False)
    precio = db.Column(db.Numeric(12, 2), nullable=False)


class OrdenTrabajo(db.Model):
    __tablename__ = "ordenes_trabajo"
    ESTADOS = ("pendiente", "en proceso", "terminado", "cancelado")

    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(
        db.Integer,
        db.ForeignKey("empresas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cotizacion_id = db.Column(
        db.Integer,
        db.ForeignKey("cotizaciones.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    tecnico_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    fecha_programada = db.Column(db.Date, nullable=True)
    direccion = db.Column(db.String(250), nullable=True)
    estado = db.Column(db.String(20), nullable=False, default="pendiente")

    cotizacion = db.relationship(
        "Cotizacion",
        backref=db.backref("orden", uselist=False, cascade="all, delete-orphan"),
    )
    tecnico = db.relationship("Usuario")

    @property
    def codigo(self):
        return f"OT-{self.cotizacion.numero:04d}"
