import os
from getpass import getpass

import uvicorn
from fastapi.staticfiles import StaticFiles

from services.api.main import create
from services.common.db import Repo


def main():
    repo = Repo()
    user = os.getenv("ADMIN_USERNAME", "admin")
    try:
        repo.setup(user)
    except RuntimeError:
        if os.environ.get("ADMIN_PASSWORD_FILE"):
            raise
        repo.setup(user, getpass("首次初始化，请输入至少 12 位管理员密码："))
    import threading

    from services.worker.run import Worker

    worker = Worker(repo)
    threading.Thread(target=worker.loop, daemon=True).start()
    app = create(repo)
    app.mount(
        "/",
        StaticFiles(
            directory="artifacts/legacy/dist"
            if os.getenv("STATICWEB_LEGACY_TEST") == "1"
            else "apps/admin/dist",
            html=True,
        ),
    )
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(os.getenv("ADMIN_PORT", "18080")),
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
