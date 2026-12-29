import { it, expect } from "vitest";
import { compileStyles } from "../packages/renderer";
import { validateDocument, migrate } from "../packages/renderer/validate";
import home from "../contracts/fixtures/home.v1.json";
it("v1 replay, class order, element priority, tokens and states", () => {
  const v1 = validateDocument(home);
  const v2 = migrate(v1);
  expect(v1.schema_version).toBe(1);
  const n = v2.root.children[0];
  n.classes = ["a", "b"];
  v2.theme = {
    mobile: 600,
    tablet: 900,
    tokens: { space: "20px" },
    classes: {
      a: { mobile: { gap: "12px", padding: "2px" } },
      b: { base: { gap: "$space" } },
    },
  };
  n.states = { hover: { base: { color: "#112233" } } };
  const r = compileStyles(validateDocument(v2));
  expect(r.sources.hero.mobile.gap).toBe("b.base");
  expect(r.sources.hero.mobile.padding).toBe("mobile");
  expect(r.css).toContain("--space:20px");
  expect(r.css).toContain("#hero:hover");
  v2.theme.tokens = { space: "$other", other: "$space" };
  expect(() => validateDocument(v2)).toThrow();
});
it("supports four new components and rejects invalid Grid", () => {
  const doc = migrate(validateDocument(home));
  const nodes = doc.root.children;
  for (const type of ["Grid", "Div", "Divider", "Button"])
    nodes.push({
      type,
      id: type,
      props:
        type === "Button"
          ? { text: "click", href: "/", variant: "button" }
          : {},
      classes: [],
      children: [],
      style_overrides: {},
    });
  expect(validateDocument(doc)).toBe(doc);
  nodes[1].style_overrides = { base: { grid_template_columns: "url(bad)" } };
  expect(() => validateDocument(doc)).toThrow();
});
