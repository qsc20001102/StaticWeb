import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]


def read(name):
    return json.loads((ROOT / "contracts" / name).read_text(encoding="utf8"))


defaults = read("defaults.json")
from .theme import inspect_theme

schema2 = Draft202012Validator(read("page.v2.schema.json"))
schema = Draft202012Validator(read("page.v1.schema.json"))


class Invalid(ValueError):
    def __init__(self, stage, code, pointer):
        self.stage, self.code, self.pointer = stage, code, pointer
        super().__init__(code + " " + pointer)


def validate(doc, assets=None, routes=None, owner=None):
    if (
        len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode())
        > 1048576
    ):
        raise Invalid("schema", "SIZE_LIMIT", "")
    if not isinstance(doc, dict) or doc.get("schema_version") not in (1, 2):
        raise Invalid("schema", "UNSUPPORTED_SCHEMA", "/schema_version")
    try:
        err = next(
            (schema if doc["schema_version"] == 1 else schema2).iter_errors(doc), None
        )
    except RecursionError:
        raise Invalid("schema", "INVALID_DOCUMENT", "/root") from None
    if err:
        raise Invalid(
            "schema", "INVALID_DOCUMENT", "".join("/" + str(i) for i in err.path)
        )
    if owner is not None and doc["document_id"] != owner:
        raise Invalid("semantic", "WRONG_DOCUMENT", "/document_id")
    ids = set()
    links = []

    def visit(n, p, d):
        if n["id"] in ids:
            raise Invalid("semantic", "DUPLICATE_ID", p + "/id")
        ids.add(n["id"])
        if d > 20 or len(ids) > 1000:
            raise Invalid("semantic", "TREE_LIMIT", p)
        props = n.get("props", {})
        if (
            n["type"] == "Image"
            and assets is not None
            and props["asset_id"] not in assets
        ):
            raise Invalid("semantic", "MISSING_ASSET", p + "/props/asset_id")
        if n["type"] in ("Link", "Button"):
            url = props["href"]
            loc = p + "/props/href"
            try:
                u = urlsplit(url)
                if (
                    re.search(r"[\s\x00-\x1f\x7f\\]", url)
                    or (
                        u.scheme
                        and (not u.hostname or u.username is not None or u.port == 0)
                    )
                    or (
                        url.startswith("/")
                        and not re.fullmatch(r"/(?:[a-z0-9_-]+/)*", u.path)
                    )
                ):
                    raise ValueError
            except ValueError:
                raise Invalid("semantic", "INVALID_URL", loc) from None
            if url.startswith("/"):
                links.append((u.path, loc))
        for i, c in enumerate(n["children"]):
            visit(c, f"{p}/children/{i}", d + 1)

    try:
        inspect_theme(doc)
    except (KeyError, ValueError):
        raise Invalid("semantic", "INVALID_THEME", "/theme") from None
    visit(doc["root"], "/root", 0)
    for route, p in links:
        if routes is not None and route not in routes:
            raise Invalid("build", "MISSING_ROUTE", p)
    return doc
