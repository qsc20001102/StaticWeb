def test_limit(client):
    for i in range(6):
        r = client.write("auth/login", {"username": "owner", "password": "bad"})
        assert r.status_code == (401 if i < 5 else 429)


def test_single_home(auth):
    c = auth
    a = c.write("pages", {"name": "one", "slug": "first"}).json()
    r = c.delete(
        "/api/pages/" + a["page_id"],
        params={"expected_site_revision": a["site_revision"]},
    )
    assert r.status_code == 409
    assert c.write("pages", {"name": "duplicate", "slug": "first"}).status_code == 409
    assert (
        c.get(
            "/api/site",
            headers={"x-forwarded-host": "evil.invalid", "x-forwarded-proto": "https"},
        ).status_code
        == 200
    )
