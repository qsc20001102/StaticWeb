import secrets
import sys
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.api.main import create
from services.common.db import Repo


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in [
        "RELEASE_DIR",
        "PROBE_URL",
        "PUBLIC_BASE_URL",
        "ADMIN_PUBLIC_URL",
        "COOKIE_SECURE",
        "ALLOWED_HOSTS",
        "MAX_UPLOAD_MB",
    ]:
        monkeypatch.delenv(k, raising=False)
    password = secrets.token_urlsafe(24)
    repo = Repo(tmp_path)
    repo.setup("owner", password)
    repo.setup("other", secrets.token_urlsafe(24))
    with TestClient(create(repo), base_url="http://localhost") as c:
        c.repo = repo
        c.password = password
        c.headers["origin"] = "http://localhost"
        c.headers["x-csrf-token"] = c.get("/api/auth/session").json()["csrf_token"]

        def write(path, obj=None, method="post", key=None, **kw):
            return c.request(
                method,
                "/api/" + path,
                json=obj,
                headers={"Idempotency-Key": key or uuid.uuid4().hex},
                **kw,
            )

        c.write = write

        def login():
            response = write("auth/login", {"username": "owner", "password": password})
            assert response.status_code == 200
            c.headers["x-csrf-token"] = response.json()["csrf_token"]

        c.login = login
        yield c


@pytest.fixture
def separate_volume(client, monkeypatch):
    if sys.platform.startswith("linux"):
        with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
            public = Path(d) / "releases"
            assert public.parent.stat().st_dev != client.repo.root.stat().st_dev
            monkeypatch.setenv("RELEASE_DIR", str(public))
            yield Path(d)
    else:
        yield client.repo.root.parent


@pytest.fixture
def auth(client):
    client.login()
    return client
