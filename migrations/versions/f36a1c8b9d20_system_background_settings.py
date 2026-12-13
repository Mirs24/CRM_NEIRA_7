"""Add persistent system background settings.

Revision ID: f36a1c8b9d20
Revises: e91c4b7a2d60
Create Date: 2026-11-01
"""

from alembic import op
import sqlalchemy as sa


revision = "f36a1c8b9d20"
down_revision = "e91c4b7a2d60"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "configuracion_sistema",
        sa.Column("fondo_archivo", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "configuracion_sistema",
        sa.Column("fondo_tipo", sa.String(length=10), nullable=True),
    )


def downgrade():
    op.drop_column("configuracion_sistema", "fondo_tipo")
    op.drop_column("configuracion_sistema", "fondo_archivo")
