"""catalogo de servicios

Revision ID: b8d2f6a01c34
Revises: a7c1e5f90b12
"""

import sqlalchemy as sa
from alembic import op

revision = "b8d2f6a01c34"
down_revision = "a7c1e5f90b12"
branch_labels = None
depends_on = None


def upgrade():
    if "servicios" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "servicios",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.Integer(),
            sa.ForeignKey("empresas.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nombre", sa.String(250), nullable=False),
        sa.Column("precio", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("empresa_id", "nombre", name="uq_servicio_nombre"),
    )


def downgrade():
    op.drop_table("servicios")
