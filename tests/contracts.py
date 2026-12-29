import copy
import json
import subprocess
import sys
from pathlib import Path

import jsonpatch

sys.path.insert(0, str(Path.cwd()))
from services.common.validate import Invalid, validate


def load(name):
    return json.loads((Path("contracts/fixtures") / name).read_text(encoding="utf8"))


def cases():
    home = load("home.v1.json")
    blank = dict(home, root=dict(home["root"], children=[]))
    yield "blank", blank, "ok"
    yield "home", home, "ok"
    yield "about", load("about.v1.json"), "ok"
    for case in load("invalid-cases.json")["cases"]:
        yield (
            case["id"],
            jsonpatch.apply_patch(copy.deepcopy(home), case["patch"]),
            case["stage"],
        )

    def node(i):
        return dict(home["root"]["children"][0], id=f"n{i}", children=[])

    for depth in [20, 21]:
        doc = copy.deepcopy(blank)
        p = doc["root"]
        for i in range(depth):
            n = node(i)
            p["children"].append(n)
            p = n
        yield f"depth{depth}", doc, "ok" if depth == 20 else "semantic"
    for count in [1000, 1001]:
        doc = copy.deepcopy(blank)
        parents = [node(i) for i in range(5)]
        doc["root"]["children"] = parents
        for i in range(5, count - 1):
            parents[i % 5]["children"].append(node(i))
        yield str(count), doc, "ok" if count == 1000 else "semantic"
    yield "lost", home, "semantic"
    v2 = dict(home, schema_version=2)
    yield "v2", v2, "ok"
    theme = {
        "mobile": 610,
        "tablet": 930,
        "classes": {},
        "tokens": {"a": "$b", "b": "$a"},
    }
    yield "cycle", dict(v2, theme=theme), "semantic"
    yield "breakpoints", dict(v2, theme=dict(theme, tokens={}, mobile=980)), "semantic"


site = load("site.json")
suite = []
for name, doc, expected in cases():
    before = copy.deepcopy(doc)
    assets = [] if name == "lost" else [a["asset_id"] for a in site["assets"]]
    routes = [p["route"] for p in site["pages"]]
    result = ["ok", "", ""]
    try:
        validate(doc, assets, routes)
    except Invalid as e:
        result = [e.stage, e.code, e.pointer]
    assert doc == before and result[0] == expected, (name, result, expected)
    suite.append(
        {"name": name, "doc": doc, "assets": assets, "routes": routes, "result": result}
    )
print("Python OK", len(suite), flush=True)
subprocess.run(
    ["node", "--import", "tsx", "tests/contracts.ts"],
    input=json.dumps(suite).encode(),
    check=True,
)
