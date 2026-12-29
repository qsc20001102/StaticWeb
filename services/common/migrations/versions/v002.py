from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute(
        "CREATE TABLE site_layouts(layout_id TEXT PRIMARY KEY,name TEXT,kind TEXT,document TEXT,UNIQUE(kind,name))"
    )
    op.execute("CREATE TABLE site_settings(name TEXT PRIMARY KEY,value TEXT)")
    op.execute("ALTER TABLE pages ADD COLUMN seo TEXT NOT NULL DEFAULT ''")
    op.execute(
        "CREATE TABLE content_collections(slug TEXT PRIMARY KEY,title TEXT,fields TEXT,template TEXT)"
    )
    op.execute("INSERT INTO content_collections VALUES('articles','文章','[]',NULL)")
    op.execute(
        "CREATE TABLE content_entries(entry_id TEXT PRIMARY KEY,collection TEXT REFERENCES content_collections(slug),title TEXT,slug TEXT,summary TEXT,body TEXT,cover TEXT REFERENCES assets(asset_id),status TEXT,published_at TEXT,fields TEXT,UNIQUE(collection,slug))"
    )
    op.execute("CREATE TABLE garbage(path TEXT PRIMARY KEY,marked REAL)")
