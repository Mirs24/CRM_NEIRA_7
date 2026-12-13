"""Add tenant-scoped customer follow-ups.

Revision ID: a17b3c9d5e2f
Revises: c8d7f6e5a4b3
Create Date: 2026-10-04
"""

from alembic import op
import sqlalchemy as sa


revision = "a17b3c9d5e2f"
down_revision = "c8d7f6e5a4b3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "seguimientos_cliente",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("creado_por_id", sa.Integer(), nullable=True),
        sa.Column("responsable_id", sa.Integer(), nullable=True),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("titulo", sa.String(length=200), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("fecha_vencimiento", sa.Date(), nullable=True),
        sa.Column("fecha_creacion", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completado_en", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["cliente_id"], ["clientes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["creado_por_id"], ["usuarios.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["empresa_id"], ["empresas.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["responsable_id"], ["usuarios.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_seguimientos_empresa_estado_vencimiento",
        "seguimientos_cliente",
        ["empresa_id", "estado", "fecha_vencimiento"],
    )
    op.create_index(
        "ix_seguimientos_cliente_fecha",
        "seguimientos_cliente",
        ["cliente_id", "fecha_creacion"],
    )
    op.create_index(
        "ix_seguimientos_responsable_estado_vencimiento",
        "seguimientos_cliente",
        ["responsable_id", "estado", "fecha_vencimiento"],
    )


def downgrade():
    op.drop_index(
        "ix_seguimientos_responsable_estado_vencimiento",
        table_name="seguimientos_cliente",
    )
    op.drop_index(
        "ix_seguimientos_cliente_fecha", table_name="seguimientos_cliente"
    )
    op.drop_index(
        "ix_seguimientos_empresa_estado_vencimiento",
        table_name="seguimientos_cliente",
    )
    op.drop_table("seguimientos_cliente")
