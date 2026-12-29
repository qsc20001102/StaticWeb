import Ajv from "ajv/dist/2020.js";
import schema from "../../contracts/page.v1.schema.json";
import type { Block, PageDoc } from "./types";
import v2 from "../../contracts/page.v2.schema.json";
import { inspectTheme } from "./theme";
const second = new Ajv({ strict: false }).compile<PageDoc>(v2);
export function migrate(input: PageDoc) {
  const doc = validateDocument(input);
  return validateDocument({ ...structuredClone(doc), schema_version: 2 });
}
const first = new Ajv({ strict: false }).compile<PageDoc>(schema);
export class Invalid extends Error {
  constructor(
    public stage: string,
    public code: string,
    public pointer: string,
  ) {
    super(code + " " + pointer);
  }
}
export function validateDocument(
  doc: unknown,
  assets?: string[],
  routes?: string[],
  owner?: string,
): PageDoc {
  if (new TextEncoder().encode(JSON.stringify(doc)).length > 1048576)
    throw new Invalid("schema", "SIZE_LIMIT", "");
  const version = (doc as PageDoc)?.schema_version;
  const check = version === 2 ? second : first;
  if (version !== 2 && version !== 1)
    throw new Invalid("schema", "UNSUPPORTED_SCHEMA", "/schema_version");
  if (!check(doc))
    throw new Invalid(
      "schema",
      "INVALID_DOCUMENT",
      check.errors![0].instancePath,
    );
  if (owner !== undefined && doc.document_id !== owner)
    throw new Invalid("semantic", "WRONG_DOCUMENT", "/document_id");
  const ids = new Set<string>(),
    links: [string, string][] = [];
  function visit(n: Block | PageDoc["root"], p: string, d: number) {
    if (ids.has(n.id)) throw new Invalid("semantic", "DUPLICATE_ID", p + "/id");
    ids.add(n.id);
    if (d > 20 || ids.size > 1000)
      throw new Invalid("semantic", "TREE_LIMIT", p);
    if ("props" in n) {
      if (
        n.type === "Image" &&
        assets &&
        !assets.includes(String(n.props.asset_id))
      )
        throw new Invalid("semantic", "MISSING_ASSET", p + "/props/asset_id");
      if (["Button", "Link"].includes(n.type)) {
        const href = String(n.props.href),
          loc = p + "/props/href";
        try {
          const u = new URL(href, "https://local.invalid");
          if (
            /[\s\x7f]/.test(href) ||
            u.username ||
            u.password ||
            u.port === "0" ||
            (href.startsWith("/") &&
              !/^\/(?:[a-z0-9_-]+\/)*$/.test(href.split(/[?#]/)[0]))
          )
            throw Error();
          if (href.startsWith("/")) links.push([u.pathname, loc]);
        } catch {
          throw new Invalid("semantic", "INVALID_URL", loc);
        }
      }
    }
    n.children.forEach((c, i) => visit(c, p + "/children/" + i, d + 1));
  }
  try {
    inspectTheme(doc);
  } catch {
    throw new Invalid("semantic", "INVALID_THEME", "/theme");
  }
  visit(doc.root, "/root", 0);
  for (const [r, p] of links)
    if (routes && !routes.includes(r))
      throw new Invalid("build", "MISSING_ROUTE", p);
  return doc;
}
