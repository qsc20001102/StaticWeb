import json
from copy import deepcopy
from pathlib import Path

p = Path("contracts")
v = json.loads((p / "page.v1.schema.json").read_text(encoding="utf8"))
v["$id"] = "urn:staticweb:page:v2"
v["title"] = "StaticWeb 页面 v2"
v["properties"]["schema_version"]["const"] = 2
d = v["$defs"]
n = d["node"]
props = n["properties"]
defaults = json.loads((p / "defaults.json").read_text(encoding="utf8"))
for key, clone in {
    "Grid": "Flex",
    "Div": "Section",
    "Button": "Link",
    "Divider": "Text",
    "CollectionList": "Text",
    "ArticleDetail": "Text",
}.items():
    rule = deepcopy(
        next(r for r in n["allOf"] if r["if"]["properties"]["type"]["const"] == clone)
    )
    rule["if"]["properties"]["type"]["const"] = key
    n["allOf"].append(rule)
    props["type"]["enum"].append(key)
    defaults[key] = deepcopy(defaults[clone])
    if key == "Button":
        defaults[key]["variant"] = "button"
    if key in ("Divider", "CollectionList", "ArticleDetail"):
        args = {} if key == "Divider" else {"collection": {"$ref": "#/$defs/id"}}
        rule["then"]["properties"]["props"] = {
            "type": "object",
            "properties": args,
            "required": list(args),
            "additionalProperties": False,
        }
        defaults[key] = {k: "articles" for k in args}
props["classes"] = {
    "type": "array",
    "uniqueItems": True,
    "maxItems": 20,
    "items": {"$ref": "#/$defs/id"},
}
props["states"] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        k: {"$ref": "#/$defs/overrides"} for k in ["hover", "focus", "active"]
    },
}
styles = d["styles"]["properties"]
styles.update(
    grid_template_columns={
        "enum": ["1fr", "1fr 1fr", "1fr 1fr 1fr", "1fr 1fr 1fr 1fr"]
    },
    border_width={"$ref": "#/$defs/size"},
    border_color={"$ref": "#/$defs/color"},
    border_style={"enum": ["solid", "dashed", "dotted", "none"]},
    font_family={"enum": ["system-ui", "sans-serif", "serif", "monospace"]},
)
token = {"type": "string", "pattern": "^[$][a-zA-Z][a-zA-Z0-9_-]{0,63}$"}
for key, rule in list(styles.items()):
    if "$ref" in rule:
        styles[key] = {"anyOf": [rule, token]}


def mapping(values):
    return {
        "type": "object",
        "propertyNames": {"$ref": "#/$defs/id"},
        "maxProperties": 200,
        "additionalProperties": values,
    }


v["properties"]["theme"] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["mobile", "tablet", "classes", "tokens"],
    "properties": {
        "mobile": {"type": "integer", "minimum": 1, "maximum": 2999},
        "tablet": {"type": "integer", "minimum": 2, "maximum": 3000},
        "tokens": mapping(
            {"anyOf": [{"$ref": "#/$defs/size"}, {"$ref": "#/$defs/color"}, token]}
        ),
        "classes": mapping({"$ref": "#/$defs/overrides"}),
    },
}
for path, value in [("page.v2.schema.json", v), ("defaults.v2.json", defaults)]:
    (p / path).write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )
