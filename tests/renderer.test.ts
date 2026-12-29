import { it, expect } from "vitest";
import { compileStyles, renderPage } from "../packages/renderer";
import home from "../contracts/fixtures/home.v1.json";
import { renderToString } from "vue/server-renderer";
import { validateDocument } from "../packages/renderer/validate";
const doc = validateDocument(home);
it("breakpoints", () => {
  expect(compileStyles(doc).css).toContain("991px");
});
it("escapes text and resolves links", async () => {
  const x = structuredClone(doc);
  x.root.children[0].children[0].children[0].children[1].children[0].props.text =
    "<script>";
  const html = await renderToString(
    renderPage(x, { route: "/", images: { asset_portrait: "a.png" } }),
  );
  expect(html).toContain("&lt;script&gt;");
  expect(html).toContain('href="./about/"');
});
it("missing asset", () =>
  expect(() => renderPage(doc, { route: "/", images: {} })).toThrow());
