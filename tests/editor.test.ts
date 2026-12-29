import { it, expect } from "vitest";
import { command, accept, tree } from "../packages/editor-core";
import { validateDocument } from "../packages/renderer/validate";
import home from "../contracts/fixtures/home.v1.json";
const doc = validateDocument(home);
it("rejects cycles and root edits", () => {
  expect(() => command(doc, "hero", "move", "intro", "inside")).toThrow();
  expect(() => command(doc, "root", "remove")).toThrow();
  expect(tree(doc)).toHaveLength(9);
});
it("moves across parents, removes and duplicates", () => {
  const m = command(doc, "title", "move", "hero", "before");
  expect(m.doc.root.children[0].id).toBe("title");
  expect(command(m.doc, "title", "remove").id).toBe("hero");
  const copy = command(doc, "copy", "duplicate");
  expect(tree(copy.doc).length).toBe(13);
  expect(copy.id).not.toBe("copy");
});
it("rejects invalid channel", () => {
  const m = {
    v: 1,
    nonce: "x",
    seq: 2,
    type: "SELECT",
    payload: { id: "title" },
  };
  expect(accept(m, "x", 1, ["SELECT"])).toBe(true);
  expect(accept(m, "y", 1, ["SELECT"])).toBe(false);
  expect(accept(m, "x", 2, ["SELECT"])).toBe(false);
  expect(accept(m, "x", 1, ["RECT"])).toBe(false);
});
