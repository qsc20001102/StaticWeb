import copy


def migrate(doc):
    d = copy.deepcopy(doc)
    if d.get("schema_version") == 1:
        d["schema_version"] = 2
    elif d.get("schema_version") != 2:
        raise ValueError("UNSUPPORTED_SCHEMA")
    return d


def inspect_theme(doc):
    theme = doc.get(
        "theme", {"mobile": 767, "tablet": 991, "classes": {}, "tokens": {}}
    )
    if theme["mobile"] >= theme["tablet"]:
        raise ValueError

    def token(k):
        seen = set()
        while k not in seen:
            seen.add(k)
            v = theme["tokens"][k]
            if not v.startswith("$"):
                return v
            k = v[1:]
        raise ValueError

    for k in theme["tokens"]:
        token(k)

    def styles(group):
        for layer in group.values():
            for prop, value in layer.items():
                if (
                    isinstance(value, str)
                    and value.startswith("$")
                    and token(value[1:]).startswith("#") != prop.endswith("color")
                ):
                    raise ValueError

    for group in theme["classes"].values():
        styles(group)

    def visit(n):
        styles(n["style_overrides"])
        for group in n.get("states", {}).values():
            styles(group)
        if set(n["classes"]) - theme["classes"].keys():
            raise ValueError
        for child in n["children"]:
            visit(child)

    for child in doc["root"]["children"]:
        visit(child)
