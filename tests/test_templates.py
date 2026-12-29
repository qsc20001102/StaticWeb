from services.worker.run import Worker
from tests.test_build import enqueue
from tests.test_content import create_entry


def test_detail_and_empty(auth):
    c = auth
    c.write("pages", {"name": "首页", "slug": "home"})
    detail = {
        "id": "detail",
        "type": "ArticleDetail",
        "props": {"collection": "other"},
        "classes": [],
        "children": [],
        "style_overrides": {},
    }
    template = {
        "schema_version": 2,
        "document_id": "document",
        "root": {"id": "root", "type": "PageRoot", "children": [detail]},
    }
    col = {"slug": "works", "title": "作品", "fields": ["year"], "template": template}
    assert c.write("collections", col).status_code == 422
    detail["props"]["collection"] = "works"
    assert c.write("collections", col).status_code == 201
    create_entry(c, "test", "works")
    bid = enqueue(c)
    Worker(c.repo).step()
    r = c.get("/api/previews/" + bid + "/works/test/")
    assert r.status_code == 200 and "故事" in r.text and 'id="detail"' in r.text
    assert (
        c.write(
            "entries",
            {"title": "repeat", "slug": "test", "body": "", "collection": "works"},
        ).status_code
        == 409
    )


def test_layout_unknown_media(auth):
    c = auth
    from services.common.validate import read

    assert (
        c.write(
            "layouts",
            {
                "name": "unknown",
                "kind": "template",
                "document": read("fixtures/home.v1.json"),
                "expected_site_revision": 1,
            },
        ).status_code
        == 422
    )
