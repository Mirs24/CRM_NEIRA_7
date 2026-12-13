"""Add independent global and company announcement messages.

Revision ID: 91d4f7a2c6e8
Revises: f36a1c8b9d20
Create Date: 2026-11-01
"""

from alembic import op
import sqlalchemy as sa


revision = "91d4f7a2c6e8"
down_revision = "f36a1c8b9d20"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "configuracion_avisos_empresa",
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("habilitado", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["empresa_id"], ["empresas.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("empresa_id"),
    )
    op.create_table(
        "avisos_sistema",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("audiencia", sa.String(length=10), nullable=False),
        sa.Column("empresa_id", sa.Integer(), nullable=True),
        sa.Column("mensaje", sa.String(length=300), nullable=False),
        sa.Column("duracion_segundos", sa.Integer(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("creado_por_id", sa.Integer(), nullable=True),
        sa.Column("fecha_creacion", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "audiencia IN ('global', 'empresa')",
            name="ck_avisos_sistema_audiencia",
        ),
        sa.CheckConstraint(
            "(audiencia = 'global' AND empresa_id IS NULL) "
            "OR (audiencia = 'empresa' AND empresa_id IS NOT NULL)",
            name="ck_avisos_sistema_audiencia_empresa",
        ),
        sa.CheckConstraint(
            "duracion_segundos IN (5, 10)",
            name="ck_avisos_sistema_duracion",
        ),
        sa.ForeignKeyConstraint(
            ["creado_por_id"], ["usuarios.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["empresa_id"], ["empresas.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_avisos_sistema_audiencia_empresa_activo",
        "avisos_sistema",
        ["audiencia", "empresa_id", "activo"],
    )


def downgrade():
    op.drop_index(
        "ix_avisos_sistema_audiencia_empresa_activo",
        table_name="avisos_sistema",
    )
    op.drop_table("avisos_sistema")
    op.drop_table("configuracion_avisos_empresa")
