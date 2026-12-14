"""cotizaciones

Revision ID: a7c1e5f90b12
Revises: e4a8c2f19b73
"""

import sqlalchemy as sa
from alembic import op

revision = "a7c1e5f90b12"
down_revision = "e4a8c2f19b73"
branch_labels = None
depends_on = None


def upgrade():
    existentes = sa.inspect(op.get_bind()).get_table_names()
    if "cotizaciones" not in existentes:
        op.create_table(
            "cotizaciones",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "empresa_id",
                sa.Integer(),
                sa.ForeignKey("empresas.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "cliente_id",
                sa.Integer(),
                sa.ForeignKey("clientes.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("numero", sa.Integer(), nullable=False),
            sa.Column("estado", sa.String(20), nullable=False),
            sa.Column("notas", sa.Text()),
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.UniqueConstraint("empresa_id", "numero", name="uq_cotizacion_numero"),
        )
    if "cotizacion_items" not in existentes:
        op.create_table(
            "cotizacion_items",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "cotizacion_id",
                sa.Integer(),
                sa.ForeignKey("cotizaciones.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("descripcion", sa.String(250), nullable=False),
            sa.Column("cantidad", sa.Numeric(10, 2), nullable=False),
            sa.Column("precio", sa.Numeric(12, 2), nullable=False),
        )
        op.create_index(
            "ix_cotizacion_items_cotizacion_id",
            "cotizacion_items",
            ["cotizacion_id"],
        )


def downgrade():
    op.drop_table("cotizacion_items")
    op.drop_table("cotizaciones")
