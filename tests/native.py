"""Run the production nginx locations with ephemeral Windows paths, ports and TLS."""

import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

from docker.entry import config


def ports():
    sockets = [socket.socket() for _ in range(5)]
    for sock in sockets:
        sock.bind(("127.0.0.1", 0))
    numbers = [s.getsockname()[1] for s in sockets]
    for s in sockets:
        s.close()
    return numbers


def exercise(admin, site, direct, passwd, root, api):
    context = ssl.create_default_context(cafile=str(root / "local.crt"))
    with httpx.Client(base_url=admin, verify=context, trust_env=False, timeout=12) as c:
        for _ in range(120):
            try:
                r = c.get("/api/auth/session")
                if r.status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("管理代理未就绪")
        assert (
            "Secure" in r.headers["set-cookie"]
            and "HttpOnly" in r.headers["set-cookie"]
        )
        assert c.get(direct + "/api/auth/session").status_code == 403
        assert (
            c.get(
                admin + "/api/auth/session", headers={"host": "bad.invalid"}
            ).status_code
            == 403
        )
        assert c.get(site + "/api/site").status_code == 404
        c.headers.update({"Origin": admin, "X-CSRF-Token": r.json()["csrf_token"]})

        def post(path, data):
            res = c.post(
                "/api/" + path, json=data, headers={"Idempotency-Key": uuid.uuid4().hex}
            )
            assert res.is_success, (res.status_code, path)
            return res.json()

        c.headers["X-CSRF-Token"] = post(
            "auth/login", {"username": "owner", "password": passwd}
        )["csrf_token"]
        from services.common.db import sha
        from services.common.validate import read

        asset = c.post(
            "/api/assets",
            headers={"Idempotency-Key": uuid.uuid4().hex},
            files={
                "file": (
                    "forest.png",
                    Path("contracts/forest.png").read_bytes(),
                    "image/png",
                )
            },
        ).json()
        image = site + "/assets/images/" + asset["sha256"] + ".png"
        assert c.get(image).status_code == 404
        page = post("pages", {"name": "我的首页", "slug": "home"})
        post("pages", {"name": "关于", "slug": "about"})
        doc = read("fixtures/home.v1.json")
        doc["document_id"] = page["document"]["document_id"]
        doc["root"]["children"][0]["children"][0]["children"][0]["children"][0][
            "props"
        ]["asset_id"] = asset["asset_id"]
        url = "/api/pages/" + page["page_id"] + "/document"

        def save(rev):
            r = c.put(
                url,
                json={"document": doc, "expected_revision_no": rev},
                headers={"Idempotency-Key": uuid.uuid4().hex},
            )
            assert r.is_success

        save(1)
        rev = post(
            "entries",
            {"title": "雾", "slug": "mist", "status": "published", "body": "林中晨雾"},
        )["site_revision"]
        print("HTTPS login / Host / Secure / separate public port OK")

        def wait(path):
            for _ in range(80):
                row = c.get("/api/" + path).json()
                if row["status"] == "succeeded":
                    return row
                if row["status"] == "failed":
                    raise RuntimeError(row["error"])
                time.sleep(0.2)
            raise RuntimeError("Worker timeout")

        def publish(current, rev):
            b = wait(
                "builds/" + post("builds", {"expected_site_revision": rev})["build_id"]
            )
            op = post(
                "releases",
                {
                    "build_id": b["build_id"],
                    "manifest_hash": b["manifest_hash"],
                    "expected_current": current,
                    "confirm": True,
                },
            )
            return wait("operations/" + op["operation_id"])["target_id"]

        a = publish(None, rev)
        first = c.get(site + "/").content
        assert "我的首页".encode() in first
        doc["root"]["children"] = []
        save(2)
        rev = post("pages", {"name": "新增", "slug": "more"})["site_revision"]
        b = publish(a, rev)
        assert c.get(site + "/more/").status_code == 200
        assert sha(c.get(image).content) == asset["sha256"]
        print("public pool private before approval, delayed image after B OK")
        op = post(
            "releases/" + a + "/rollback", {"expected_current": b, "confirm": True}
        )
        wait("operations/" + op["operation_id"])
        assert c.get(site + "/more/").status_code == 404
        print("Nginx probe / switch / rollback OK")
        api.terminate()
        api.wait(timeout=10)
        assert c.get(site + "/").content == first
        assert sha(c.get(image).content) == asset["sha256"]
        assert "关于" in c.get(site + "/about/").text
        assert "林中晨雾" in c.get(site + "/articles/mist/").text
        print("Backend stopped / home / about / article HTTP 200 OK")


