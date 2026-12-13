"""Configure automatic follow-up responsibility by company.

Revision ID: d5e7a9c1b302
Revises: c3f8a1d6b209
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "d5e7a9c1b302"
down_revision = "c3f8a1d6b209"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("configuracion_automatizacion_empresa"):
        op.create_table(
            "configuracion_automatizacion_empresa",
            sa.Column("empresa_id", sa.Integer(), nullable=False),
            sa.Column(
                "estrategia_asignacion",
                sa.String(length=30),
                nullable=False,
                server_default="menos_pendientes",
            ),
            sa.Column("ultimo_responsable_auto_id", sa.Integer(), nullable=True),
            sa.Column(
                "actualizado_en",
                sa.DateTime(timezone=True),
                nullable=True,
            ),
            sa.CheckConstraint(
                "estrategia_asignacion IN ('menos_pendientes', 'rotacion')",
                name="ck_config_automatizacion_estrategia",
            ),
            sa.ForeignKeyConstraint(
                ["empresa_id"], ["empresas.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["ultimo_responsable_auto_id"], ["usuarios.id"], ondelete="SET NULL"
            ),
            sa.PrimaryKeyConstraint("empresa_id"),
        )


def downgrade():
    if inspect(op.get_bind()).has_table("configuracion_automatizacion_empresa"):
        op.drop_table("configuracion_automatizacion_empresa")
