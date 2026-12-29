from alembic import op

revision = "001"
down_revision = None


def upgrade():
    for ddl in """
CREATE TABLE admin_users (id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL);
CREATE TABLE admin_sessions (token_hash TEXT PRIMARY KEY,user_id TEXT REFERENCES admin_users(id),csrf TEXT NOT NULL,expires REAL NOT NULL);
CREATE TABLE site_state (id INTEGER PRIMARY KEY CHECK(id=1),title TEXT NOT NULL,site_revision INTEGER NOT NULL,current TEXT);
INSERT INTO site_state VALUES (1,'我的站点',1,NULL);
CREATE TABLE pages (page_id TEXT PRIMARY KEY,name TEXT NOT NULL,slug TEXT UNIQUE NOT NULL,is_home INTEGER NOT NULL CHECK(is_home IN (0,1)));
CREATE UNIQUE INDEX home ON pages(is_home) WHERE is_home=1;
CREATE TABLE page_documents (page_id TEXT PRIMARY KEY REFERENCES pages ON DELETE CASCADE,document TEXT NOT NULL,revision_no INTEGER NOT NULL);
CREATE TABLE page_revisions (page_id TEXT NOT NULL,document TEXT NOT NULL,revision_no INTEGER NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(page_id,revision_no));
CREATE TABLE assets (asset_id TEXT PRIMARY KEY,sha256 TEXT NOT NULL,mime_type TEXT NOT NULL,bytes INTEGER,width INTEGER,height INTEGER,alt TEXT,deleted_at TEXT);
CREATE TABLE idempotency_keys (user_id TEXT,method TEXT,path TEXT,key TEXT,request_hash TEXT,response TEXT,PRIMARY KEY(user_id,method,path,key));
CREATE TABLE build_snapshots (snapshot_id TEXT PRIMARY KEY,site_revision INTEGER,payload TEXT,payload_hash TEXT,renderer_version TEXT,created_at TEXT);
CREATE TABLE snapshot_assets (snapshot_id TEXT REFERENCES build_snapshots,asset_id TEXT REFERENCES assets,sha256 TEXT NOT NULL,PRIMARY KEY(snapshot_id,asset_id));
CREATE TABLE build_jobs (build_id TEXT PRIMARY KEY,snapshot_id TEXT REFERENCES build_snapshots,site_revision INTEGER,status TEXT,phase TEXT,error TEXT,manifest_hash TEXT,manifest TEXT,preview_url TEXT,created_at TEXT,heartbeat REAL,finished_at TEXT);
CREATE INDEX jobs ON build_jobs(status,created_at,build_id);
CREATE TABLE releases (release_id TEXT PRIMARY KEY,build_id TEXT UNIQUE REFERENCES build_jobs,manifest TEXT,manifest_hash TEXT,site_revision INTEGER,published_at TEXT);
CREATE TABLE operations (operation_id TEXT PRIMARY KEY,kind TEXT,actor TEXT,build_id TEXT,target_id TEXT,expected_current TEXT,status TEXT,phase TEXT,error TEXT,created_at TEXT,heartbeat REAL,finished_at TEXT,download_url TEXT,expires_at TEXT);
CREATE INDEX ops ON operations(status,created_at,operation_id);
CREATE TABLE audit (operation_id TEXT PRIMARY KEY,actor TEXT,previous TEXT,target TEXT,created_at TEXT);
CREATE TABLE exports (operation_id TEXT PRIMARY KEY,release_id TEXT,sha256 TEXT,expires REAL);
CREATE TABLE health (id INTEGER PRIMARY KEY,heartbeat REAL,problem TEXT,public_bytes INTEGER);
INSERT INTO health VALUES (1,0,NULL,0)
""".strip().split(";"):
        op.execute(ddl.strip())
