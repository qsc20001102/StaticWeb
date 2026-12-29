import { spawn } from "node:child_process";
import { chromium } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { mkdtempSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import net from "node:net";
import assert from "node:assert/strict";
const root = mkdtempSync(join(tmpdir(), "sw-e2e-")),
  dest = "artifacts/knowledge/" + Date.now();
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
  const ctx = await b.newContext({ viewport: { width: 1536, height: 1024 } });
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
  const shot = async (page, name) => {
    await page.mouse.move(0, 0);
    await page.waitForTimeout(210);
    await page.evaluate(() => document.fonts.ready);
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      name,
    );
    await page.screenshot({ path: dest + "/" + name + ".png" });
  };
  p.on("console", (m) => {
    if (["error", "warning"].includes(m.type()))
      errors.push(m.text().slice(0, 160));
  });
  await p.getByRole("heading", { name: "文章管理" }).waitFor();
  assert.match(await p.title(), /知识站管理/);
  assert.equal(await p.locator("iframe,vite-error-overlay").count(), 0);
  await shot(p, "empty");
  const examples = [
    [
      "从零搭建个人博客（StaticWeb 实战）",
      "build-blog-with-staticweb",
      "项目实践",
      "博客，Vue，StaticWeb",
      "从准备第一篇文章开始，梳理目录、图片与静态发布的关系。",
    ],
    [
      "常用的学习工具与工作流",
      "learning-tools-and-workflow",
      "工具推荐",
      "工具，工作流，效率",
      "一份还在整理中的工具清单。",
    ],
    [
      "Markdown 高效写作技巧",
      "markdown-writing-tips",
      "写作工具",
      "Markdown，写作，效率",
      "把格式交给约定，写作时专注于结构。整理几种在长文中常用的标题、列表和引用写法。",
    ],
    [
      "搭建个人知识库的实践过程",
      "build-a-personal-knowledge-base",
      "实践记录",
      "知识库，工具，实践",
      "怎样让读过的资料在下一次需要时真正派上用场？我从一次具体的查询开始，重新组织了笔记。",
    ],
    [
      "怎样整理读书笔记",
      "how-to-organize-reading-notes",
      "学习方法",
      "读书，笔记，方法论",
      "读完一章，试着用自己的话回答一个问题。隔一周再读这些回答，就能发现哪些地方还需要回到原文。",
    ],
  ];
  await btn("分类标签").click();
  for (const [label, names] of [
    ["分类", examples.map((x) => x[2])],
    ["标签", examples.flatMap((x) => x[3].split("，"))],
  ]) {
    for (const name of new Set(names)) {
      await p.getByLabel("新" + label).fill(name);
      await btn("新增" + label).click();
      await btn("删除" + label + " · " + name).waitFor();
    }
  }
  await shot(p, "terms");
  await btn("文章管理").click();
  for (const [title, file, cat, tags, body] of examples) {
    await p
      .locator('input[accept=".md"]')
      .first()
      .setInputFiles({
        name: file + ".md",
        mimeType: "text/markdown",
        buffer: Buffer.from(
          "# " +
            title +
            "\n\n" +
            body +
            "\n\n## 实践\n\n**先写问题**，再找答案。" +
            (title === examples.at(-1)[0]
              ? "\n\n![森林](./图片/forest.png)\n\n[文内链接](#section-1)\n\n```mermaid\n" +
                readFileSync("tests/flowchart.mmd", "utf8") +
                "\n```"
              : ""),
        ),
      });
    await p.getByRole("dialog").getByText(title, { exact: true }).waitFor();
    await p.getByLabel("文章分类").selectOption({ label: cat });
    for (const name of tags.split("，"))
      await btn(name, p.getByRole("dialog")).click();
    if (file === "learning-tools-and-workflow")
      await p.getByLabel("发布时间").fill("2020-01-02T10:30");
    await btn("保存设置").click();
    await p.getByRole("dialog").waitFor({ state: "detached" });
    if (file !== "learning-tools-and-workflow") {
      const row = p.locator(".row").filter({ hasText: title });
      await btn("未发布", row).click();
      await btn("已发布", row).waitFor();
    }
  }
  const hiddenTitle = examples[1][0];
  const hiddenRow = p.locator(".row").filter({ hasText: hiddenTitle });
  await btn("未发布", hiddenRow).click();
  await btn("已发布", hiddenRow).waitFor();
  await hiddenRow.getByText("2020-01-02 10:30:00").waitFor();
  await btn("隐藏文章 · " + hiddenTitle).click();
  await btn("显示文章 · " + hiddenTitle).waitFor();
  await p.reload();
  await btn("显示文章 · " + hiddenTitle).waitFor();
  await btn("复制链接 · " + hiddenTitle).click();
  await p.getByText("文章链接已复制").waitFor();
  await btn("站点属性").click();
  assert.equal(
    await p.getByLabel("文章链接地址").getAttribute("placeholder"),
    url,
  );
  await p.getByLabel("文章链接地址").fill("https://example.org/blog/");
  await p.getByLabel("站点标题").fill("知识手记");
  await p.getByLabel("站点简介").fill("记录学习、思考与实践。");
  await p.getByLabel("ICP备案号").fill("备案号示例");
  await p.getByLabel("站点图标").setInputFiles("contracts/forest.png");
  await btn("保存站点属性").click();
  await p.getByText("站点属性已保存").waitFor();
  await p.reload();
  await btn("站点属性").click();
  assert.equal(
    await p.getByLabel("文章链接地址").inputValue(),
    "https://example.org/blog",
  );
  await shot(p, "link-base");
  await btn("菜单配置").click();
  await btn("添加主菜单").click();
  await p.getByLabel("主菜单名称").last().fill("专题");
  await btn("添加子菜单").last().click();
  await p.getByLabel("子菜单名称").fill("读书笔记");
  const data = await (await ctx.request.get(url + "/api/knowledge")).json();
  const path = "/articles/" + data.articles[0].slug + "/";
  const hiddenSlug = data.articles.find((a) => a.title === hiddenTitle).slug;
  assert.ok(data.articles.find((a) => a.title === hiddenTitle).hidden);
  await p.getByLabel("子菜单目标").selectOption(path);
  for (const [name, label] of [
    ["学习", "分类 · 学习方法"],
    ["笔记集", "标签 · 笔记"],
  ]) {
    await btn("添加主菜单").click();
    await p.getByLabel("主菜单名称").last().fill(name);
    await p.getByLabel("主菜单目标").last().selectOption({ label });
  }
  await btn("保存菜单").click();
  await p.getByText("菜单已保存").waitFor();
  await shot(p, "menu");
  await btn("分类标签").click();
  assert.equal(await p.locator(".row").count(), 0);
  await btn("文章管理").click();
  await btn("附件 · 怎样整理读书笔记").click();
  await p.locator("input[type=file]").setInputFiles("contracts/forest.png");
  await p.getByText("附件已上传").waitFor();
  await p.locator(".file img").evaluate((img) => img.decode());
  await shot(p, "files");
  await btn("文章管理").click();
  await shot(p, "admin");
  await p.locator(".name").filter({ hasText: "怎样整理读书笔记" }).click();
  await p.locator("pre").filter({ hasText: "**先写问题**" }).waitFor();
  await shot(p, "source");
  await btn("关闭").click();
  p.once("dialog", (d) => d.dismiss());
  await btn("删除文章 · 怎样整理读书笔记").click();
  await p.setViewportSize({ width: 390, height: 844 });
  await shot(p, "admin-mobile");
  await btn("管理 · 怎样整理读书笔记").click();
  await shot(p, "meta-mobile");
  await btn("关闭").click();
  await btn("发布管理").click();
  await btn("构建预览").click();
  const frame = p.frameLocator("iframe");
  await frame.getByRole("heading", { name: "知识手记" }).waitFor();
  assert.equal(await frame.locator("script").count(), 0);
  await p.getByLabel("预览页面").selectOption(path);
  await frame.locator(".prose img").evaluate((i) => i.decode());
  await shot(p, "preview-mobile");
  await p.setViewportSize({ width: 1536, height: 1024 });
  await btn("发布此版本").click();
  await p.getByLabel("版本号").fill("V1.0.0");
  await p.getByLabel("修改说明").fill("文章与索引");
  await btn("确认发布").click();
  await p.getByText("发布成功").waitFor();
  await btn("关闭").click();
  await btn("关闭预览").click();
  await btn("发布管理").click();
  await btn("构建预览").click();
  await btn("发布此版本").click();
  await btn("确认发布").click();
  await p.getByText("发布成功").waitFor();
  p.once("dialog", (d) => d.accept());
  await btn("回滚").click();
  await p.getByText("已回滚").waitFor();
  await p.getByText("文章与索引").waitFor();
  await shot(p, "releases");
  assert.equal(await p.locator(".history .online").count(), 1);
  await p.setViewportSize({ width: 390, height: 844 });
  await p.locator(".history").scrollIntoViewIfNeeded();
  await shot(p, "versions-mobile");
  await p.setViewportSize({ width: 1536, height: 1024 });
  p.once("dialog", (d) => d.accept());
  await btn("删除版本").click();
  await p.getByText("已删除历史版本").waitFor();
  const download = p.waitForEvent("download");
  await btn("导出 ZIP").last().click();
  await (await download).saveAs(dest + "/site.zip");
  proc?.kill();
  const server = spawn(
    process.platform === "win32"
      ? ".venv/Scripts/python.exe"
      : ".venv/bin/python",
    ["-m", "tests.export_check", dest + "/site.zip"],
    { windowsHide: true, stdio: ["ignore", "pipe", "inherit"] },
  );
  try {
    const port = await new Promise((resolve, reject) => {
      server.stdout.once("data", (b) => resolve(Number(b.toString())));
      server.once("exit", () => reject(Error("ZIP 服务退出")));
    });
    const offline = "http://127.0.0.1:" + port + "/";
    const page = await ctx.newPage();
    page.on("console", (m) => {
      if (["error", "warning"].includes(m.type()))
        errors.push(m.text().slice(0, 160));
    });
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("response", (r) => {
      if ((!r.ok() && r.status() !== 304) || r.url().includes("/api/"))
        errors.push(r.url());
    });
    for (const root of [
      offline,
      ...(process.env.TEST_READER ? [process.env.TEST_READER] : []),
    ]) {
      await page.goto(root + "articles/" + hiddenSlug + "/index.html");
      await page
        .getByRole("heading", { name: hiddenTitle, exact: true })
        .waitFor();
      await page.goto(root);
      assert.ok(!(await page.content()).includes(hiddenSlug));
      const clock = await page.locator("#clock").textContent();
      await page.waitForFunction(
        (old) => document.querySelector("#clock").textContent !== old,
        clock,
      );

      assert.equal(await page.title(), "知识手记");
      assert.equal(await page.locator("article").count(), 4);
      await page.waitForTimeout(350);
      await shot(page, "reader");
      for (const name of ["学习", "笔记集"]) {
        await page.getByRole("link", { name, exact: true }).click();
        assert.equal(await page.locator("article").count(), 1);
        await page.getByText("返回全部文章").click();
      }
      await btn("学习方法", page).click();
      assert.equal(await page.locator("article:visible").count(), 1);
      await btn("全部", page).click();
      await page.locator("input").fill("Markdown");
      assert.equal(await page.locator("article:visible").count(), 1);
      await page.keyboard.press("Escape");
      await page.getByText("# 方法论").click();
      assert.equal(await page.locator("article:visible").count(), 1);
      await btn("全部", page).click();
      await page.setViewportSize({ width: 390, height: 844 });
      await page.waitForTimeout(350);
      await shot(page, "reader-mobile");
      await page.getByText("专题").click();
      await page.getByRole("link", { name: "读书笔记", exact: true }).click();
      await page.locator(".prose img").evaluate((i) => i.decode());
      await page.getByText("先写问题", { exact: true }).waitFor();
      await shot(page, "detail-mobile");
      await page.locator(".toc a").click();
      const popup = ctx.waitForEvent("page");
      await page.getByText("文内链接").click();
      const opened = await popup;
      await opened.waitForURL("**/index.html#section-1");
      await opened.close();
      assert.equal(await page.locator(".flowchart polyline").count(), 7);
      await page
        .locator(".flowchart")
        .screenshot({ path: dest + "/flow-mobile.png" });
      assert.equal(await page.locator("#attachments").count(), 0);
      const flow = page.locator(".flowchart");
      assert.ok(await flow.evaluate((el) => el.scrollWidth <= el.clientWidth));
      await flow.click();
      await page.locator(".expanded").waitFor();
      await flow.click();
      await page.locator(".prose img").click();
      await page.locator("#zoom[open]").waitFor();
      await shot(page, "zoom");
      await page.keyboard.press("Escape");
      await page.setViewportSize({ width: 1536, height: 1024 });
      await shot(page, "detail");
      await page.locator(".flowchart").screenshot({ path: dest + "/flow.png" });
      await btn("切换明暗主题", page).click();
      await page.locator("body.dark").waitFor();
      await btn("切换明暗主题", page).click();
      await page.getByText("返回首页").click();
      await page.setViewportSize({ width: 1536, height: 1024 });
    }
    const nojs = await b.newPage({ javaScriptEnabled: false });
    await nojs.route("**/*", (r) => r.continue());
    await nojs.goto(offline);
    await nojs.getByText("怎样整理读书笔记").click();
    await nojs.getByText("先写问题").waitFor();
    await nojs.locator(".flowchart svg").waitFor();
    assert.deepEqual(errors, []);
    console.log(
      "knowledge admin, files, responsive reader, two releases, rollback, ZIP with and without JS OK",
    );
  } finally {
    server.kill();
  }
} finally {
  await b.close();
  relay?.close();
  proc?.kill();
}
