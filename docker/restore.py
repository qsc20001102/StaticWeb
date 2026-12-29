"""Restore a trusted, read-only backup into two empty Compose volumes."""

import os
import sys
from pathlib import Path

from services.worker.backup import restore


def main(source):
    private, public = Path("/data"), Path("/releases")
    for volume in (private, public):
        if not os.path.ismount(volume) or any(volume.iterdir()):
            raise ValueError("恢复仅允许全新的空挂载卷")
    data, site = private / ".restore", public / ".restore"
    w = restore(source, data, site)
    w.repo.engine.dispose()
    for folder, uid, dir_mode, file_mode in [
        (site, 2302, 0o755, 0o644),
        (data, 2301, 0o2770, 0o660),
    ]:
        for path in folder.rglob("*"):
            if path.is_symlink():
                if path != site / "current":
                    raise ValueError("发现异常链接")
                continue
            os.chown(path, uid, 2300)
            os.chmod(path, dir_mode if path.is_dir() else file_mode)
        for child in folder.iterdir():
            child.rename(folder.parent / child.name)
        folder.rmdir()
        os.chown(folder.parent, uid, 2300)
        os.chmod(folder.parent, dir_mode)
    print("新卷已还原，启动后请检查诊断和发布历史")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
