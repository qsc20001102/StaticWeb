import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

with tempfile.TemporaryDirectory() as d:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    secret = Path(d) / "init"
    secret.write_text(secrets.token_hex(20))
    p = subprocess.Popen(
        ["npm.cmd" if os.name == "nt" else "npm", "run", "dev"],
        env=dict(
            os.environ,
            DATA_DIR=d,
            ADMIN_PORT=str(port),
            ADMIN_PASSWORD_FILE=str(secret),
            RELEASE_DIR=str(Path(d) / "public"),
        ),
        start_new_session=os.name != "nt",
    )
    try:
        for _ in range(120):
            try:
                with urlopen(
                    f"http://127.0.0.1:{port}/api/auth/session", timeout=0.4
                ) as r:
                    assert r.status == 200
                    print("dev session 200")
                    break
            except OSError:
                time.sleep(0.15)
        else:
            raise RuntimeError("启动失败")
    finally:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], check=True)
        else:
            os.killpg(p.pid, 15)
        p.wait()
