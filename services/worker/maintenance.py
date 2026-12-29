import json
import os
import re
import shutil
import time
from datetime import UTC, datetime

from filelock import FileLock

from services.common.db import sha


def prune_history(w, clock, current):
    limit = int(os.getenv("RELEASE_RETENTION", "10"))
    if limit < 1:
        raise ValueError("至少保留一个历史版本")
    pinned = set(filter(None, os.getenv("PINNED_RELEASES", "").split(",")))
    with w.repo.tx() as t:
        history = t.rows(
            "SELECT release_id FROM releases WHERE published_at IS NOT NULL AND release_id<>? ORDER BY published_at DESC,release_id DESC",
            current,
        )
    for row in history[limit:]:
        rid = row["release_id"]
        if rid in pinned:
            continue
        if not re.fullmatch("release-[a-z0-9]+", rid) or (w.public / rid).is_symlink():
            raise ValueError("历史版本目录异常")
        w.inspect(rid)
        # Compare again under the same writer lock used to queue exports and rollbacks.
        with w.repo.tx(True) as t:
            if t.site()["current"] != current or w.current() != current:
                raise ValueError("清理期间指针发生变化")
            if t.one(
                "SELECT operation_id FROM operations WHERE status IN ('running','queued','needs_review')",
                required=False,
            ):
                return
            if t.one(
                "SELECT operation_id FROM exports WHERE release_id=? AND expires>?",
                rid,
                clock,
                required=False,
            ):
                continue
            t.execute("DELETE FROM releases WHERE release_id=?", rid)
        shutil.rmtree(w.public / rid)


def maintain(w, clock):
    with FileLock(str(w.repo.root / "maintenance.lock"), timeout=5):
        current = w.current()
        with w.repo.tx() as t:
            if (
                t.one("SELECT problem FROM health")["problem"]
                or t.site()["current"] != current
            ):
                raise ValueError("线上状态异常，不执行清理")

            marks = {x["path"]: x["marked"] for x in t.rows("SELECT * FROM garbage")}
            if t.one(
                "SELECT operation_id FROM operations WHERE status IN ('running','needs_review')",
                required=False,
            ):
                return
        if current:
            w.inspect(current)
            prune_history(w, clock, current)
        with w.repo.tx() as t:
            releases = t.rows("SELECT * FROM releases")
        refs = set()
        for row in releases:
            if sha(row["manifest"]) != row["manifest_hash"]:
                raise ValueError("版本清单损坏")
            refs.update(
                f["path"]
                for f in json.loads(row["manifest"])["files"]
                if f["path"].startswith("assets/")
            )
        pending = {}
        total = 0
        root = w.public
        for file in (root / "assets").rglob("*"):
            if file.is_symlink() or file.resolve() != file:
                raise ValueError("公开目录中存在链接")
            if not file.is_file():
                continue
            key = file.relative_to(root).as_posix()
            if key not in refs and re.fullmatch(
                r"assets/(css/site\.[a-f0-9]{64}\.css|js/reader\.[a-f0-9]{64}\.js|files/[a-f0-9]{64}\.(?:txt|pdf)|images/[a-f0-9]{64}\.(jpg|webp|png))",
                key,
            ):
                marked = marks.get(key, clock)
                if clock - marked >= 30 * 86400 and w.current() == current:
                    file.unlink()
                    continue
                pending[key] = marked
            total += file.stat().st_size
        with w.repo.tx(True) as t:
            t.execute("DELETE FROM garbage")
            for key, marked in pending.items():
                t.insert("garbage", path=key, marked=marked)
            t.update("health", "id=1", public_bytes=total)
        w.cleanup()


def schedule(w):
    from .backup import backup

    clock = time.time()
    maintain(w, clock)
    if os.getenv("AUTO_BACKUP", "false") == "true":
        day = datetime.fromtimestamp(clock, UTC).date().isoformat()
        folder = w.repo.root / "backups" / day
        if not folder.exists():
            backup(w, folder)
        if not (folder / "checksums.json").is_file():
            raise ValueError("当日备份未完成")
        with w.repo.tx(True) as t:
            t.execute("INSERT OR REPLACE INTO site_settings VALUES('backup',?)", day)
