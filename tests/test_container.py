import pytest

from docker.entry import config


def test_simple_http_without_server_ip(monkeypatch, request):
    env = {"ADMIN_SIMPLE_HTTP": "true"}
    assert "server_name localhost ~" in config(env)
    for change in (
        {"COOKIE_SECURE": "true"},
        {"ADMIN_DIRECT_HTTPS": "true"},
        {"ADMIN_PUBLIC_URL": "https://localhost"},
        {"TRUSTED_PROXY_IPS": "127.0.0.1"},
    ):
        with pytest.raises(ValueError):
            config(env | change)

    monkeypatch.setenv("ADMIN_SIMPLE_HTTP", "true")
    client = request.getfixturevalue("client")
    assert (
        client.get(
            "/api/auth/session", headers={"Host": "192.168.2.10:28080"}
        ).status_code
        == 200
    )
    for host in ("invalid.example", "999.168.2.10"):
        assert (
            client.get("/api/auth/session", headers={"Host": host}).status_code == 403
        )
    assert (
        client.post(
            "/api/auth/login",
            headers={"Host": "192.168.2.10:28080", "Origin": "http://invalid.example"},
            json={"username": "owner", "password": client.password},
        ).status_code
        == 403
    )


def test_http_by_server_ip():
    env = {
        "ADMIN_BIND": "192.168.137.128",
        "ADMIN_EXTERNAL_ACCESS": "true",
        "ADMIN_DIRECT_HTTP": "true",
        "ALLOWED_HOSTS": "192.168.137.128",
    }
    assert "listen 8000;" in config(env)
    for change in (
        {"ADMIN_BIND": "0.0.0.0"},
        {"ALLOWED_HOSTS": "localhost"},
        {"COOKIE_SECURE": "true"},
        {"ADMIN_DIRECT_HTTPS": "true"},
        {"ADMIN_EXTERNAL_ACCESS": "false"},
    ):
        with pytest.raises(ValueError):
            config(env | change)


def test_config():
    assert "127.0.0.1:8091" in config({})
    with pytest.raises(ValueError):
        config({"ADMIN_BIND": "0.0.0.0"})
    env = {"ADMIN_BIND": "0.0.0.0", "ADMIN_EXTERNAL_ACCESS": "true"}
    with pytest.raises(ValueError):
        config(env)
    env.update(COOKIE_SECURE="true", ADMIN_PUBLIC_URL="http://localhost")
    with pytest.raises(ValueError):
        config(env)
    env.update(ADMIN_PUBLIC_URL="https://localhost", TRUSTED_PROXY_IPS="127.0.0.1")
    assert "127.0.0.1/32 1;" in config(env)


def test_direct_admin_https():
    env = {
        "ADMIN_BIND": "192.0.2.10",
        "ADMIN_EXTERNAL_ACCESS": "true",
        "ADMIN_DIRECT_HTTPS": "true",
        "COOKIE_SECURE": "true",
        "ADMIN_PUBLIC_URL": "https://192.0.2.10:18080",
        "ALLOWED_HOSTS": "192.0.2.10",
    }
    nginx = config(env)
    assert "listen 8000 ssl" in nginx
    assert "listen 8080 default_server" in nginx
    assert "ssl_certificate /run/secrets/admin_tls_cert;" in nginx
    assert "map $https $verified" in nginx
    for change in (
        {"ADMIN_BIND": "127.0.0.1"},
        {"ADMIN_EXTERNAL_ACCESS": "false", "ADMIN_BIND": "127.0.0.1"},
        {"COOKIE_SECURE": "false"},
        {"ADMIN_PUBLIC_URL": "http://192.0.2.10:18080"},
        {"ADMIN_PUBLIC_URL": "https://192.0.2.11:18080"},
    ):
        with pytest.raises(ValueError):
            config(env | change)


def test_inline_bootstrap(monkeypatch, tmp_path):
    import os
    import secrets

    from docker.entry import initialize
    from services.common.db import Repo, hasher

    repo = Repo(tmp_path)
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD_FILE", raising=False)
    password = secrets.token_urlsafe(24)
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    initialize(repo)
    assert "ADMIN_PASSWORD" not in os.environ
    monkeypatch.setenv("ADMIN_PASSWORD", secrets.token_urlsafe(24))
    initialize(repo)
    with repo.tx() as t:
        row = t.one("SELECT username,password_hash FROM admin_users")
        assert row["username"] == "admin"
        assert hasher.verify(row["password_hash"], password)


def test_nas_proxy(monkeypatch, request):
    host = "app-28080-test.cn73.ugdocker.link"
    env = {"ADMIN_SIMPLE_HTTP": "true", "NAS_ADMIN_HOST": host}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    c = request.getfixturevalue("client")
    c.base_url = "https://" + host
    for upstream in [host, host + ":8000", "127.0.0.1:8000"]:
        c.cookies.clear()
        headers = {
            "Host": upstream,
            "Origin": "https://" + host,
            "Referer": "https://" + host + "/",
        }
        r = c.get("/api/auth/session", headers=headers)
        assert r.status_code == 200
        assert "Secure" in r.headers["set-cookie"]
        headers["X-CSRF-Token"] = r.json()["csrf_token"]
        data = {"username": "owner", "password": c.password}
        for bad in [
            "http://" + host,
            "https://other.ugdocker.link",
            "https://" + host + ".invalid",
        ]:
            assert (
                c.post(
                    "/api/auth/login", headers=headers | {"Origin": bad}, json=data
                ).status_code
                == 403
            )
        r = c.post("/api/auth/login", headers=headers, json=data)
        assert r.status_code == 200
        assert "Secure" in r.headers["set-cookie"]
    assert (
        c.get(
            "/api/auth/session",
            headers={"Host": "other.ugdocker.link", "X-Forwarded-Host": host},
        ).status_code
        == 403
    )
    assert host in config(env)
    for bad in ["*.ugdocker.link", "x; return 200;", "https://" + host, "example.com"]:
        with pytest.raises(ValueError):
            config(env | {"NAS_ADMIN_HOST": bad})


def test_any_nas_domain(monkeypatch, request):
    env = {"ADMIN_SIMPLE_HTTP": "true", "ADMIN_ANY_HOST": "true"}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    c = request.getfixturevalue("client")
    for origin in [
        "https://panel.example.org:9443",
        "http://my-box.local",
        "https://x.ugdocker.link",
    ]:
        c.cookies.clear()
        c.base_url = origin
        h = {"Referer": origin + "/", "Origin": origin}
        r = c.get("/api/auth/session", headers=h)
        assert r.status_code == 200
        assert ("Secure" in r.headers["set-cookie"]) == origin.startswith("https:")
        data = {"username": "owner", "password": c.password}
        assert c.post("/api/auth/login", headers=h, json=data).status_code == 403
        h["X-CSRF-Token"] = r.json()["csrf_token"]
        for bad in ["null", origin + ".invalid", "https://another.test"]:
            bad_headers = h | {"Origin": bad, "X-Forwarded-Host": "another.test"}
            assert (
                c.post("/api/auth/login", headers=bad_headers, json=data).status_code
                == 403
            )
        assert c.post("/api/auth/login", headers=h, json=data).status_code == 200
    for bad in ["-name", "a..b", "a" * 64, "host:65536", "host:0"]:
        assert c.get("/api/auth/session", headers={"Host": bad}).status_code == 403
