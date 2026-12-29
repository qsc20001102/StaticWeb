import http.client
import json
import os
import re
import shutil
import time
import zipfile
from datetime import UTC, datetime

from services.common.artifact import checked, verify
from services.common.db import now, sha, uid

from .pointer import switch, sync


class Publisher:
    @property
    def public(self):
        return self.release_root

    def checkpoint(self, _stage):
        pass

    def current(self):
        link = self.public / "current"
        if not link.is_symlink():
            raise ValueError("线上指针缺失")
        name = os.readlink(link)
        if (
            not re.fullmatch(r"release-[a-z0-9]+", name)
            or not (self.public / name / "index.html").is_file()
            or (self.public / name).is_symlink()
        ):
            raise ValueError("线上指针无效")
        return None if name == "release-initial" else name

    def record(self, rid):
        with self.repo.tx() as t:
            row = t.one(
                "SELECT * FROM releases WHERE release_id=?", rid, required=False
            )
        if not row or sha(row["manifest"]) != row["manifest_hash"]:
            raise ValueError("未知版本或清单损坏")
        return json.loads(row["manifest"])

    def inspect(self, rid, probe=False):
        files = self.record(rid)["files"]
        seen = set()
        for f in files:
            asset = f["path"].startswith("assets/")
            base = self.public if asset else self.public / rid
            checked(base, f)
            if not asset:
                seen.add(f["path"])
            if probe and os.getenv("PROBE_URL"):
                conn = http.client.HTTPConnection(
                    "127.0.0.1",
                    int(os.environ["PROBE_URL"].rstrip("/").rsplit(":", 1)[1]),
                    timeout=3,
                )
                try:
                    conn.request("GET", ("/" if asset else "/" + rid + "/") + f["path"])
                    r = conn.getresponse()
                    if r.status != 200 or sha(r.read()) != f["sha256"]:
                        raise ValueError("Nginx 无法读取待发布文件")
                finally:
                    conn.close()
        folder = self.public / rid
        if seen != {
            f.relative_to(folder).as_posix()
            for f in folder.rglob("*")
            if f.is_file() or f.is_symlink()
        }:
            raise ValueError("版本多出未登记文件")
        return files

    def prepare(self, row):
        rid = row["target_id"]
        with self.repo.tx() as t:
            job = t.one(
                "SELECT * FROM build_jobs WHERE build_id=? AND status='succeeded'",
                row["build_id"],
            )
        if sha(job["manifest"]) != job["manifest_hash"]:
            raise ValueError("清单摘要错误")
        manifest = json.loads(job["manifest"])
        source = self.repo.root / "builds" / job["build_id"] / "dist"
        verify(source, manifest)
        target = self.public / rid
        if not target.exists():
            tmp = self.public / ".staging" / row["operation_id"]
            tmp.mkdir(parents=True)
            for entry in manifest["files"]:
                name = entry["path"]
                asset = name.startswith("assets/")
                base = self.public if asset else tmp
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.resolve() != base / name:
                    raise ValueError("非法链接")
                if not path.exists():
                    part = tmp / (uid() + ".part")
                    shutil.copyfile(source / name, part)
                    part.chmod(0o644)
                    sync(part)
                    if sha(part.read_bytes()) != entry["sha256"]:
                        raise ValueError("复制损坏")
                    if asset:
                        os.link(part, path)
                        part.unlink()
                    else:
                        part.rename(path)
                    sync(path.parent)
                checked(base, entry)
                self.checkpoint("copy")
            tmp.rename(target)
            sync(self.public)
        with self.repo.tx(True) as t:
            if not t.one(
                "SELECT release_id FROM releases WHERE release_id=?",
                rid,
                required=False,
            ):
                t.insert(
                    "releases",
                    release_id=rid,
                    build_id=job["build_id"],
                    version=row["version"],
                    notes=row["notes"],
                    manifest=job["manifest"],
                    manifest_hash=job["manifest_hash"],
                    site_revision=job["site_revision"],
                )

    def phase(self, row, phase):
        with self.repo.tx(True) as t:
            t.update("operations", "operation_id=?", row["operation_id"], phase=phase)

    def finish(self, row):
        rid = row["target_id"]
        if self.current() != rid:
            raise ValueError("线上版本异常")
        self.inspect(rid)
        with self.repo.tx(True) as t:
            t.update("site_state", "id=1", current=rid)
            t.update(
                "releases",
                "release_id=? AND published_at IS NULL",
                rid,
                published_at=now(),
            )
            t.execute(
                "INSERT OR IGNORE INTO audit VALUES(?,?,?,?,?)",
                row["operation_id"],
                row["actor"],
                row["expected_current"],
                rid,
                now(),
            )
            t.update(
                "operations",
                "operation_id=?",
                row["operation_id"],
                status="succeeded",
                phase="done",
                finished_at=now(),
            )
        self.checkpoint("committed")

    def export(self, row):
        rid = row["target_id"]
        files = self.inspect(rid)
        oid = row["operation_id"]
        folder = self.repo.root / "exports"
        folder.mkdir(exist_ok=True)
        path = folder / (oid + ".zip")
        tmp = path.with_suffix(".part")
        try:
            with zipfile.ZipFile(tmp, "x", zipfile.ZIP_DEFLATED) as archive:
                for entry in files:
                    name = entry["path"]
                    base = (
                        self.public if name.startswith("assets/") else self.public / rid
                    )
                    archive.write(checked(base, entry), name)
            tmp.rename(path)
        finally:
            tmp.unlink(missing_ok=True)
        digest = sha(path.read_bytes())
        expires = time.time() + 86400
        with self.repo.tx(True) as t:
            t.insert(
                "exports",
                operation_id=oid,
                release_id=rid,
                sha256=digest,
                expires=expires,
            )
            t.update(
                "operations",
                "operation_id=?",
                oid,
                status="succeeded",
                phase="done",
                finished_at=now(),
                download_url="/api/exports/" + oid + "/download",
                expires_at=datetime.fromtimestamp(expires, UTC).isoformat(),
            )

    def delete_version(self, row):
        rid = row["target_id"]
        if not re.fullmatch("release-[a-z0-9]+", rid) or rid in os.getenv(
            "PINNED_RELEASES", ""
        ).split(","):
            raise ValueError("受保护的版本")
        # Worker.step holds maintenance.lock throughout inspection and removal.
        folder = self.public / rid
        if folder.is_symlink() or rid == self.current():
            raise ValueError("禁止删除当前版本或链接")
        self.inspect(rid)
        with self.repo.tx(True) as t:
            if t.site()["current"] != self.current() or rid == self.current():
                raise ValueError("实际指针已改变")
            t.execute("DELETE FROM releases WHERE release_id=?", rid)
            t.update(
                "operations",
                "operation_id=?",
                row["operation_id"],
                status="succeeded",
                phase="done",
                finished_at=now(),
            )
        shutil.rmtree(folder)

    def publish(self, row):
        if row["kind"] == "export":
            return self.export(row)
        rid = row["target_id"]
        with self.repo.tx() as t:
            if (
                t.one("SELECT problem FROM health")["problem"]
                or t.site()["current"] != row["expected_current"]
            ):
                raise ValueError("线上状态变化或待核对")
        if self.current() != row["expected_current"]:
            raise ValueError("实际指针已改变")
        if row["kind"] == "delete":
            return self.delete_version(row)
        if row["kind"] == "publish":
            self.prepare(row)
        self.inspect(rid, True)
        self.phase(row, "prepared")
        if self.current() != row["expected_current"]:
            raise ValueError("实际指针已改变")
        self.phase(row, "switching")
        self.checkpoint("before")
        switch(self.public, rid)
        self.checkpoint("after")
        self.finish(row)

    def recover(self):
        root = self.public
        root.mkdir(exist_ok=True, parents=True)
        with self.repo.tx(True) as t:
            old = t.site()["current"]
            history = t.one("SELECT release_id FROM releases LIMIT 1", required=False)
            tasks = t.rows("SELECT * FROM operations WHERE status='running'")
            t.execute(
                "UPDATE build_jobs SET status='failed',error='构建进程已中断' WHERE status='running'"
            )
        try:
            if not old and not history and not any(root.iterdir()):
                initial = root / "release-initial"
                initial.mkdir()
                (initial / "index.html").write_text(
                    "<!doctype html><meta charset=utf-8><title>StaticWeb</title><p>站点尚未发布</p>",
                    encoding="utf8",
                )
                (initial / "404.html").write_text("<h1>404</h1>")
                switch(root, initial.name)
            current = self.current()
            if current:
                self.inspect(current)
            for row in tasks:
                if (
                    row["phase"] in ("switching", "reconciling")
                    and current == row["target_id"]
                ):
                    self.finish(row)
                    old = current
                elif current == old:
                    with self.repo.tx(True) as t:
                        t.update(
                            "operations",
                            "operation_id=?",
                            row["operation_id"],
                            status="failed",
                            error="进程中断，未完成操作",
                        )
                else:
                    raise ValueError("无法确认操作提交状态")
            if current != old:
                raise ValueError("指针与记录不一致")
            problem = None
        except (OSError, ValueError, KeyError):
            problem = "线上指针或内容损坏，已暂停切换，请核对备份"
            with self.repo.tx(True) as t:
                t.execute(
                    "UPDATE operations SET status='needs_review' WHERE status='running'"
                )
        with self.repo.tx(True) as t:
            t.update("health", "id=1", problem=problem)
        self.cleanup()

    def cleanup(self):
        folder = self.repo.root / "exports"
        for f in folder.glob("*.part"):
            f.unlink(missing_ok=True)
        with self.repo.tx() as t:
            expired = t.rows(
                "SELECT operation_id FROM exports WHERE expires<?", time.time()
            )
        for entry in expired:
            (folder / (entry["operation_id"] + ".zip")).unlink(missing_ok=True)
