"""ordenes de trabajo

Revision ID: c9e3a7b12d45
Revises: b8d2f6a01c34
"""

import sqlalchemy as sa
from alembic import op

revision = "c9e3a7b12d45"
down_revision = "b8d2f6a01c34"
branch_labels = None
depends_on = None


def upgrade():
    if "ordenes_trabajo" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "ordenes_trabajo",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.Integer(),
            sa.ForeignKey("empresas.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cotizacion_id",
            sa.Integer(),
            sa.ForeignKey("cotizaciones.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "tecnico_id",
            sa.Integer(),
            sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
        ),
        sa.Column("fecha_programada", sa.Date()),
        sa.Column("direccion", sa.String(250)),
        sa.Column("estado", sa.String(20), nullable=False),
    )
    op.create_index("ix_ordenes_trabajo_empresa_id", "ordenes_trabajo", ["empresa_id"])


def downgrade():
    op.drop_table("ordenes_trabajo")
