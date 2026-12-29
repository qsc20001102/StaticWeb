from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def test_auth(client):
    c = client
    assert c.get("/api/site").status_code == 401
    assert c.get("/api/site", headers={"host": "invalid.local"}).status_code == 403
    assert (
        c.write("auth/login", {"username": "owner", "password": "wrong"}).status_code
        == 401
    )
    old = c.cookies.get("session")
    c.login()
    assert c.cookies.get("session") != old
    assert (
        c.post(
            "/api/auth/logout", headers={"origin": "https://evil.invalid"}
        ).status_code
        == 403
    )
    assert (
        c.post("/api/auth/logout", headers={"x-csrf-token": "bad"}).status_code == 403
    )
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/site").status_code == 401
    for p in c.repo.root.glob("*.sqlite*"):
        assert c.password.encode() not in p.read_bytes()


def test_pages(auth):
    c = auth
    body = {"name": "首页", "slug": "home"}
    a = c.write("pages", body, key="a")
    assert a.status_code == 201, a.text
    assert c.write("pages", body, key="a").json() == a.json()
    assert c.write("pages", dict(body, slug="x"), key="a").status_code == 409
    assert c.write("pages", dict(body, slug="../x")).status_code == 422
    pid = a.json()["page_id"]
    b = c.write("pages", {"name": "关于", "slug": "about", "copy_from": pid}).json()
    assert (
        c.write(
            "pages/" + b["page_id"],
            {"is_home": True, "expected_site_revision": b["site_revision"]},
            "patch",
        ).status_code
        == 200
    )
    assert sum(p["is_home"] for p in c.get("/api/pages").json()) == 1
    path = "pages/" + pid + "/document"
    data = c.get("/api/" + path).json()

    def save(_):
        return c.write(
            path,
            {"document": data["document"], "expected_revision_no": data["revision_no"]},
            "put",
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(save, range(2))) == [200, 409]


def test_image(auth):
    c = auth
    data = Path("contracts/forest.png").read_bytes()

    def upload(name, b, mime="image/png"):
        return c.write("assets", files={"file": (name, b, mime)})

    assert upload("x.png", b"bad").status_code == 422
    assert upload("x.png", data, "image/jpeg").status_code == 422
    assert upload("../x.png", data).status_code == 422
    assert upload("x.svg", b"<svg/>", "image/svg+xml").status_code == 422
    a = upload("x.png", data)
    assert a.status_code == 201, a.text
    aid = a.json()["asset_id"]
    assert upload("y.png", data).json()["asset_id"] == aid
    assert (
        c.get("/api/assets/" + aid + "/content").headers["cache-control"] == "no-store"
    )
    c.repo.limit = 100
    assert upload("x.png", data).status_code == 413
