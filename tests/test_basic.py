import importlib.util
import os
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from app import (
    _ensure_development_company_policy_column,
    _validate_runtime_dependencies,
    create_app,
)


def test_app_creates_and_loads():
    os.environ["FLASK_ENV"] = "development"
    os.environ["SECRET_KEY"] = "test-secret-key-1234567890"
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    app = create_app()

    assert app is not None
    assert app.config["DEBUG"] is True
    assert app.config["SECRET_KEY"] == "test-secret-key-1234567890"


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["status"] == "ok"


def test_production_requires_shared_redis():
    with pytest.raises(ValueError, match="REDIS_URL"):
        _validate_runtime_dependencies("production", None)
    _validate_runtime_dependencies("development", None)


def test_existing_development_database_adds_company_policy_column_safely():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE empresas (id INTEGER PRIMARY KEY, nombre VARCHAR(150))"
        )
        connection.exec_driver_sql(
            "INSERT INTO empresas (id, nombre) VALUES (1, 'Empresa existente')"
        )

    _ensure_development_company_policy_column(engine)

    columns = {column["name"] for column in inspect(engine).get_columns("empresas")}
    assert "politica_acceso_seguimientos" in columns
    with engine.connect() as connection:
        company = connection.exec_driver_sql(
            "SELECT nombre, politica_acceso_seguimientos FROM empresas WHERE id = 1"
        ).one()
    assert company == ("Empresa existente", None)
    engine.dispose()


