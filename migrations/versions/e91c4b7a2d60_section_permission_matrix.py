"""Add role and user section permission overrides.

Revision ID: e91c4b7a2d60
Revises: b84e2f1c6d90
Create Date: 2026-10-04
"""

from alembic import op
import sqlalchemy as sa


revision = "e91c4b7a2d60"
down_revision = "b84e2f1c6d90"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "permisos_seccion",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nivel", sa.String(length=20), nullable=False),
        sa.Column("scope_id", sa.Integer(), nullable=False),
        sa.Column("rol", sa.String(length=20), nullable=False),
        sa.Column("seccion", sa.String(length=40), nullable=False),
        sa.Column("puede_ver", sa.Boolean(), nullable=True),
        sa.Column("puede_gestionar", sa.Boolean(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "nivel", "scope_id", "rol", "seccion", name="uq_permisos_seccion_scope"
        ),
    )
    op.create_index(
        "ix_permisos_seccion_lookup",
        "permisos_seccion",
        ["nivel", "scope_id", "rol", "seccion"],
    )


def downgrade():
    op.drop_index("ix_permisos_seccion_lookup", table_name="permisos_seccion")
    op.drop_table("permisos_seccion")
