import json
import os
from pathlib import Path

from services.common.db import Repo
from services.worker.backup import restore
from services.worker.run import Worker


def check(folder, dest):
    w = restore(folder, dest)
    with w.repo.tx() as t:
        assert t.one("SELECT version_num FROM alembic_version")["version_num"] == "006"
        p = t.page("legacy")
        assert p["document"]["schema_version"] == 1
        b = t.one("SELECT * FROM build_jobs")
        assert b["status"] == "succeeded"
        manifest = json.loads(b["manifest"])
    assert manifest["schema_version"] == 1
    assert (w.repo.root / "builds" / b["build_id"] / "dist/index.html").exists()
    return w


def test_upgrade(tmp_path, monkeypatch):
    import secrets

    from services.api.builds import freeze
    from services.common.validate import read
    from services.worker.backup import backup

    monkeypatch.delenv("RELEASE_DIR", raising=False)
    if path := os.getenv("STATICWEB_LEGACY_BACKUP"):
        import sqlite3
        from contextlib import closing

        with closing(
            sqlite3.connect(
                (Path(path) / "site.sqlite").as_uri() + "?mode=ro&immutable=1", uri=True
            )
        ) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
                "001",
            )
        check(Path(path), tmp_path / "upgrade")
    repo = Repo(tmp_path / "before")
    repo.setup("owner", secrets.token_urlsafe(20))
    w = Worker(repo)
    w.recover()
    with repo.tx(True) as t:
        t.insert("pages", page_id="legacy", name="旧页", slug="home", is_home=1)
        t.save("legacy", read("fixtures/about.v1.json"), 1)
        freeze(t, t.site()["site_revision"])
    w.step()
    backup(w, tmp_path / "copy")
    check(tmp_path / "copy", tmp_path / "after")


if __name__ == "__main__":
    import sys
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        w = check(Path(sys.argv[1]), Path(temp) / "new")
        print("001 -> 006, v1 document and CLI artifact verified")
