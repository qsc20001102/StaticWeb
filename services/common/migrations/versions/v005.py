from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute(
        "ALTER TABLE content_entries ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0"
    )
    op.execute(
        "ALTER TABLE content_entries ADD COLUMN manual_date INTEGER NOT NULL DEFAULT 0"
    )