def main():
    nginx = Path(os.getenv("NGINX_EXE", ".tools/nginx-1.28.2/nginx.exe")).resolve()
    openssl = shutil.which("openssl") or "D:/Git/usr/bin/openssl.exe"
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve()
        (root / "logs").mkdir()
        (root / "temp").mkdir()
        secret = root / "init"
        password = secrets.token_urlsafe(32)
        secret.write_text(password)
        private, public, upstream, probe, tls = ports()
        addr = "127.0.0.1:"
        admin = "https://" + addr + str(tls)
        env = dict(
            os.environ,
            ADMIN_PORT=str(upstream),
            ADMIN_USERNAME="owner",
            ADMIN_EXTERNAL_ACCESS="false",
            ADMIN_BIND="127.0.0.1",
            COOKIE_SECURE="true",
            ALLOWED_HOSTS="127.0.0.1",
            ADMIN_PUBLIC_URL=admin,
            TRUSTED_PROXY_IPS="127.0.0.1",
            ADMIN_PASSWORD_FILE=str(secret),
            DATA_DIR=str(root / "data"),
            RELEASE_DIR=str(root / "site"),
            PROBE_URL="http://127.0.0.1:" + str(probe) + "/",
            PUBLIC_BASE_URL="",
            AUTO_BACKUP="false",
        )
        subprocess.run(
            [
                openssl,
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                "key.pem",
                "-out",
                "local.crt",
                "-days",
                "1",
                "-subj",
                "/CN=127.0.0.1",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
            ],
            check=True,
            cwd=root,
            capture_output=True,
        )
        conf = (
            config(env)
            .replace("user www-data;", "daemon off; master_process off;")
            .replace("worker_processes auto;", "worker_processes 1;")
            .replace("/run/nginx.pid", "logs/nginx.pid")
            .replace("/dev/stderr", "logs/errors.log")
            .replace("/dev/stdout", "logs/access.log")
            .replace(
                "/etc/nginx/mime.types", (nginx.parent / "conf/mime.types").as_posix()
            )
            .replace(
                "/opt/site/apps/admin/dist",
                Path("apps/admin/dist").resolve().as_posix(),
            )
            .replace("/releases", (root / "site").as_posix())
            .replace("listen 8000", "listen " + addr + str(private))
            .replace("listen 8080", "listen " + addr + str(public))
            .replace(":8001;", ":" + str(upstream) + ";")
            .replace(":8091;", ":" + str(probe) + ";")
        )
        conf = conf.replace(
            "  geo ",
            f"""  server {{
    listen 127.0.0.1:{tls} ssl;
    ssl_certificate local.crt;
    ssl_certificate_key key.pem;
    client_max_body_size 55m;
    location / {{
      proxy_pass http://127.0.0.1:{private};
      proxy_set_header Host $http_host;
      proxy_set_header X-Forwarded-Proto https;
    }}
  }}
  geo """,
        )
        (root / "nginx.conf").write_text(conf)
        args = [str(nginx), "-p", root.as_posix() + "/", "-c", "nginx.conf"]
        subprocess.run([*args, "-t"], cwd=root, check=True)
        server = subprocess.Popen(
            args, cwd=root, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        api = subprocess.Popen(
            [sys.executable, "-m", "scripts.dev"],
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            exercise(
                admin,
                "http://" + addr + str(public),
                "http://" + addr + str(private),
                password,
                root,
                api,
            )
        finally:
            for p in [api, server]:
                if p.poll() is None:
                    p.terminate()
                p.wait(timeout=10)


if __name__ == "__main__":
    main()
