from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute(
        "CREATE TABLE terms(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,name TEXT NOT NULL, UNIQUE(kind,name))"
    )
    op.execute("""INSERT OR IGNORE INTO terms(kind,name)
    SELECT 'category', category FROM content_entries WHERE collection='articles' AND category<>''
    UNION SELECT 'tag', j.value FROM content_entries e,json_each(e.tags) j WHERE collection='articles'""")
    for table in ("operations", "releases"):
        for field in ("version", "notes"):
            op.execute(
                f"ALTER TABLE {table} ADD COLUMN {field} TEXT NOT NULL DEFAULT ''"
            )
