import { chromium } from "@playwright/test";
import { mkdirSync, writeFileSync, readFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { createServer } from "node:http";
import { spawnSync } from "node:child_process";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { PNG } from "pngjs";
import pixelmatch from "pixelmatch";
const hash = (b) => createHash("sha256").update(b).digest("hex");
const dest = "artifacts/T03/" + Date.now();
mkdirSync(dest, { recursive: true });
const json = (f) => JSON.parse(readFileSync("contracts/fixtures/" + f));
const site = json("site.json");
site.pages.forEach((p) => (p.document = json(p.document)));
if (process.argv.includes("--v2")) {
  const d = site.pages[0].document;
  d.schema_version = 2;
  d.theme = {
    mobile: 767,
    tablet: 991,
    tokens: { space: "16px" },
    classes: { padded: { base: { padding: "$space" } } },
  };
  const node = (type, props = {}, children = []) => ({
    type,
    id: "test" + type,
    classes: [],
    props,
    style_overrides: {},
    children,
  });
  const grid = node("Grid", {}, [
    node("Div", {}, [
      node("Button", { text: "Go", variant: "button", href: "/about/" }),
    ]),
    node("Divider"),
  ]);
  grid.classes = ["padded"];
  grid.children[0].children[0].states = {
    hover: { base: { color: "#123456" } },
    focus: { base: { color: "#224466" } },
    active: { base: { color: "#336699" } },
  };
  d.root.children.push(grid);
}
const photo = readFileSync("contracts/forest.png");
site.assets = [
  { asset_id: "asset_portrait", sha256: hash(photo), mime_type: "image/png" },
];
function build(snapshot, fail = false, version = 1) {
  const cwd = mkdtempSync(join(tmpdir(), "staticweb-"));
  mkdirSync(cwd + "/objects");
  writeFileSync(cwd + "/objects/" + hash(photo), photo);
  const r = spawnSync(
    process.execPath,
    [resolve("apps/render-cli/dist/cli.cjs")],
    {
      cwd,
      input: JSON.stringify({ snapshot, protocol_version: version }),
      encoding: "utf8",
    },
  );
  if (fail) {
    assert.notEqual(r.status, 0);
    return;
  }
  assert.equal(r.status, 0, r.stderr);
  const manifest = JSON.parse(readFileSync(cwd + "/manifest.json"));
  assert.deepEqual(JSON.parse(r.stdout), {
    protocol_version: 1,
    files: manifest.files.map((f) => f.path),
  });
  for (const f of manifest.files)
    assert.equal(hash(readFileSync(cwd + "/dist/" + f.path)), f.sha256);
  return { cwd, manifest };
}
const { cwd, manifest } = build(site);
assert.deepEqual(build(site).manifest, manifest);
build({ ...site, assets: [] }, true);
build({ ...site, pages: [...site.pages, site.pages[0]] }, true);
build(site, true, 99);
writeFileSync(dest + "/manifest.json", JSON.stringify(manifest, null, 2));
const server = createServer((req, res) => {
  const path = req.url.slice(1) + (req.url.endsWith("/") ? "index.html" : "");
  const f = manifest.files.find((x) => x.path === path);
  if (path === "input.json") res.end(JSON.stringify(site.pages[0].document));
  else if (path === "photo.png")
    res.writeHead(200, { "Content-Type": "image/png" }).end(photo);
  else if (f)
    res
      .writeHead(200, { "Content-Type": f.mime })
      .end(readFileSync(cwd + "/dist/" + path));
  else if (path === "canvas.html")
    res
      .writeHead(200, { "Content-Type": "text/html" })
      .end(
        '<!doctype html><style>body{margin:0}iframe{display:block;border:none;width:100vw;height:100vh}</style><iframe sandbox="allow-scripts"></iframe>',
      );
  else res.writeHead(404).end();
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const origin = "http://127.0.0.1:" + server.address().port;
const browser = await chromium.launch();
try {
  const p = await browser.newPage({
    javaScriptEnabled: false,
    timezoneId: "UTC",
    deviceScaleFactor: 1,
  });
  const errors = [];
  p.on("response", (r) => {
    if (r.status() !== 200 || r.url().includes("/api/")) errors.push(r.url());
  });
  await p.goto(origin);
  assert.equal(await p.locator("script").count(), 0);
  assert.equal(await p.locator("img").evaluate((i) => i.naturalWidth), 1448);
  await p.locator("a").first().click();
  assert.equal(p.url(), origin + "/about/");
  assert.equal(await p.locator("h1").innerText(), "关于我");
  await p.locator("a").first().click();
  assert.equal(p.url(), origin + "/");
  assert.deepEqual(errors, []);
  console.log(
    dest,
    browser.version(),
    "CLI deterministic, negative inputs and JS-off passed",
  );
  for (const width of [1440, 820, 390, 992, 991, 768, 767]) {
    const viewport = { width, height: 850 };
    await p.setViewportSize(viewport);
    await p.evaluate(() => document.fonts.ready);
    const buf = await p.screenshot({
      path: dest + "/dist-" + width + ".png",
      animations: "disabled",
    });
    const styles = await p
      .locator("#intro")
      .evaluate((n) => [
        getComputedStyle(n).flexDirection,
        getComputedStyle(n).gap,
      ]);
    assert.deepEqual(styles, [
      width > 991 ? "row" : "column",
      width > 767 ? "32px" : "16px",
    ]);
    if (process.argv.includes("--static")) continue;
    const c = await browser.newPage({
      viewport,
      timezoneId: "UTC",
      deviceScaleFactor: 1,
    });
    c.on("pageerror", (e) => {
      console.error(e);
      errors.push(e.message);
    });
    c.on("console", (m) => console.log(m.text().slice(0, 240)));
    await c.goto(origin + "/canvas.html");
    await c.addScriptTag({ path: "apps/admin/dist/harness.js" });
    const frame = c.frameLocator("iframe");
    await frame.locator("#portrait").waitFor({ timeout: 5000 });
    await frame.locator("img").evaluate(async (i) => {
      await i.decode();
      await document.fonts.ready;
    });
    const read = (n) =>
      [n, ...n.querySelectorAll("*")].map((el) => {
        const s = getComputedStyle(el),
          b = el.getBoundingClientRect();
        return {
          dom: [
            el.tagName,
            el.id,
            el.className,
            el.getAttribute("alt"),
            el.getAttribute("href"),
            el.textContent,
            s.color,
            s.backgroundColor,
            s.font,
            s.display,
            s.gap,
            s.flexDirection,
            el.naturalWidth,
          ],
          rect: [b.x, b.y, b.width, b.height],
        };
      });
    const a = await p.locator("main").evaluate(read),
      b = await frame.locator("main").evaluate(read);
    assert.deepEqual(
      a.map((i) => i.dom),
      b.map((i) => i.dom),
    );
    a.forEach((n, i) =>
      n.rect.forEach((v, j) => assert.ok(Math.abs(v - b[i].rect[j]) <= 1)),
    );
    const img = await c.screenshot({
      path: dest + "/canvas-" + width + ".png",
      animations: "disabled",
    });
    const diff = new PNG(viewport);
    const ratio =
      pixelmatch(
        PNG.sync.read(buf).data,
        PNG.sync.read(img).data,
        diff.data,
        width,
        850,
      ) /
      (width * 850);
    writeFileSync(dest + "/diff-" + width + ".png", PNG.sync.write(diff));
    console.log(width, styles, ratio);
    assert.ok(ratio <= 0.005);
    assert.deepEqual(errors, []);
    if (width === 767 && process.argv.includes("--v2")) {
      for (const [btn, page] of [
        [p.locator("#testButton"), p],
        [frame.locator("#testButton"), c],
      ]) {
        page.setDefaultTimeout(3000);
        console.log("state test", page.url(), await btn.count());
        await btn.evaluate((el) => el.scrollIntoView({ block: "center" }));
        const rect = await btn.boundingBox();
        await page.mouse.move(
          rect.x + rect.width / 2,
          rect.y + rect.height / 2,
        );
        console.log("hovered");
        const color = () => btn.evaluate((el) => getComputedStyle(el).color);
        assert.equal(await color(), "rgb(18, 52, 86)");
        await btn.evaluate((el) => el.focus());
        console.log("focused");
        assert.equal(await color(), "rgb(34, 68, 102)");
        await page.mouse.down();
        assert.equal(await color(), "rgb(51, 102, 153)");
        console.log("active OK");
        await page.mouse.up();
      }
      console.log("hover + focus + active OK");
    }
    await c.close();
  }
} finally {
  await browser.close();
  server.close();
}
