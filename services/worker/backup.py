import argparse
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from filelock import FileLock

from services.common.db import Repo, dump, sha

from .pointer import switch
from .run import Worker


def hashes(folder):
    return {
        p.relative_to(folder).as_posix(): sha(p.read_bytes())
        for p in folder.rglob("*")
        if p.is_file() and p != folder / "checksums.json"
    }


def copy_folder(src, dst):
    if not src.exists():
        return
    if src.is_symlink() or any(f.is_symlink() for f in src.rglob("*")):
        raise ValueError("备份目录不允许符号链接")
    shutil.copytree(src, dst)


def backup(worker, dest):
    dest = Path(dest).resolve()
    data = worker.repo.root
    if dest.is_relative_to(worker.public) or any(
        dest.is_relative_to(data / d) for d in ("media", "builds", "snapshots")
    ):
        raise ValueError("备份路径不可嵌套")
    dest.mkdir(parents=True, mode=0o700)
    with FileLock(str(data / "maintenance.lock"), timeout=120):
        current = worker.current()
        with (
            closing(sqlite3.connect(data / "site.sqlite")) as source,
            closing(sqlite3.connect(dest / "site.sqlite")) as out,
        ):
            source.backup(out)
            if out.execute("select current from site_state").fetchone()[0] != current:
                raise ValueError("指针与记录不一致")
            out.execute("DELETE FROM admin_sessions")
            out.commit()
            for (rid,) in out.execute(
                "SELECT release_id FROM releases WHERE published_at IS NOT NULL"
            ):
                worker.inspect(rid)
        for name in ("media", "snapshots", "builds"):
            copy_folder(data / name, dest / name)
        for path in worker.public.iterdir():
            if path.name == "assets" or path.name.startswith("release-"):
                copy_folder(path, dest / "public" / path.name)
        (dest / "pointer").write_text(current or "release-initial", encoding="utf8")
        for config in (
            "compose.yaml",
            "docker/nginx.conf",
            "docker/supervisord.conf",
            ".env.example",
        ):
            if Path(config).is_file():
                shutil.copyfile(config, dest / Path(config).name)
        (dest / "checksums.json").write_text(dump(hashes(dest)), encoding="utf8")


def restore(source, dest, public=None):
    source = Path(source).resolve()
    dest = Path(dest).resolve()
    public = Path(public).resolve() if public else dest / "public"
    if dest.exists() or public.exists():
        raise FileExistsError("恢复仅接受不存在的新目录")
    if dest.is_relative_to(source) or public.is_relative_to(source):
        raise ValueError("目标不可位于备份内")
    if any(p.is_symlink() for p in source.rglob("*")) or hashes(source) != json.loads(
        (source / "checksums.json").read_text(encoding="utf8")
    ):
        raise ValueError("备份摘要错误")
    dest.mkdir(parents=True, mode=0o700)
    shutil.copyfile(source / "site.sqlite", dest / "site.sqlite")
    with closing(sqlite3.connect(dest / "site.sqlite")) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("数据库校验失败")
        target = (
            db.execute("SELECT current FROM site_state").fetchone()[0]
            or "release-initial"
        )
        if (
            target != (source / "pointer").read_text(encoding="utf8")
            or not target.startswith("release-")
            or Path(target).name != target
        ):
            raise ValueError("备份指针错误")
    for name in ("media", "snapshots", "builds"):
        copy_folder(source / name, dest / name)
    copy_folder(source / "public", public)
    switch(public, target)
    repo = Repo(dest)
    repo.setup("restored")
    worker = Worker(repo)
    worker.release_root = public
    worker.recover()
    with repo.tx() as t:
        if t.one("SELECT problem FROM health")["problem"]:
            raise ValueError("恢复诊断未通过")
    return worker


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--dest", type=Path)
    parser.add_argument("--public", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        backup(Worker(Repo()), args.folder)
    elif args.dest:
        restore(args.folder, args.dest, args.public)
    else:
        parser.error("恢复必须指定 --dest")
