import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { validateDocument, Invalid } from "../packages/renderer/validate";
const suite = JSON.parse(readFileSync(0, "utf8"));
for (const { name, doc, assets, routes, result } of suite) {
  const before = structuredClone(doc);
  let actual = ["ok", "", ""];
  try {
    validateDocument(doc, assets, routes);
  } catch (e) {
    if (!(e instanceof Invalid)) throw e;
    actual = [e.stage, e.code, e.pointer];
  }
  assert.deepEqual(actual, result, name);
  assert.deepEqual(doc, before, name);
}
console.log("TypeScript OK", suite.length);
