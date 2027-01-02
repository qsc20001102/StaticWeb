from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute(
        "ALTER TABLE content_entries ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
    )
