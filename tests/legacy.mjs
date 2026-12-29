import { checkPreview } from "./delivery.mjs";
import { verifyEditor } from "./editor.mjs";
import { spawn } from "node:child_process";
import { chromium } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { mkdtempSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import net from "node:net";
import assert from "node:assert/strict";
const root = mkdtempSync(join(tmpdir(), "sw-e2e-")),
  dest = "artifacts/T05/" + Date.now();
mkdirSync(dest, { recursive: true });
const deployed = process.env.STATICWEB_TEST_URL;
const password = deployed
  ? readFileSync(process.env.PASSWORD_PATH, "utf8")
  : randomBytes(24).toString("hex");
if (!deployed) writeFileSync(root + "/secret", password, { mode: 0o600 });
const listener = net.createServer();
await new Promise((resolve) => listener.listen(0, "127.0.0.1", resolve));
const port = listener.address().port;
await new Promise((resolve) => listener.close(resolve));
const host = process.env.STATICWEB_TEST_IP || "127.0.0.1";
const local = "http://127.0.0.1:" + port;
const url = deployed || "http://" + host + ":" + port;
let relay;
if (!deployed && url !== local) {
  relay = net.createServer((client) => {
    const backend = net.connect(port, "127.0.0.1");
    client.on("error", () => backend.destroy());
    backend.on("error", () => client.destroy());
    client.pipe(backend).pipe(client);
  });
  await new Promise((resolve) => relay.listen(port, host, resolve));
}
const proc = deployed
  ? null
  : spawn(
      process.platform === "win32"
        ? ".venv/Scripts/python.exe"
        : ".venv/bin/python",
      ["-m", "scripts.dev"],
      {
        env: {
          ...process.env,
          STATICWEB_LEGACY_TEST: "1",
          ADMIN_PORT: String(port),
          ALLOWED_HOSTS: host,
          ADMIN_USERNAME: "owner",
          ADMIN_PASSWORD_FILE: root + "/secret",
          DATA_DIR: root + "/private",
          RELEASE_DIR: root + "/public",
        },
        stdio: "inherit",
        windowsHide: true,
      },
    );
const b = await chromium.launch();
console.log(dest, url, b.version());
try {
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(url)).ok) break;
    } catch {
      await new Promise((r) => setTimeout(r, 100));
    }
  }
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  ctx.setDefaultTimeout(15000);
  const errors = [];
  p.on("pageerror", (e) => {
    console.error(e.message);
    errors.push(e.message);
  });
  p.on("response", (r) => {
    if (r.status() >= 400) console.log(r.status(), r.url().split("?")[0]);
  });
  const btn = (text, page = p) =>
    page.getByRole("button", { name: text, exact: true });
  await p.goto(url);
  if (!deployed && url !== local)
    assert.equal(await p.evaluate(() => window.isSecureContext), false);
  await p.getByLabel("用户名").fill("owner");
  await p.getByLabel("密码").fill(password);
  await btn("登录").click();
  await btn("使用示例站").click();
  const frame = p.frameLocator('iframe[title="设计画布"]');
  await frame.locator("#portrait").evaluate((i) => i.decode());
  await btn("页面根节点").waitFor({ timeout: 5000 });
  await p.screenshot({ path: dest + "/desktop.png" });
  await btn("页面").click();
  await btn("文章与集合").click();
  await p.getByLabel("文章标题").fill("山谷漫步");
  await p.getByLabel("文章标识").fill("valley");
  await p.getByLabel("正文", { exact: true }).fill("雾气从松林间升起。");
  await p.getByLabel("文章状态").selectOption("published");
  await btn("保存内容").click();
  await p.getByText("内容已保存").waitFor();
  await btn("关闭").click();
  await btn("资源").click();

  await p
    .locator("input[type=file]")
    .first()
    .setInputFiles("contracts/forest.png");
  await p.getByText("上传完成", { exact: true }).waitFor();
  await btn("结构").click();
  const text = async (page, value) => {
    await page.locator("textarea").first().fill(value);
    await page.locator("textarea").first().blur();
  };
  await text(p, "第一个版本");
  let resume, started;
  const signal = new Promise((r) => (started = r));
  const pending = new Promise((r) => (resume = r));
  await p.route(
    "**/document",
    async (route) => {
      if (route.request().method() !== "PUT") return route.continue();
      const response = await route.fetch();
      started();
      await pending;
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  await btn("保存").click();
  await signal;
  await text(p, "保存中继续输入");
  resume();
  await p.getByText("已保存", { exact: true }).waitFor();
  await p.reload();
  await frame.getByText("保存中继续输入").waitFor();
  await p.locator("header select").first().selectOption({ label: "关于" });
  await frame.locator("#heading_about").waitFor();
  await text(p, "我的故事");
  await btn("保存").click();
  await p.getByText("已保存", { exact: true }).waitFor();
  const q = await ctx.newPage();
  await q.goto(url);
  await q.locator("header select").first().selectOption({ label: "关于" });
  await q.frameLocator("iframe").locator("#heading_about").waitFor();
  await text(q, "保留本地");
  await text(p, "远端新稿");
  await btn("保存").click();
  await p.getByText("已保存", { exact: true }).waitFor();
  await btn("保存", q).click();
  await q.getByText("冲突", { exact: true }).waitFor();
  assert.equal(await q.locator("textarea").first().inputValue(), "保留本地");
  await q.close();
  await p.reload();
  await p.setViewportSize({ width: 390, height: 844 });
  await frame.locator("img").evaluate((i) => i.decode());
  await p.screenshot({ path: dest + "/mobile.png" });
  const icons = p.locator("header .tools button svg");
  assert.equal(await icons.count(), 5);
  for (const icon of await icons.all())
    assert.ok(await icon.isVisible(), "手机工具栏图标不可见");
  assert.deepEqual(errors, []);
  await checkPreview(p, btn, ctx, dest);
  await verifyEditor(ctx, url);
  proc?.kill();
  const server = spawn(
    process.platform === "win32"
      ? ".venv/Scripts/python.exe"
      : ".venv/bin/python",
    ["-m", "tests.export_check", dest + "/site.zip"],
    { windowsHide: true },
  );
  try {
    const port = await new Promise((resolve, reject) => {
      server.stdout.once("data", (b) => resolve(Number(b.toString())));
      server.once("exit", () => reject(Error("ZIP 服务退出")));
    });
    const offline = await b.newPage({ javaScriptEnabled: false });
    await offline.route("**/*", (route) => route.continue());
    const failures = [];
    offline.on("response", (r) => {
      if (!r.ok() || r.url().includes("/api/"))
        failures.push([r.status(), r.url()]);
    });
    await offline.goto("http://127.0.0.1:" + port);
    await offline.locator("img").evaluate((i) => i.decode());
    await offline.locator("a").click();
    await offline.getByText("远端新稿").waitFor();
    await offline.locator("a").click();
    await offline.getByText("保存中继续输入").waitFor();
    await offline.goto("http://127.0.0.1:" + port + "/articles/");
    await offline.getByText("山谷漫步").click();
    await offline.getByText("雾气从松林间升起。").waitFor();
    await offline.getByText("返回文章").click();
    assert.deepEqual(failures, []);
    console.log("ZIP offline OK");
  } finally {
    server.kill();
  }
  console.log(
    "login, sample, upload, delayed save, reload, second page, conflict OK",
  );
} finally {
  await b.close();
  relay?.close();
  proc?.kill();
}
