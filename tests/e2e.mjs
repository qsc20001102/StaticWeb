import { spawn } from "node:child_process";
import { chromium } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { mkdtempSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import net from "node:net";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
const root = mkdtempSync(join(tmpdir(), "sw-e2e-")),
  dest = process.env.STATICWEB_EVIDENCE || "artifacts/knowledge/" + Date.now();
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
  await p.getByLabel("用户名").waitFor();
  await p.screenshot({ path: dest + "/login.png" });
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
  const code = 'const 文本 = "<tag> & 内容";\n  console.log(文本);\n';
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
                "\n```\n\n## 复习方法\n\n" +
                "用自己的话概括一次阅读的收获，再把疑问写在旁边。\n\n".repeat(
                  56,
                ) +
                "\n```js\n" +
                code +
                "```\n\n    second block\n\n" +
                "### 小结\n\n回顾问题。\n\n![湖景](sky.webp)"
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
  assert.ok(
    await p
      .getByRole("radio", { name: "自由切换" })
      .isChecked({ timeout: 1500 }),
  );
  await p.getByRole("radio", { name: "圆形" }).check();
  await p.getByLabel("站点图标").setInputFiles("contracts/forest.png");
  await btn("保存站点属性").click();
  await p.getByText("站点属性已保存").waitFor();
  await p.reload();
  await btn("站点属性").click();
  assert.equal(
    await p.getByLabel("文章链接地址").inputValue(),
    "https://example.org/blog",
  );
  assert.ok(await p.getByRole("radio", { name: "圆形" }).isChecked());
  await shot(p, "link-base");
  await p.getByRole("radio", { name: "暗", exact: true }).check();
  await shot(p, "dark-settings");
  await btn("菜单配置").click();
  await p.keyboard.press("Escape");
  assert.ok(
    await p.getByRole("radio", { name: "暗", exact: true }).isChecked(),
  );
  await p.getByRole("radio", { name: "自由切换" }).check();
  await p.setViewportSize({ width: 390, height: 844 });
  await p.locator(".appearance").scrollIntoViewIfNeeded();
  await shot(p, "appearance-mobile");
  await p.setViewportSize({ width: 1536, height: 1024 });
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
  await p.setViewportSize({ width: 320, height: 740 });
  await shot(p, "menu-compact");
  await p.setViewportSize({ width: 1536, height: 1024 });
  await btn("分类标签").click();
  assert.equal(await p.locator(".row").count(), 0);
  await btn("文章管理").click();
  await btn("附件管理").click();
  await shot(p, "folders");
  await btn("文章管理").click();
  await btn("附件 · 怎样整理读书笔记").click();
  await p
    .locator("input[type=file]")
    .setInputFiles([
      "contracts/forest.png",
      "packages/renderer/flight/sky.webp",
    ]);
  await p.getByText("附件已上传").waitFor();
  await p
    .locator(".file img")
    .first()
    .evaluate((img) => img.decode());
  await shot(p, "files");
  {
    const selectAll = p.getByRole("checkbox", { name: "全选", exact: true });
    assert.ok(await btn("批量下载").isDisabled());
    assert.ok(await btn("批量删除").isDisabled());
    const notes = ["摘录.txt", "读书笔记整理方法与复习计划.txt"];
    await p.locator("input[type=file]").setInputFiles(
      notes.map((name) => ({
        name,
        mimeType: "text/plain",
        buffer: Buffer.from(name),
      })),
    );
    await p.getByText("共 4 个", { exact: true }).waitFor();
    await selectAll.check();
    assert.equal(await p.locator(".file input:checked").count(), 4);
    await btn("批量删除").click();
    await p.getByRole("alertdialog", { name: "删除 4 个附件？" }).waitFor();
    await btn("取消").click();
    await btn("全部文件夹").click();
    await p.locator(".folder").filter({ hasText: "怎样整理读书笔记" }).click();
    assert.ok(await btn("批量删除").isDisabled());
    for (const name of notes) await p.getByLabel("选择 " + name).check();
    assert.ok(await selectAll.evaluate((el) => el.indeterminate));
    await p.getByText("附件已上传").waitFor({ state: "hidden" });
    await shot(p, "batch-files");
    const download = p.waitForEvent("download");
    await btn("批量下载").click();
    const zip = await download;
    assert.ok(zip.suggestedFilename().endsWith("-附件.zip"));
    await zip.saveAs(dest + "/attachments.zip");
    const bytes = readFileSync(dest + "/attachments.zip");
    for (const name of notes) assert.ok(bytes.includes(Buffer.from(name)));
    assert.ok(!bytes.includes(Buffer.from("forest.png")));
    await p.setViewportSize({ width: 390, height: 844 });
    await shot(p, "batch-files-mobile");
    await btn("批量删除").click();
    await p.getByRole("alertdialog", { name: "删除 2 个附件？" }).waitFor();
    await shot(p, "batch-confirm-mobile");
    await btn("取消").click();
    assert.equal(await p.locator(".file input:checked").count(), 2);
    await btn("批量删除").click();
    await btn("确认删除").click();
    await p.getByText("已删除 2 个附件").waitFor();
    assert.equal(await p.locator(".file").count(), 2);
    assert.ok(await btn("批量删除").isDisabled());
    await shot(p, "batch-deleted-mobile");
    await p.setViewportSize({ width: 320, height: 740 });
    await selectAll.check();
    await shot(p, "batch-compact");
    const images = p.waitForEvent("download");
    await btn("批量下载").click();
    const archive = await images;
    assert.equal(archive.suggestedFilename(), examples.at(-1)[1] + "-附件.zip");
    await archive.saveAs(dest + "/images.zip");
    const packed = readFileSync(dest + "/images.zip");
    for (const name of ["sky.webp", "forest.png"]) {
      assert.ok(packed.includes(Buffer.from(name)));
    }
    await p.setViewportSize({ width: 1536, height: 1024 });
  }

  if (!deployed) {
    // Exercise the exact build from the Worker, including JS outside the sandboxed preview.
    const locked = await b.newPage({ viewport: { width: 390, height: 844 } });
    locked.on("pageerror", (e) => errors.push(e.message));
    for (const [tone, shape, prior, radius] of [
      ["暗", "圆角", "light", "24%"],
      ["明", "方形", "dark", "0px"],
    ]) {
      await btn("站点属性").click();
      await p.getByRole("radio", { name: tone, exact: true }).check();
      await p.getByRole("radio", { name: shape, exact: true }).check();
      await btn("保存站点属性").click();
      await p.getByText("站点属性已保存").waitFor();
      await btn("发布管理").click();
      const queued = p.waitForResponse(
        (r) => r.url().endsWith("/api/knowledge/builds") && r.status() === 202,
      );
      await btn("构建预览").click();
      const { build_id } = await (await queued).json();
      const preview = p.frameLocator("iframe");
      await preview.locator(".brand img").waitFor();
      const scheme = tone === "暗" ? "dark" : "normal";
      assert.equal(
        await preview
          .locator("body")
          .evaluate((el) => getComputedStyle(el).colorScheme),
        scheme,
      );
      for (const route of [
        "/",
        path,
        "/category/" + data.terms.find((t) => t.name === "学习方法").id + "/",
      ]) {
        await locked.goto(
          pathToFileURL(
            join(
              root,
              "private",
              "builds",
              build_id,
              "dist",
              route,
              "index.html",
            ),
          ).href,
        );
        await locked.evaluate(
          (value) => localStorage.setItem("theme", value),
          prior,
        );
        await locked.reload();
        assert.equal(await locked.locator("#mode").count(), 0);
        assert.equal(
          await locked
            .locator("body")
            .evaluate((el) => getComputedStyle(el).colorScheme),
          scheme,
        );
        assert.equal(
          await locked
            .locator(".brand img")
            .evaluate((el) => getComputedStyle(el).borderRadius),
          radius,
        );
        assert.equal(
          await locked.evaluate(() => localStorage.getItem("theme")),
          prior,
        );
        if (route === path)
          await shot(locked, "locked-" + prior + "-preference");
        else {
          await locked.getByLabel("搜索文章").fill("Markdown");
        }
      }
      await btn("关闭预览").click();
    }
    await locked.close();
    await p.getByRole("radio", { name: "自由切换" }).check();
    await p.getByRole("radio", { name: "圆形" }).check();
    await btn("保存站点属性").click();
    await p.getByText("站点属性已保存").waitFor();
  }
  await btn("文章管理").click();
  const pinTitle = examples[0][0];
  await btn("置顶 · " + pinTitle).click();
  await btn("取消置顶 · " + pinTitle).waitFor();
  await p.reload();
  await btn("取消置顶 · " + pinTitle).waitFor();
  assert.ok(
    (await p.locator(".row .name").first().innerText()).includes(pinTitle),
  );
  await shot(p, "admin");
  await p.keyboard.press("/");
  assert.ok(
    await p
      .getByLabel("搜索文章")
      .evaluate((el) => el === document.activeElement),
  );
  await p.keyboard.type("Markdown");
  await p.waitForFunction(
    () => document.querySelectorAll(".row .name").length === 1,
  );
  assert.equal(await p.locator(".row .name").count(), 1);
  await p.getByLabel("搜索文章").fill("");
  await p.locator(".name").filter({ hasText: "怎样整理读书笔记" }).click();
  await p.locator("pre").filter({ hasText: "**先写问题**" }).waitFor();
  await shot(p, "source");
  await btn("关闭").click();
  await btn("更多操作 · 怎样整理读书笔记").click();
  await btn("删除文章 · 怎样整理读书笔记").click();
  await shot(p, "confirm");
  await btn("取消").click();
  await p.setViewportSize({ width: 390, height: 844 });
  await shot(p, "admin-mobile");
  await btn("取消置顶 · " + pinTitle).click();
  await btn("置顶 · " + pinTitle).click();
  await btn("取消置顶 · " + pinTitle).waitFor();
  await btn("管理 · 怎样整理读书笔记").click();
  await shot(p, "meta-mobile");
  await btn("关闭").click();
  await btn("发布管理").click();
  const track = p.getByRole("progressbar", { name: "构建进度" });
  await btn("构建预览").click();
  await track.waitFor();
  assert.equal(await track.getAttribute("aria-valuemax"), "5");
  await p.keyboard.press("Escape");
  await shot(p, "build-mobile");
  const frame = p.frameLocator("iframe");
  await frame.getByRole("heading", { name: "知识手记" }).waitFor();
  assert.equal(await track.count(), 0);
  assert.equal(await frame.locator("script").count(), 0);
  await frame.locator("#pig img").evaluate((el) => el.decode());
  for (const selector of [".sky", "article .sprite"]) {
    assert.ok(
      await frame
        .locator(selector)
        .first()
        .evaluate((el) =>
          getComputedStyle(el).backgroundImage.includes(
            "data:image/webp;base64,",
          ),
        ),
    );
  }
  await p.getByLabel("预览页面").selectOption(path);
  await frame
    .locator(".prose img")
    .first()
    .evaluate((i) => i.decode());
  assert.ok(
    await frame
      .locator(".prose img")
      .evaluateAll(
        (imgs) =>
          imgs.length === 2 &&
          imgs.every(
            (i) =>
              i.src.startsWith("data:image/webp;") &&
              !i.srcset &&
              !i.dataset.original,
          ),
      ),
  );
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
  await track.waitFor();
  await shot(p, "build-desktop");
  await btn("发布此版本").click();
  await btn("确认发布").click();
  await p.getByText("发布成功").waitFor();
  await btn("回滚").click();
  await btn("确认回滚").click();
  await p.getByText("已回滚").waitFor();
  await p.getByText("文章与索引").waitFor();
  await shot(p, "releases");
  assert.equal(await p.locator(".history .online").count(), 1);
  await p.setViewportSize({ width: 390, height: 844 });
  await p.locator(".history").scrollIntoViewIfNeeded();
  await shot(p, "versions-mobile");
  await p.setViewportSize({ width: 1536, height: 1024 });
  await btn("删除版本").click();
  await btn("确认删除").click();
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
      for (const [width, dpr, chosen] of [
        [390, 1, 480],
        [390, 2, 960],
        [1536, 1, 960],
        [1536, 2, 1448],
      ]) {
        const probe = await b.newPage({
          viewport: { width, height: 844 },
          deviceScaleFactor: dpr,
        });
        probe.setDefaultTimeout(12000);
        const requests = [];
        probe.on("pageerror", (e) => errors.push(e.message));
        probe.on("request", (r) => {
          if (r.resourceType() === "image") requests.push(r.url());
        });
        await probe.goto(root + path.slice(1) + "index.html");
        const first = probe.locator(".prose img").first();
        const last = probe.locator(".prose img").last();
        await first.evaluate((i) => i.decode());
        const [photo, lake] = await probe
          .locator(".prose img")
          .evaluateAll((imgs) =>
            imgs.map((i) => ({
              original: new URL(i.dataset.original, location.href).href,
              current: i.currentSrc,
              choices: i.srcset.split(", ").map((pair) => {
                const [url, w] = pair.split(" ");
                return [new URL(url, location.href).href, parseInt(w)];
              }),
            })),
          );
        assert.ok(photo.current.endsWith(".webp"));
        assert.equal(
          photo.choices.find(([url]) => url === photo.current)?.[1],
          chosen,
        );
        assert.ok(
          !requests.includes(photo.original) &&
            !requests.includes(lake.original),
        );
        assert.ok(
          lake.choices.length &&
            !lake.choices.some(([url]) => requests.includes(url)),
        );
        await last.scrollIntoViewIfNeeded();
        await last.evaluate((i) => i.decode());
        assert.ok(lake.choices.some(([url]) => requests.includes(url)));
        assert.ok(!requests.includes(lake.original));
        await first.focus();
        await first.press("Enter");
        await probe.waitForFunction(
          (url) =>
            document.querySelector("#zoom[open] img")?.currentSrc === url,
          photo.original,
        );
        await probe.locator("#zoom img").evaluate((i) => i.decode());
        assert.equal(
          requests.filter((url) => url === photo.original).length,
          1,
        );
        assert.equal(
          await probe.locator("#zoom img").evaluate((i) => i.naturalWidth),
          1448,
        );
        console.log(
          "responsive, lazy and original OK",
          width,
          dpr,
          chosen,
          await probe.evaluate(
            (url) => performance.getEntriesByName(url)[0]?.encodedBodySize,
            photo.current,
          ),
        );
        await probe.close();
      }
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
      assert.equal(
        await page.locator("article h2 a").first().textContent(),
        pinTitle,
      );
      assert.equal(await page.locator("article .pinned").count(), 1);
      assert.equal(await page.locator(".intro #pig img").count(), 1);
      await page.locator("#pig img").evaluate((img) => img.decode());
      assert.equal(await page.locator("article .sprite").count(), 4);
      assert.ok(
        await page
          .locator(".sky")
          .evaluate((el) =>
            getComputedStyle(el).backgroundImage.includes(".webp"),
          ),
      );
      await page.locator("#pig").click();
      assert.ok(
        await page
          .locator("#pig img")
          .evaluate((el) => el.getAnimations().length > 0),
      );
      assert.equal(await page.locator("header input[type=search]").count(), 1);
      assert.equal(
        await page
          .locator(".filters button")
          .first()
          .getAttribute("data-count"),
        "04",
      );
      assert.equal(await page.locator("article .meta").count(), 4);
      const chips = page.locator(".filters button");
      assert.deepEqual(
        new Set(await chips.allTextContents()),
        new Set([
          "全部",
          ...examples
            .filter((x) => x[0] !== hiddenTitle)
            .flatMap((x) => x[3].split("，")),
        ]),
      );
      await shot(page, "reader");
      await btn("切换明暗主题", page).click();
      await shot(page, "reader-dark");
      await btn("切换明暗主题", page).click();
      for (const name of ["学习", "笔记集"]) {
        await page.getByRole("link", { name, exact: true }).click();
        assert.equal(await page.locator("article").count(), 1);
        assert.equal(await chips.first().getAttribute("data-count"), "01");
        assert.deepEqual(await chips.allTextContents(), [
          "全部",
          "读书",
          "笔记",
          "方法论",
        ]);
        await btn("笔记", page).click();
        assert.equal(await page.locator("article:visible").count(), 1);
        await page.getByText("返回全部文章").click();
      }
      await btn("方法论", page).click();
      assert.equal(await page.locator("article:visible").count(), 1);
      await page.waitForFunction(() => {
        const marker = document.querySelector("#glide").getBoundingClientRect();
        const button = document
          .querySelector('.filters [aria-pressed="true"]')
          .getBoundingClientRect();
        return (
          Math.abs(marker.left - button.left) < 1 &&
          Math.abs(marker.width - button.width) < 1
        );
      });
      await btn("全部", page).click();
      await page.getByLabel("搜索文章").fill("Markdown");
      assert.equal(await page.locator("article:visible").count(), 1);
      await page.keyboard.press("Escape");
      await page.getByText("# 方法论").click();
      assert.equal(await page.locator("article:visible").count(), 1);
      await btn("全部", page).click();
      await page.setViewportSize({ width: 390, height: 844 });
      await page.waitForTimeout(350);
      const intro = await page.locator(".intro").boundingBox();
      const search = await page.getByLabel("搜索文章").boundingBox();
      assert.ok(search.y + search.height <= intro.y);
      await shot(page, "reader-mobile");
      await page.getByLabel("搜索文章").click();
      await page.getByLabel("搜索文章").fill("Markdown");
      assert.equal(await page.locator("article:visible").count(), 1);
      await page.keyboard.press("Escape");
      await page.evaluate(() => window.scrollTo(0, 300));
      await page.waitForFunction(() =>
        document.body.classList.contains("past"),
      );
      await page.waitForFunction(
        () =>
          Math.abs(
            document.querySelector(".rail").getBoundingClientRect().top -
              document.querySelector("header").offsetHeight,
          ) < 1,
      );
      await btn("回到顶部", page).click();
      await page.waitForFunction(() => scrollY === 0);
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.locator("#pig").click();
      assert.equal(
        await page
          .locator("#pig img")
          .evaluate((el) => el.getAnimations().length),
        0,
      );
      await page.emulateMedia({ reducedMotion: "no-preference" });
      const menu = btn("切换导航", page);
      assert.equal(await menu.getAttribute("aria-expanded"), "false");
      assert.equal(await page.locator("nav").isVisible(), false);
      await menu.click();
      await page.keyboard.press("Escape");
      assert.equal(await menu.getAttribute("aria-expanded"), "false");
      assert.ok(
        await page
          .locator(".filters")
          .evaluate((el) => el.scrollWidth > el.clientWidth),
      );
      const slider = page.getByRole("slider", { name: "横向滚动标签" });
      await slider.press("End");
      await page.waitForFunction(
        () => document.querySelector(".filters").scrollLeft > 0,
      );
      await slider.press("Home");
      await page.waitForFunction(
        () => document.querySelector(".filters").scrollLeft === 0,
      );
      await chips.last().click();
      await page.waitForFunction(() => {
        const s = document.querySelector(".filters").getBoundingClientRect();
        const b = document
          .querySelector('.filters [aria-pressed="true"]')
          .getBoundingClientRect();
        return b.left >= s.left - 1 && b.right <= s.right + 1;
      });
      await page.waitForFunction(
        () => document.querySelector(".tag-scroll").valueAsNumber > 0,
      );
      assert.ok(
        await page.locator(".filters").evaluate((el) => el.scrollLeft > 0),
      );
      await menu.click();
      await page.getByText("专题").click();
      await shot(page, "reader-menu");
      await page.getByRole("link", { name: "读书笔记", exact: true }).click();
      await page
        .locator(".prose img")
        .first()
        .evaluate((i) => i.decode());
      await page.getByText("先写问题", { exact: true }).waitFor();
      await shot(page, "detail-mobile");
      const linkButton = btn("复制当前文章链接", page);
      const toTop = btn("回到顶部", page);
      assert.ok(await toTop.isVisible());
      assert.equal(
        await page
          .locator(".brand img")
          .evaluate((el) => getComputedStyle(el).borderRadius),
        "50%",
      );
      assert.equal(await btn("复制代码", page).count(), 2);
      const active = page.locator('.toc a[aria-current="location"]');
      assert.equal(await active.textContent(), "实践");
      assert.equal(await page.locator("[data-number]").count(), 0);
      assert.equal(await page.locator("#section-1").textContent(), "实践");
      for (const selector of [".toc a", ".prose [id^=section-]"]) {
        assert.ok(
          await page
            .locator(selector)
            .evaluateAll(
              (nodes) =>
                nodes.length > 0 &&
                nodes.every(
                  (el) => getComputedStyle(el, "::before").content === "none",
                ),
            ),
        );
      }
      await page.locator(".toc a").nth(1).click();
      await page.locator('.toc a[aria-current][href="#section-2"]').waitFor();
      await shot(page, "outline-mobile");
      if (root === offline) {
        await ctx.grantPermissions(["clipboard-read", "clipboard-write"], {
          origin: new URL(root).origin,
        });
        await linkButton.click();
        await page.getByText("链接已复制", { exact: true }).waitFor();
        assert.equal(
          await page.evaluate(() => navigator.clipboard.readText()),
          page.url().split("#")[0],
        );
        await btn("复制代码", page).first().click();
        await page.getByText("已复制", { exact: true }).waitFor();
        assert.equal(
          (
            await page.evaluate(() => navigator.clipboard.readText())
          ).replaceAll("\r\n", "\n"),
          code,
        );
        await shot(page, "code-mobile");
      }
      await toTop.click();
      await page.waitForFunction(() => scrollY === 0);
      await page.locator(".toc a").first().click();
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
      await page.locator(".prose img").first().click();
      await page.locator("#zoom[open]").waitFor();
      await page.waitForFunction(
        () => document.querySelector("#zoom img").naturalWidth === 1448,
      );
      await page.locator("#zoom img").evaluate((i) => i.decode());
      await shot(page, "zoom");
      await page.keyboard.press("Escape");
      await page.setViewportSize({ width: 1536, height: 1024 });
      await page.evaluate(() =>
        window.scrollTo({ top: 0, behavior: "instant" }),
      );
      assert.equal(await page.locator("[data-number]").count(), 0);
      await shot(page, "detail-desktop");
      const tocBox = await page.locator(".toc").boundingBox();
      const detailBox = await page.locator(".detail").boundingBox();
      assert.ok(tocBox.x + tocBox.width <= detailBox.x);
      await page
        .locator("#section-2")
        .evaluate((el) => el.scrollIntoView({ behavior: "instant" }));
      await page.locator('.toc a[aria-current][href="#section-2"]').waitFor();
      await shot(page, "detail");
      await page.evaluate(() =>
        window.scrollTo({
          top: document.body.scrollHeight,
          behavior: "instant",
        }),
      );
      await page.locator('.toc a[aria-current][href="#section-3"]').waitFor();
      await page.evaluate(() =>
        window.scrollTo({ top: 0, behavior: "instant" }),
      );
      await page.locator('.toc a[aria-current][href="#section-1"]').waitFor();
      await page.locator(".flowchart").screenshot({ path: dest + "/flow.png" });
      await btn("切换明暗主题", page).click();
      await page.locator("body.dark").waitFor();
      await btn("切换明暗主题", page).click();
      await page.getByText("返回首页").click();
      await page.setViewportSize({ width: 1536, height: 1024 });
    }
    const http = await b.newPage();
    // IPv4-mapped loopback reaches the ZIP server without granting a secure context.
    const response = await http.goto(
      "http://[::ffff:127.0.0.1]:" + port + path + "index.html",
    );
    assert.ok(response.ok());
    assert.equal(await http.evaluate(() => isSecureContext), false);
    await btn("复制代码", http).last().click();
    await http.getByText("已复制", { exact: true }).waitFor();
    if (!page.url().startsWith(offline)) await page.goto(offline);
    await page.bringToFront();
    assert.equal(
      (await page.evaluate(() => navigator.clipboard.readText())).replaceAll(
        "\r\n",
        "\n",
      ),
      "second block\n",
    );
    await http.close();
    const nojs = await b.newPage({ javaScriptEnabled: false });
    await nojs.route("**/*", (r) => r.continue());
    await nojs.goto(offline);
    await nojs.setViewportSize({ width: 390, height: 844 });
    // Let Chromium finish switching the responsive backgrounds after resize.
    await nojs.waitForLoadState("networkidle");
    assert.ok(await nojs.locator("nav").isVisible());
    assert.equal(await nojs.locator("#menu-toggle").isVisible(), false);
    await nojs.getByText("专题").click();
    assert.ok(
      await nojs
        .getByRole("link", { name: "读书笔记", exact: true })
        .isVisible(),
    );
    await nojs.getByText("专题").click();
    await nojs.getByText("怎样整理读书笔记").click();
    await nojs.getByText("先写问题").waitFor();
    await nojs.locator(".flowchart svg").waitFor();
    await nojs
      .locator(".prose img")
      .first()
      .evaluate((i) => i.decode());
    assert.ok(await nojs.locator(".back").isVisible());
    assert.equal(await nojs.locator(".reading-tools").isVisible(), false);
    assert.equal(await nojs.locator(".prose pre code").count(), 2);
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