def test_query_index_migration_supports_sqlite_upgrade_and_downgrade():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "c8d7f6e5a4b3_client_query_indexes.py"
    )
    spec = importlib.util.spec_from_file_location(
        "client_query_indexes", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE clientes (id INTEGER PRIMARY KEY, empresa_id INTEGER, "
            "estado VARCHAR(50), deleted_at DATETIME, fecha_creacion DATETIME, "
            "nombre VARCHAR(150), email VARCHAR(150), telefono VARCHAR(50))"
        )
        connection.exec_driver_sql(
            "CREATE TABLE usuarios (id INTEGER PRIMARY KEY, empresa_id INTEGER, "
            "fecha_creacion DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE auditorias (id INTEGER PRIMARY KEY, empresa_id INTEGER, "
            "timestamp DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX ix_clientes_empresa_id ON clientes (empresa_id)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX ix_usuarios_empresa_id ON usuarios (empresa_id)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX ix_auditorias_empresa_id ON auditorias (empresa_id)"
        )
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

        cliente_indexes = {
            index["name"] for index in inspect(connection).get_indexes("clientes")
        }
        assert "ix_clientes_empresa_estado_deleted_fecha" in cliente_indexes
        assert "ix_clientes_deleted_fecha" in cliente_indexes
        usuario_indexes = {
            index["name"] for index in inspect(connection).get_indexes("usuarios")
        }
        assert "ix_usuarios_empresa_fecha" in usuario_indexes
        auditoria_indexes = {
            index["name"] for index in inspect(connection).get_indexes("auditorias")
        }
        assert "ix_auditorias_empresa_timestamp" in auditoria_indexes

        with Operations.context(context):
            migration.downgrade()

        cliente_indexes = {
            index["name"] for index in inspect(connection).get_indexes("clientes")
        }
        assert cliente_indexes == {"ix_clientes_empresa_id"}

    engine.dispose()


def test_customer_followup_migration_supports_sqlite_upgrade_and_downgrade():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "a17b3c9d5e2f_add_customer_followups.py"
    )
    spec = importlib.util.spec_from_file_location("customer_followups", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE empresas (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE clientes (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

        followup_table = inspect(connection).get_columns("seguimientos_cliente")
        assert {column["name"] for column in followup_table} >= {
            "empresa_id",
            "cliente_id",
            "responsable_id",
            "fecha_vencimiento",
            "estado",
        }
        index_names = {
            index["name"]
            for index in inspect(connection).get_indexes("seguimientos_cliente")
        }
        assert "ix_seguimientos_empresa_estado_vencimiento" in index_names

        with Operations.context(context):
            migration.downgrade()
        assert "seguimientos_cliente" not in inspect(connection).get_table_names()

    engine.dispose()


def test_followup_access_policy_migration_supports_sqlite_upgrade_and_downgrade():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "b84e2f1c6d90_followup_access_policies.py"
    )
    spec = importlib.util.spec_from_file_location(
        "followup_access_policies", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE empresas (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE seguimientos_cliente (id INTEGER PRIMARY KEY)"
        )
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

        empresa_columns = {
            column["name"] for column in inspect(connection).get_columns("empresas")
        }
        assert "politica_acceso_seguimientos" in empresa_columns
        assert "configuracion_sistema" in inspect(connection).get_table_names()
        assert "seguimientos_compartidos" in inspect(connection).get_table_names()

        with Operations.context(context):
            migration.downgrade()
        empresa_columns = {
            column["name"] for column in inspect(connection).get_columns("empresas")
        }
        assert "politica_acceso_seguimientos" not in empresa_columns
        assert "configuracion_sistema" not in inspect(connection).get_table_names()

    engine.dispose()


def test_followup_sharing_migration_supports_sqlite_upgrade_and_downgrade():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "b84e2f1c6d90_followup_access_policies.py"
    )
    spec = importlib.util.spec_from_file_location("followup_sharing", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE empresas (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE seguimientos_cliente (id INTEGER PRIMARY KEY)"
        )
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        assert "seguimientos_compartidos" in inspect(connection).get_table_names()
        assert {
            column["name"] for column in inspect(connection).get_columns("empresas")
        } >= {"id", "politica_acceso_seguimientos"}

        with Operations.context(context):
            migration.downgrade()
        assert "seguimientos_compartidos" not in inspect(connection).get_table_names()

    engine.dispose()


def test_section_permission_matrix_migration_supports_sqlite_upgrade_and_downgrade():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "e91c4b7a2d60_section_permission_matrix.py"
    )
    spec = importlib.util.spec_from_file_location(
        "section_permission_matrix", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        assert "permisos_seccion" in inspect(connection).get_table_names()
        column_names = {
            column["name"]
            for column in inspect(connection).get_columns("permisos_seccion")
        }
        assert {
            "nivel",
            "scope_id",
            "rol",
            "seccion",
            "puede_ver",
            "puede_gestionar",
        } <= column_names

        with Operations.context(context):
            migration.downgrade()
        assert "permisos_seccion" not in inspect(connection).get_table_names()

    engine.dispose()


def test_section_permission_migration_supports_sqlite_upgrade_and_downgrade():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "e91c4b7a2d60_section_permission_matrix.py"
    )
    spec = importlib.util.spec_from_file_location("section_permissions", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        assert "permisos_seccion" in inspect(connection).get_table_names()
        assert "ix_permisos_seccion_lookup" in {
            index["name"]
            for index in inspect(connection).get_indexes("permisos_seccion")
        }
        with Operations.context(context):
            migration.downgrade()
        assert "permisos_seccion" not in inspect(connection).get_table_names()
    engine.dispose()


def test_audit_permission_migration_preserves_existing_company_access():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "e4a8c2f19b73_split_company_audit_permission.py"
    )
    spec = importlib.util.spec_from_file_location("split_company_audit", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TABLE permisos_seccion (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nivel VARCHAR(20) NOT NULL,
                scope_id INTEGER NOT NULL,
                rol VARCHAR(20) NOT NULL,
                seccion VARCHAR(40) NOT NULL,
                puede_ver BOOLEAN,
                puede_gestionar BOOLEAN
            )
            """
        )
        connection.exec_driver_sql(
            """
            INSERT INTO permisos_seccion
                (nivel, scope_id, rol, seccion, puede_ver, puede_gestionar)
            VALUES
                ('global', 0, 'admin', 'empresa', 0, 0),
                ('empresa', 1, 'admin', 'empresa', 1, 1),
                ('usuario', 2, '', 'empresa', NULL, 1)
            """
        )
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

        audit_permissions = connection.exec_driver_sql(
            """
            SELECT nivel, scope_id, puede_ver, puede_gestionar
            FROM permisos_seccion
            WHERE seccion = 'auditoria'
            ORDER BY nivel
            """
        ).all()
        assert audit_permissions == [
            ("empresa", 1, True, False),
            ("global", 0, False, False),
            ("usuario", 2, True, False),
        ]

        with Operations.context(context):
            migration.downgrade()
        assert (
            connection.exec_driver_sql(
                "SELECT COUNT(*) FROM permisos_seccion WHERE seccion = 'auditoria'"
            ).scalar_one()
            == 0
        )

    engine.dispose()
