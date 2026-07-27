from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class Empresa(db.Model):
    __tablename__ = "empresas"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), unique=True, nullable=False)
    plan = db.Column(db.String(50), nullable=False, default="free")
    limite_clientes = db.Column(db.Integer, nullable=False, default=5)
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
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(50), nullable=False, default="usuario")
    empresa_id = db.Column(
        db.Integer, db.ForeignKey("empresas.id"), nullable=True, index=True
    )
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
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=True)
    telefono = db.Column(db.String(50), nullable=True)
    estado = db.Column(db.String(50), nullable=False, default="prospecto")
    empresa_id = db.Column(
        db.Integer, db.ForeignKey("empresas.id"), nullable=False, index=True
    )
    deleted_at = db.Column(db.DateTime, nullable=True)
    fecha_creacion = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    def __repr__(self):
        return f"<Cliente {self.nombre}>"


class Auditoria(db.Model):
    __tablename__ = "auditorias"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True
    )
    empresa_id = db.Column(
        db.Integer, db.ForeignKey("empresas.id"), nullable=True, index=True
    )
    accion = db.Column(db.String(255), nullable=False)
    ip_address = db.Column(db.String(50), nullable=True)
    timestamp = db.Column(
        db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    def __repr__(self):
        return f"<Auditoria {self.accion} por Usuario {self.usuario_id}>"
