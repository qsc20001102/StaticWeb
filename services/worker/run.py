import json
import logging
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from filelock import FileLock
from sqlalchemy.exc import OperationalError

from services.common.artifact import check_output
from services.common.db import Repo, dump, now, sha

from .images import prepare_images, prune_cache
from .publish import Publisher

logger = logging.getLogger(__name__)
CLI = Path(__file__).resolve().parents[2] / "apps/render-cli/dist/cli.cjs"


class Worker(Publisher):
    def __init__(self, repo):
        self.repo = repo
        self.release_root = Path(
            os.getenv("RELEASE_DIR", repo.root / "public")
        ).resolve()
        self.stop = threading.Event()
        self.lock = FileLock(str(repo.root / "worker.lock"), timeout=0)
        self.task = None
        self.timeout = int(os.getenv("RENDER_TIMEOUT", "90"))

    def claim(self):
        for delay in [0.1, 0.2, 0.4, None]:
            try:
                with self.repo.tx(True) as t:
                    for table, key in [
                        ("operations", "operation_id"),
                        ("build_jobs", "build_id"),
                    ]:
                        row = t.one(
                            f"SELECT * FROM {table} WHERE status='queued' ORDER BY created_at,{key} LIMIT 1",
                            required=False,
                        )
                        if row:
                            t.update(
                                table,
                                key + "=?",
                                row[key],
                                status="running",
                                phase="preparing",
                                heartbeat=time.time(),
                            )
                            return table, key, row
                    return None
            except OperationalError as e:
                if delay is None or getattr(e.orig, "sqlite_errorcode", 0) & 255 != 5:
                    raise
                time.sleep(delay)

    def beat(self):
        while not self.stop.is_set():
            try:
                with self.repo.tx(True) as t:
                    t.update("health", "id=1", heartbeat=time.time())
                    task = self.task
                    if task:
                        table, key, row = task
                        t.update(table, key + "=?", row[key], heartbeat=time.time())
            except OperationalError:
                logger.warning("心跳写入失败")
            self.stop.wait(3)

    def build(self, row):
        with self.repo.tx() as t:
            s = t.one(
                "SELECT * FROM build_snapshots WHERE snapshot_id=?", row["snapshot_id"]
            )
        if (
            s["renderer_version"] not in ("0.1.0", "1.0.0", "1.1.0")
            or sha(s["payload"]) != s["payload_hash"]
        ):
            raise ValueError("快照不完整或版本不支持")
        snap = json.loads(s["payload"])
        folder = self.repo.root / "snapshots" / s["snapshot_id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "snapshot.json").write_text(s["payload"], encoding="utf8")
        work = self.repo.root / "builds" / row["build_id"]
        objects = work / "objects"
        objects.mkdir(parents=True)
        for digest in dict.fromkeys(a["sha256"] for a in snap["assets"]):
            src = self.repo.media / digest
            if (
                len(digest) != 64
                or src.parent != self.repo.media
                or src.is_symlink()
                or sha(src.read_bytes()) != digest
            ):
                raise ValueError("媒体摘要错误")
            shutil.copyfile(src, objects / digest)

        def report(phase):
            try:
                with self.repo.tx(True) as t:
                    t.update(
                        "build_jobs",
                        "build_id=? AND status='running'",
                        row["build_id"],
                        phase=phase,
                    )
            except OperationalError:
                logger.warning("构建进度写入失败")

        last_report = 0.0

        def images(done, total):
            nonlocal last_report
            # Coalesce updates between polls, but always report the first and last.
            if done in (0, total) or time.monotonic() - last_report >= 0.4:
                report(f"images:{done}:{total}")
                last_report = time.monotonic()

        cache = self.repo.root / "image-cache"
        used = prepare_images(snap, objects, images, cache=cache)
        report("rendering")
        payload = {
            "snapshot": snap,
            "protocol_version": 1,
            "routes": [p["route"] for p in snap["pages"]],
            "image_version": os.getenv("APP_VERSION", "1.1.0-rc.5"),
        }
        result = subprocess.run(
            [shutil.which("node") or "node", str(CLI)],
            input=dump(payload).encode(),
            capture_output=True,
            check=False,
            cwd=work,
            timeout=self.timeout,
            env={
                k: os.environ[k]
                for k in ("SystemRoot", "WINDIR", "LANG")
                if k in os.environ
            },
        )
        if result.returncode:
            raise ValueError("渲染失败 " + result.stderr.decode(errors="replace")[:160])
        report("verifying")
        raw = check_output(result.stdout, work)
        if snap.get("knowledge"):
            prune_cache(cache, used)
        with self.repo.tx(True) as t:
            t.update(
                "build_jobs",
                "build_id=?",
                row["build_id"],
                status="succeeded",
                phase="done",
                finished_at=now(),
                manifest=raw,
                manifest_hash=sha(raw),
                preview_url="/api/previews/" + row["build_id"] + "/",
            )

    def step(self):
        with FileLock(str(self.repo.root / "maintenance.lock"), timeout=120):
            return self.execute_one()

    def execute_one(self):
        self.task = self.claim()
        if not self.task:
            return False
        table, key, row = self.task
        try:
            if table == "build_jobs":
                self.build(row)
            else:
                self.publish(row)
        except (
            ValueError,
            OSError,
            KeyError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            msg = (
                str(exc)
                if isinstance(exc, ValueError)
                else "渲染超时"
                if isinstance(exc, subprocess.TimeoutExpired)
                else "磁盘空间不足"
                if getattr(exc, "errno", None) == 28
                else "任务异常，请检查诊断"
            )
            logger.error("任务 %s %s", row[key], type(exc).__name__)
            if table == "operations" and row["kind"] in ("publish", "rollback"):
                try:
                    if self.current() == row["target_id"]:
                        self.recover()
                        return True
                except (OSError, ValueError):
                    self.recover()
                    return True
            with self.repo.tx(True) as t:
                t.update(
                    table,
                    key + "=?",
                    row[key],
                    status="failed",
                    error=msg,
                    finished_at=now(),
                )
        finally:
            self.task = None
        return True

    def loop(self):
        with self.lock:
            self.recover()
            threading.Thread(target=self.beat, daemon=True).start()
            from .maintenance import schedule

            maintenance_at = time.monotonic() + 10
            while not self.stop.is_set():
                if time.monotonic() >= maintenance_at:
                    maintenance_at = time.monotonic() + 3600
                    try:
                        schedule(self)
                    except (OperationalError, ValueError, OSError) as e:
                        logger.error("维护异常 %s", type(e).__name__)
                try:
                    if not self.step():
                        self.stop.wait(0.35)
                except OperationalError:
                    self.stop.wait(1)


if __name__ == "__main__":
    worker = Worker(Repo())
    signal.signal(signal.SIGTERM, lambda *_: worker.stop.set())
    worker.loop()
