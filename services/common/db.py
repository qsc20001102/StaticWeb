import hashlib
import json
import os
import secrets
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool

hasher = PasswordHasher()


def uid():
    return "n" + uuid4().hex


def now():
    return datetime.now(UTC).isoformat()


def dump(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


class Error(Exception):
    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status = status
        self.body = {
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": uid(),
            }
        }


class Transaction:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, q, *args):
        return self.conn.exec_driver_sql(q, args)

    def rows(self, q, *args):
        return [dict(r) for r in self.execute(q, *args).mappings()]

    def one(self, q, *args, required=True):
        r = self.execute(q, *args).mappings().first()
        if r:
            return dict(r)
        if required:
            raise Error(404, "NOT_FOUND", "记录不存在")

    def insert(self, table, **fields):
        self.execute(
            f"INSERT INTO {table} ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
            *fields.values(),
        )

    def update(self, table, where, *args, **fields):
        self.execute(
            f"UPDATE {table} SET "
            + ",".join(k + "=?" for k in fields)
            + " WHERE "
            + where,
            *fields.values(),
            *args,
        )

    def site(self, expected=None):
        s = self.one("SELECT title,site_revision,current FROM site_state WHERE id=1")
        if expected is not None and expected != s["site_revision"]:
            raise Error(
                409,
                "REVISION_CONFLICT",
                "全站修订已变化，请刷新核对",
                actual_site_revision=s["site_revision"],
            )
        return s

    def bump(self):
        self.execute("UPDATE site_state SET site_revision=site_revision+1")
        return self.site()["site_revision"]

    def pages(self):
        return self.rows(
            "SELECT p.*,d.revision_no,CASE WHEN is_home THEN '/' ELSE '/'||slug||'/' END AS route FROM pages p JOIN page_documents d USING(page_id) ORDER BY is_home DESC,slug"
        )

    def page(self, pid):
        r = self.one("SELECT * FROM page_documents WHERE page_id=?", pid)
        r["document"] = json.loads(r["document"])
        r["site_revision"] = self.site()["site_revision"]
        return r

    def assets(self, include_files=False):
        query = "SELECT * FROM assets WHERE deleted_at IS NULL"
        if not include_files:
            query += " AND NOT EXISTS (SELECT 1 FROM article_files f WHERE f.asset_id=assets.asset_id)"
        return self.rows(query + " ORDER BY asset_id")

    def save(self, pid, doc, rev):
        value = dump(doc)
        if rev == 1:
            self.insert("page_documents", page_id=pid, revision_no=1, document=value)
        else:
            self.update(
                "page_documents",
                "page_id=? AND revision_no=?",
                pid,
                rev - 1,
                revision_no=rev,
                document=value,
            )
        self.insert(
            "page_revisions",
            page_id=pid,
            document=value,
            revision_no=rev,
            created_at=now(),
        )
        self.bump()
        return self.page(pid)


class Repo:
    def __init__(self, root=None):
        self.root = Path(root or os.getenv("DATA_DIR", "data")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.media = self.root / "media"
        self.media.mkdir(exist_ok=True)
        self.limit = int(os.getenv("MAX_UPLOAD_MB", "50")) * 1024**2
        self.engine = create_engine(
            "sqlite:///" + str(self.root / "site.sqlite"),
            poolclass=NullPool,
            hide_parameters=True,
        )

        @event.listens_for(self.engine, "connect")
        def pragmas(c, _):
            c.execute("PRAGMA busy_timeout=500")
            c.execute("PRAGMA foreign_keys=ON")

    @contextmanager
    def tx(self, write=False):
        with self.engine.connect() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield Transaction(c)
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def setup(self, user, password=None):
        cfg = Config()
        cfg.set_main_option(
            "script_location", str(Path(__file__).parent / "migrations")
        )
        with self.engine.begin() as c:
            c.exec_driver_sql("PRAGMA journal_mode=WAL")
            cfg.attributes["connection"] = c
            command.upgrade(cfg, "head")
        with self.tx() as t:
            if t.one("SELECT id FROM admin_users", required=False):
                return
        if password is None:
            path = Path(os.getenv("ADMIN_PASSWORD_FILE", "secrets/admin_password.txt"))
            if not path.is_file():
                raise RuntimeError("首次启动请提供 ADMIN_PASSWORD_FILE 密码文件")
            password = path.read_text(encoding="utf8").rstrip("\r\n")
        if len(password) < 12 or not user.strip():
            raise ValueError("请提供用户名与至少 12 位初始密码")
        digest = hasher.hash(password)
        with self.tx(True) as t:
            if not t.one("SELECT id FROM admin_users", required=False):
                t.insert("admin_users", id=uid(), username=user, password_hash=digest)

    def session(self, old, user=None):
        sid = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        with self.tx(True) as t:
            t.execute(
                "DELETE FROM admin_sessions WHERE token_hash=? OR expires<?",
                old,
                time.time(),
            )
            t.insert(
                "admin_sessions",
                token_hash=sha(sid),
                csrf=csrf,
                user_id=user,
                expires=time.time() + (43200 if user else 900),
            )
        return sid, csrf


if __name__ == "__main__":
    Repo().setup(os.getenv("ADMIN_USERNAME", "admin"))
