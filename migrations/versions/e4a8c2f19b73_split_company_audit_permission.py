"""Split company audit access into its own permission section.

Revision ID: e4a8c2f19b73
Revises: d5e7a9c1b302
"""

import sqlalchemy as sa
from alembic import op

revision = "e4a8c2f19b73"
down_revision = "d5e7a9c1b302"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        sa.text(
            """
            INSERT INTO permisos_seccion (
                nivel, scope_id, rol, seccion, puede_ver, puede_gestionar
            )
            SELECT
                nivel,
                scope_id,
                rol,
                'auditoria',
                CASE
                    WHEN puede_gestionar IS TRUE THEN TRUE
                    ELSE puede_ver
                END,
                FALSE
            FROM permisos_seccion
            WHERE seccion = 'empresa'
              AND (puede_ver IS NOT NULL OR puede_gestionar IS NOT NULL)
            """
        )
    )


def downgrade():
    op.execute(sa.text("DELETE FROM permisos_seccion WHERE seccion = 'auditoria'"))
