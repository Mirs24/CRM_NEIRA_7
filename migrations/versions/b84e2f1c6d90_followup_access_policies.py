"""Add global and tenant follow-up access policies.

Revision ID: b84e2f1c6d90
Revises: a17b3c9d5e2f
Create Date: 2026-10-04
"""

from alembic import op
import sqlalchemy as sa


revision = "b84e2f1c6d90"
down_revision = "a17b3c9d5e2f"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "empresas",
        sa.Column("politica_acceso_seguimientos", sa.String(length=40), nullable=True),
    )
    op.create_table(
        "configuracion_sistema",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "politica_acceso_seguimientos",
            sa.String(length=40),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "seguimientos_compartidos",
        sa.Column("seguimiento_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["seguimiento_id"],
            ["seguimientos_cliente.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("seguimiento_id", "usuario_id"),
    )
    op.create_index(
        "ix_seguimientos_compartidos_usuario",
        "seguimientos_compartidos",
        ["usuario_id", "seguimiento_id"],
    )


def downgrade():
    op.drop_index(
        "ix_seguimientos_compartidos_usuario",
        table_name="seguimientos_compartidos",
    )
    op.drop_table("seguimientos_compartidos")
    op.drop_table("configuracion_sistema")
    op.drop_column("empresas", "politica_acceso_seguimientos")
