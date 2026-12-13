"""Allow permanent system announcements.

Revision ID: c3f8a1d6b209
Revises: 91d4f7a2c6e8
"""

from alembic import op


revision = "c3f8a1d6b209"
down_revision = "91d4f7a2c6e8"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("avisos_sistema") as batch_op:
        batch_op.drop_constraint("ck_avisos_sistema_duracion", type_="check")
        batch_op.create_check_constraint(
            "ck_avisos_sistema_duracion", "duracion_segundos IN (0, 5, 10)"
        )


def downgrade():
    with op.batch_alter_table("avisos_sistema") as batch_op:
        batch_op.drop_constraint("ck_avisos_sistema_duracion", type_="check")
        batch_op.create_check_constraint(
            "ck_avisos_sistema_duracion", "duracion_segundos IN (5, 10)"
        )
