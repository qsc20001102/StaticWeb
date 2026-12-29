from services.common.theme import migrate
from services.common.validate import read, validate
from services.worker.run import Worker
from tests.test_build import enqueue


def test_migrate():
    home = read("fixtures/home.v1.json")
    assert validate(migrate(home))["schema_version"] == 2
    assert home["schema_version"] == 1


def test_layout(auth):
    c = auth
    a = c.write("pages", {"name": "home", "slug": "home"}).json()
    b = c.write("pages", {"name": "other", "slug": "other"}).json()
    doc = migrate(read("fixtures/about.v1.json"))
    doc["theme"] = {
        "mobile": 550,
        "tablet": 900,
        "tokens": {"ink": "#112233"},
        "classes": {"intro": {"base": {"color": "$ink"}}},
    }
    r = c.write(
        "styles",
        {"theme": doc["theme"], "expected_site_revision": b["site_revision"]},
        "put",
    )
    assert r.status_code == 200, r.text
    for p in [a, b]:
        assert (
            c.get("/api/pages/" + p["page_id"] + "/document").json()["document"][
                "theme"
            ]
            == doc["theme"]
        )
    doc["root"]["children"][0]["props"]["text"] = "shared header"
    assert (
        c.write(
            "layouts",
            {
                "name": "head",
                "kind": "header",
                "document": doc,
                "expected_site_revision": r.json()["site_revision"],
            },
        ).status_code
        == 201
    )
    bid = enqueue(c)
    Worker(c.repo).step()
    for path in ["", "other/"]:
        assert "shared header" in c.get("/api/previews/" + bid + "/" + path).text
