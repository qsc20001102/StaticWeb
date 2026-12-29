from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("ALTER TABLE content_entries ADD COLUMN source_name TEXT")
    op.execute(
        "ALTER TABLE content_entries ADD COLUMN category TEXT NOT NULL DEFAULT ''"
    )
    op.execute("ALTER TABLE content_entries ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
    op.execute("""CREATE TABLE article_files(
      entry_id TEXT REFERENCES content_entries(entry_id) ON DELETE CASCADE,
      filename TEXT NOT NULL COLLATE NOCASE,
      asset_id TEXT UNIQUE NOT NULL REFERENCES assets(asset_id),
      PRIMARY KEY(entry_id,filename))""")
