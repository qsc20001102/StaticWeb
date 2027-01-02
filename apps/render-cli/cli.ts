import { renderKnowledge } from "../../packages/renderer/knowledge";
import readerCss from "../../packages/renderer/reader.css?raw";
import readerScript from "../../packages/renderer/reader.js.txt";
import sky from "../../packages/renderer/flight/sky.webp";
import skySmall from "../../packages/renderer/flight/sky-1080.webp";
import pig from "../../packages/renderer/flight/pig-960.webp";
import pigSmall from "../../packages/renderer/flight/pig-384.webp";
import iconsSmall from "../../packages/renderer/flight/icons-416.webp";
import icons from "../../packages/renderer/flight/icons-768.webp";
import { createSSRApp } from "vue";
import { renderToString } from "vue/server-renderer";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, extname } from "node:path";
import { createHash } from "node:crypto";
import { validateDocument } from "../../packages/renderer/validate";
import { compileStyles, renderPage, prefix } from "../../packages/renderer";
import type { PageDoc } from "../../packages/renderer/types";
const hash = (v: string | Buffer) =>
  createHash("sha256").update(v).digest("hex");
const esc = (s: string) =>
  s
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const mime: Record<string, string> = {
  ".js": "application/javascript",
  ".pdf": "application/pdf",
  ".css": "text/css",
  ".html": "text/html",
  ".txt": "text/plain",
  ".xml": "application/xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
};
const files = new Map<string, Buffer>();
function put(path: string, data: string | Buffer) {
  const bytes = Buffer.from(data);
  if (files.has(path) && !files.get(path)!.equals(bytes))
    throw Error("重复路径 " + path);
  files.set(path, bytes);
}
async function main() {
  const input = JSON.parse(readFileSync(0, "utf8"));
  if (input.protocol_version !== 1) throw Error("协议版本错误");
  const {
    pages,
    title,
    assets,
    public_base_url: base,
  } = input.snapshot as {
    pages: {
      route: string;
      document: PageDoc;
      hidden?: boolean;
      name?: string;
      description?: string;
    }[];
    title: string;
    assets: { asset_id: string; sha256: string; mime_type: string }[];
    public_base_url?: string;
  };
  const routes = pages.map((p) => p.route);
  if (
    !routes.includes("/") ||
    routes.length !== new Set(routes).size ||
    routes.some(
      (r) => !/^\/(?:[a-z0-9_-]+\/)*$/.test(r) || /^\/(assets|api)\//.test(r),
    )
  )
    throw Error("路由冲突或非法路径");
  if (base && !/^https?:\/\/[a-z0-9.-]+(:[0-9]+)?$/i.test(base))
    throw Error("站点 URL 无效");
  const images: Record<string, string> = Object.create(null);
  for (const a of assets) {
    const ext = Object.keys(mime).find((k) => mime[k] === a.mime_type);
    if (
      !ext ||
      (!a.mime_type.startsWith("image/") &&
        !(input.snapshot.knowledge && [".pdf", ".txt"].includes(ext))) ||
      !/^([a-f0-9]{64})$/.test(a.sha256)
    )
      throw Error("图片输入非法");
    const bytes = readFileSync("objects/" + a.sha256);
    if (hash(bytes) !== a.sha256) throw Error("图片摘要错误");
    put(
      (images[a.asset_id] =
        (a.mime_type.startsWith("image/")
          ? "assets/images/"
          : "assets/files/") +
        a.sha256 +
        ext),
      bytes,
    );
  }
  const knowledge = input.snapshot.knowledge;
  const script = "assets/js/reader." + hash(readerScript) + ".js";
  // The CLI bundles these as base64. Emit each texture once, shared by all routes.
  function texture(encoded: string) {
    const bytes = Buffer.from(encoded, "base64");
    const path = "assets/images/" + hash(bytes) + ".webp";
    put(path, bytes);
    return path;
  }
  let knowledgeCss = readerCss;
  let pilot = "",
    pilotSmall = "";
  if (knowledge) {
    put(script, readerScript);
    pilot = texture(pig);
    pilotSmall = texture(pigSmall);
    knowledgeCss = readerCss
      .replaceAll("flight/sky-1080.webp", "../../" + texture(skySmall))
      .replaceAll("flight/icons-416.webp", "../../" + texture(iconsSmall))
      .replaceAll("flight/sky.webp", "../../" + texture(sky))
      .replaceAll("flight/icons-768.webp", "../../" + texture(icons));
  }
  for (const page of pages) {
    const doc = knowledge
      ? null
      : validateDocument(page.document, Object.keys(images), routes);
    const css = doc ? compileStyles(doc).css : knowledgeCss;
    const style = "assets/css/site." + hash(css) + ".css";
    put(style, css);
    const route = page.route,
      pre = prefix(route);
    const ctx = {
      route,
      images: Object.fromEntries(
        Object.entries(images).map(([k, v]) => [k, pre + v]),
      ),
    };
    const body = doc
      ? await renderToString(
          createSSRApp({ render: () => renderPage(doc, ctx) }),
        )
      : await renderKnowledge(
          knowledge,
          title,
          route,
          ctx.images,
          pre + pilot,
          pre + pilotSmall,
        );
    const extras = knowledge
      ? '<script defer src="' +
        pre +
        script +
        '"></script>' +
        (knowledge.icon
          ? '<link rel="icon" href="' +
            esc(ctx.images["site-favicon"] ?? ctx.images[knowledge.icon]) +
            '">'
          : "")
      : "";
    put(
      route.slice(1) + "index.html",
      '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>' +
        esc(page.name ? page.name + " · " + title : title) +
        "</title>" +
        (page.hidden
          ? '<meta name="robots" content="noindex,nofollow,noarchive">'
          : "") +
        (page.description
          ? '<meta name="description" content="' + esc(page.description) + '">'
          : "") +
        '<link rel="stylesheet" href="' +
        pre +
        style +
        '">' +
        (base ? '<link rel="canonical" href="' + base + route + '">' : "") +
        extras +
        "</head><body>" +
        body +
        "</body></html>",
    );
  }
  put(
    "404.html",
    '<!doctype html><meta charset="utf-8"><title>404</title><h1>找不到页面</h1>',
  );
  put("robots.txt", "User-agent: *\nAllow: /\n");
  if (base)
    put(
      "sitemap.xml",
      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
        pages
          .filter((p) => !p.hidden)
          .map(({ route: r }) => "<url><loc>" + base + r + "</loc></url>")
          .join("") +
        "</urlset>",
    );
  mkdirSync("dist");
  const list = [...files.keys()].sort().map((path) => {
    const b = files.get(path)!;
    mkdirSync(dirname("dist/" + path), { recursive: true });
    writeFileSync("dist/" + path, b, { flag: "wx" });
    return {
      path,
      bytes: b.length,
      sha256: hash(b),
      mime: mime[extname(path)],
    };
  });
  writeFileSync(
    "manifest.json",
    JSON.stringify({
      schema_version: 1,
      renderer_version: knowledge ? "1.1.0" : "1.0.0",
      image_version: input.image_version || "1.1.0-rc.5",
      routes,
      files: list,
    }),
    { flag: "wx" },
  );
  console.log(
    JSON.stringify({ protocol_version: 1, files: list.map((f) => f.path) }),
  );
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
