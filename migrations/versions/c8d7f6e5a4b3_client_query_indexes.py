"""Add tenant, status, date, and substring-search indexes.

Revision ID: c8d7f6e5a4b3
Revises: dffd009536d1
Create Date: 2026-10-04
"""

from alembic import op


revision = "c8d7f6e5a4b3"
down_revision = "dffd009536d1"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_index("ix_clientes_empresa_id", table_name="clientes")
    op.drop_index("ix_usuarios_empresa_id", table_name="usuarios")
    op.drop_index("ix_auditorias_empresa_id", table_name="auditorias")
    op.create_index(
        "ix_clientes_empresa_deleted_fecha",
        "clientes",
        ["empresa_id", "deleted_at", "fecha_creacion"],
    )
    op.create_index(
        "ix_clientes_empresa_estado_deleted_fecha",
        "clientes",
        ["empresa_id", "estado", "deleted_at", "fecha_creacion"],
    )
    op.create_index(
        "ix_clientes_deleted_fecha",
        "clientes",
        ["deleted_at", "fecha_creacion"],
    )
    op.create_index(
        "ix_usuarios_empresa_fecha",
        "usuarios",
        ["empresa_id", "fecha_creacion"],
    )
    op.create_index("ix_usuarios_fecha", "usuarios", ["fecha_creacion"])
    op.create_index(
        "ix_auditorias_empresa_timestamp",
        "auditorias",
        ["empresa_id", "timestamp"],
    )
    op.create_index("ix_auditorias_timestamp", "auditorias", ["timestamp"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        for table, column in (
            ("clientes", "nombre"),
            ("clientes", "email"),
            ("clientes", "telefono"),
            ("empresas", "nombre"),
        ):
            op.create_index(
                f"ix_{table}_{column}_trgm",
                table,
                [column],
                postgresql_using="gin",
                postgresql_ops={column: "gin_trgm_ops"},
            )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table, column in (
            ("clientes", "nombre"),
            ("clientes", "email"),
            ("clientes", "telefono"),
            ("empresas", "nombre"),
        ):
            op.drop_index(f"ix_{table}_{column}_trgm", table_name=table)

    op.drop_index("ix_clientes_deleted_fecha", table_name="clientes")
    op.drop_index(
        "ix_clientes_empresa_estado_deleted_fecha", table_name="clientes"
    )
    op.drop_index("ix_clientes_empresa_deleted_fecha", table_name="clientes")
    op.drop_index("ix_auditorias_timestamp", table_name="auditorias")
    op.drop_index(
        "ix_auditorias_empresa_timestamp", table_name="auditorias"
    )
    op.drop_index("ix_usuarios_fecha", table_name="usuarios")
    op.drop_index("ix_usuarios_empresa_fecha", table_name="usuarios")
    op.create_index("ix_clientes_empresa_id", "clientes", ["empresa_id"])
    op.create_index("ix_usuarios_empresa_id", "usuarios", ["empresa_id"])
    op.create_index("ix_auditorias_empresa_id", "auditorias", ["empresa_id"])
