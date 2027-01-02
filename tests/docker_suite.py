import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx


def main():
    if not shutil.which("docker"):
        raise SystemExit("未验证：需要 Linux Docker 引擎和 Compose v2")
    with tempfile.TemporaryDirectory() as d:
        secret = Path(d) / "init"
        secret.write_text(secrets.token_urlsafe(32))
        secret.chmod(0o600)
        project = "sw" + uuid.uuid4().hex[:10]
        options = ["-f", "compose.yaml"]
        if path := os.getenv("STATICWEB_BUILD_OVERRIDE"):
            options.extend(["-f", path])
        empty = Path(d) / "empty"
        empty.touch()
        env = dict(
            os.environ,
            APP_VERSION=project,
            ADMIN_USERNAME="owner",
            PUBLIC_BASE_URL="",
            AUTO_BACKUP="true",
            TRUSTED_PROXY_IPS="",
            SITE_BIND="127.0.0.1",
            SITE_PORT="0",
            ADMIN_BIND="127.0.0.1",
            ADMIN_PORT="0",
            ADMIN_EXTERNAL_ACCESS="false",
            ADMIN_PUBLIC_URL="",
            COOKIE_SECURE="false",
            PASSWORD_PATH=secret.as_posix(),
            ALLOWED_HOSTS="localhost,127.0.0.1",
        )

        def dc(*args):
            return subprocess.run(
                [
                    "docker",
                    "compose",
                    "-p",
                    project,
                    "--env-file",
                    str(empty),
                    *options,
                    *args,
                ],
                check=True,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
            ).stdout.strip()

        def ctl(*args):
            return dc("exec", "-T", "personal-site", "supervisorctl", *args)

        def shell(cmd, user="root"):
            return dc("exec", "-T", "-u", user, "personal-site", "sh", "-ec", cmd)

        def port(number):
            address = dc("port", "personal-site", str(number))
            assert address.startswith("127.0.0.1:")
            return address

        def login(c, base):
            session = c.get(base + "/api/auth/session")
            assert session.status_code == 200
            r = c.post(
                base + "/api/auth/login",
                headers={"Origin": base, "X-CSRF-Token": session.json()["csrf_token"]},
                json={"username": "owner", "password": secret.read_text()},
            )
            assert r.status_code == 200
            c.headers.update({"Origin": base, "X-CSRF-Token": r.json()["csrf_token"]})

        def post(c, base, path, data):
            r = c.post(
                base + "/api/" + path,
                json=data,
                headers={"Idempotency-Key": uuid.uuid4().hex},
            )
            assert r.is_success, (r.status_code, path)
            return r.json()

        def wait(c, base, path):
            for _ in range(90):
                state = c.get(base + "/api/" + path).json()
                if state["status"] == "succeeded":
                    return state
                assert state["status"] != "failed", state.get("error")
                time.sleep(0.2)
            raise RuntimeError("等待任务超时")

        def build(c, base):
            revision = c.get(base + "/api/site").json()["site_revision"]
            return post(
                c, base, "knowledge/builds", {"expected_site_revision": revision}
            )["build_id"]

        def restore_volume(source, legacy=False):
            nonlocal project
            original = project
            project += "recovery"
            try:
                dc(
                    "run",
                    "--rm",
                    "--no-deps",
                    "-v",
                    source,
                    "--entrypoint",
                    "python",
                    "personal-site",
                    "-m",
                    "docker.restore",
                    "/source" if legacy else "/source/drill",
                )
                dc("up", "-d", "--wait", "--wait-timeout", "90")
                if legacy:
                    shell(
                        """python -c 'import sqlite3
db=sqlite3.connect("/data/site.sqlite")
assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0]=="008"
assert db.execute("SELECT count(*) FROM pages").fetchone()[0]>0
assert db.execute("SELECT count(*) FROM build_jobs WHERE status=?",("succeeded",)).fetchone()[0]>0'""",
                        "api",
                    )
                    print(
                        "v0.1 backup to fresh Docker volumes / 001 to 008 OK",
                        flush=True,
                    )
                    return
                base = "http://" + port(8000)
                site = "http://" + port(8080)
                with httpx.Client(trust_env=False) as c:
                    login(c, base)
                    assert c.get(site).content == html.content
                    a = c.get(base + "/api/site").json()["current"]
                    b = wait(c, base, "builds/" + build(c, base))
                    op = post(
                        c,
                        base,
                        "releases",
                        {
                            "build_id": b["build_id"],
                            "manifest_hash": b["manifest_hash"],
                            "expected_current": a,
                            "confirm": True,
                        },
                    )
                    rid = wait(c, base, "operations/" + op["operation_id"])["target_id"]
                    assert rid != a
                    op = post(
                        c,
                        base,
                        "releases/" + a + "/rollback",
                        {"expected_current": rid, "confirm": True},
                    )
                    wait(c, base, "operations/" + op["operation_id"])
                    assert c.get(site).content == html.content
                print("空卷恢复、旧站校验、再次发布及回滚通过", flush=True)
            finally:
                dc("down", "-v", "--remove-orphans")
                project = original

        try:
            dc("up", "-d", "--build", "--wait", "--wait-timeout", "150")
            assert len(dc("ps", "-q").splitlines()) == 1
            assert ctl("status").count("RUNNING") == 3
            history = subprocess.check_output(
                ["docker", "history", "--no-trunc", "staticweb:" + project], text=True
            )
            assert (
                secret.read_text() not in history
                and "admin_password.txt" not in history
            )
            # The bind-mounted test secret lives outside the image and build context.
            assert not secret.resolve().is_relative_to(Path.cwd())
            assert "**/secrets/" in Path(".dockerignore").read_text()
            shell("test ! -r /run/secrets/admin_password", "www-data")
            for who, cmd in [
                (
                    "www-data",
                    "test ! -r /data/site.sqlite && test ! -w /releases && test -r /releases/current/index.html",
                ),
                ("api", "test ! -w /releases"),
                ("builder", "test -w /releases"),
            ]:
                dc("exec", "-T", "-u", who, "personal-site", "sh", "-c", cmd)
            admin, public = [
                "http://" + dc("port", "personal-site", port)
                for port in ["8000", "8080"]
            ]
            assert admin.startswith("http://127.0.0.1:") and public.startswith(
                "http://127.0.0.1:"
            )
            # An isolated peer on the private network must not reach the host loopback mapping.
            gateway = subprocess.check_output(
                [
                    "docker",
                    "network",
                    "inspect",
                    project + "_default",
                    "--format",
                    "{{(index .IPAM.Config 0).Gateway}}",
                ],
                text=True,
            ).strip()
            shell(
                f"""python -c 'import socket
s=socket.socket()
s.settimeout(1)
assert s.connect_ex(("{gateway}",{admin.rsplit(":", 1)[1]}))!=0
assert s.connect_ex((socket.gethostbyname(socket.gethostname()),8001))!=0'""",
                "api",
            )
            with httpx.Client(trust_env=False) as c:
                assert c.get(admin).status_code == 200
                assert c.get(public + "/api/auth/session").status_code == 404
                html = c.get(public)
                assert html.status_code == 200
                print("UID / loopback / initial healthy", flush=True)
                subprocess.run(
                    ["node", "tests/e2e.mjs"],
                    env=dict(env, STATICWEB_TEST_URL=admin, TEST_READER=public + "/"),
                    check=True,
                    timeout=200,
                )
                html = c.get(public)
                assert "知识手记" in html.text

                links = re.findall(
                    r'href="\./(articles/n[a-f0-9]+/index.html)"', html.text
                )
                assert len(set(links)) == 4
                assert "怎样整理读书笔记" in c.get(public + "/" + links[0]).text
                shell(
                    'test "$(stat -Lc %a /releases/current)" = 755 && test "$(stat -c %a /releases/current/index.html)" = 644 && test ! -x /data/media',
                    "www-data",
                )
                shell("! grep -aFq -f /run/secrets/admin_password /data/site.sqlite*")
                assert secret.read_text() not in dc("logs")
                login(c, admin)
                assert c.get(admin + "/api/diagnostics").json()["worker_alive"]
                ctl("stop", "builder-worker")
                time.sleep(16)
                diag = c.get(admin + "/api/diagnostics").json()
                assert not diag["worker_alive"] and diag["last_backup"]
                print("auto backup / diagnostic after paused worker", flush=True)
                dc("exec", "-T", "personal-site", "python", "-m", "docker.health")
                ctl("stop", "admin-api")
                assert c.get(public).content == html.content
                assert "读完一章" in c.get(public + "/" + links[0]).text
                ctl("start", "builder-worker", "admin-api")
                shell("python -m services.worker.backup backup /data/drill", "builder")
                # Only the disposable container is instrumented. The image and real CLI stay intact.
                probe = Path(d) / "probe.cjs"
                probe.write_text("""const fs=require("node:fs")
process.on("SIGTERM",()=>{fs.writeFileSync("/tmp/child-stopped","ok");process.exit(1)})
fs.writeFileSync("/tmp/child-started","ok")
setTimeout(()=>process.exit(1),60000)
""")
                # The disposable CLI must be readable by builder even under umask 077.
                probe.chmod(0o644)
                dc(
                    "cp",
                    str(probe),
                    "personal-site:/opt/site/apps/render-cli/dist/cli.cjs",
                )
                build(c, admin)
                shell(
                    "for i in $(seq 1 50); do if test -f /tmp/child-started; then exit 0; fi; sleep .15; done; exit 1"
                )

            dc("stop", "--timeout", "180")
            stopped = Path(d) / "stopped"
            dc("cp", "personal-site:/tmp/child-stopped", str(stopped))
            assert stopped.read_text() == "ok"
            print("渲染子进程收到 SIGTERM", flush=True)
            logs = dc("logs", "--no-color")
            positions = [
                logs.rindex("stopped: " + p)
                for p in ("admin-api", "builder-worker", "nginx")
            ]
            assert positions == sorted(positions)
            print("容器启动、UID、双端口、进程独立及停止通过", flush=True)
            restore_volume(project + "_private:/source:ro")
            if legacy := os.getenv("STATICWEB_LEGACY_BACKUP"):
                restore_volume(str(Path(legacy).resolve()) + ":/source:ro", True)
            extra = Path(d) / "tls.json"
            extra.write_text(
                json.dumps(
                    {
                        "services": {
                            "personal-site": {
                                "ports": ["127.0.0.1:0:8443"],
                                "environment": {"ADMIN_BIND": "0.0.0.0"},
                            }
                        }
                    }
                )
            )
            options.extend(["-f", str(extra)])
            env.update(
                ADMIN_EXTERNAL_ACCESS="true",
                COOKIE_SECURE="true",
                TRUSTED_PROXY_IPS="127.0.0.1",
                ADMIN_PUBLIC_URL="https://127.0.0.1",
            )
            dc("up", "-d", "--wait", "--wait-timeout", "90")
            plain = "http://" + port(8000)
            addr = port(8443)
            # Host port changes at each run, the TLS proxy sets the canonical host.
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-keyout",
                    "key.pem",
                    "-out",
                    "cert.pem",
                    "-days",
                    "1",
                    "-subj",
                    "/CN=127.0.0.1",
                    "-addext",
                    "subjectAltName=IP:127.0.0.1",
                ],
                cwd=d,
                capture_output=True,
                check=True,
            )
            (Path(d) / "tls.conf").write_text("""pid /tmp/tls.pid;
events {}
http { server { listen 8443 ssl;
ssl_certificate /tmp/cert.pem;
ssl_certificate_key /tmp/key.pem;
location / {
 proxy_pass http://127.0.0.1:8000;
 proxy_set_header Host 127.0.0.1;
 proxy_set_header X-Forwarded-Proto https;
}
} }
""")
            for f in ["key.pem", "cert.pem", "tls.conf"]:
                dc("cp", str(Path(d) / f), "personal-site:/tmp/" + f)
            shell("nginx -c /tmp/tls.conf")
            ctx = ssl.create_default_context(cafile=str(Path(d) / "cert.pem"))
            with httpx.Client(verify=ctx, trust_env=False) as c:
                assert (
                    c.get(
                        plain + "/api/auth/session",
                        headers={
                            "X-Forwarded-Proto": "https",
                            "X-Staticweb-Https": "1",
                        },
                    ).status_code
                    == 403
                )
                assert (
                    c.get(
                        plain + "/api/auth/session", headers={"Host": "invalid.test"}
                    ).status_code
                    == 403
                )
                base = "https://" + addr
                r = c.get(base + "/api/auth/session")
                assert "Secure" in r.headers["set-cookie"]
                res = c.post(
                    base + "/api/auth/login",
                    headers={
                        "Origin": "https://127.0.0.1",
                        "X-CSRF-Token": r.json()["csrf_token"],
                    },
                    json={"username": "owner", "password": secret.read_text()},
                )
                assert res.status_code == 200 and "Secure" in res.headers["set-cookie"]
                assert c.get(base + "/api/diagnostics").status_code == 200
                assert c.get("http://" + port(8080)).content == html.content
            shell("nginx -c /tmp/tls.conf -s quit")
            print("HTTPS 开关、Secure、Host、伪造头拒绝与重启后静态内容通过")

            options.extend(["-f", "compose.admin-https.yaml"])
            env.update(
                ADMIN_TLS_CERT_PATH=str(Path(d) / "cert.pem"),
                ADMIN_TLS_KEY_PATH=str(Path(d) / "key.pem"),
            )
            dc("up", "-d", "--wait", "--wait-timeout", "90", "--force-recreate")
            address = port(8000)
            base = "https://" + address
            with httpx.Client(verify=ctx, trust_env=False) as c:
                assert (
                    c.get("http://" + address + "/api/auth/session").status_code == 400
                )
                assert (
                    c.get(base + "/", headers={"Host": "invalid.test"}).status_code
                    == 403
                )
                assert c.get(base + "/api/site").status_code == 401
                session = c.get(base + "/api/auth/session")
                assert "Secure" in session.headers["set-cookie"]
                res = c.post(
                    base + "/api/auth/login",
                    headers={
                        "Origin": env["ADMIN_PUBLIC_URL"],
                        "X-CSRF-Token": session.json()["csrf_token"],
                        "X-Forwarded-Proto": "http",
                    },
                    json={"username": "owner", "password": secret.read_text()},
                )
                assert res.status_code == 200 and "Secure" in res.headers["set-cookie"]
                assert c.get(base + "/api/site").status_code == 200
                public = "http://" + port(8080)
                assert c.get(public + "/").content == html.content
                assert c.get(public + "/api/site").status_code == 404
            print("管理端直连 HTTPS、认证、Host 白名单和发布端隔离通过")
        except Exception as e:
            if isinstance(e, subprocess.CalledProcessError):
                print((e.stderr or "")[-1800:].replace(secret.read_text(), "***"))
            print(dc("logs", "--tail", "35").replace(secret.read_text(), "***"))
            raise
        finally:
            dc("down", "-v", "--remove-orphans", "--rmi", "all")


if __name__ == "__main__":
    main()
