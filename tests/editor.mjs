import assert from "node:assert/strict";
import fs from "node:fs";
export async function verifyEditor(ctx, url) {
  const dest = "artifacts/T03/" + Date.now();
  fs.mkdirSync(dest, { recursive: true });
  console.log(dest);
  for (const [width, dpr] of [
    [1440, 1],
    [390, 1],
    [1440, 2],
  ]) {
    const device =
      dpr === 1
        ? ctx
        : await ctx.browser().newContext({
            deviceScaleFactor: dpr,
            storageState: await ctx.storageState(),
          });
    const page = await device.newPage();
    await page.setViewportSize({ width, height: 900 });
    page.setDefaultTimeout(8500);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => {
      if (["warning", "error"].includes(m.type())) errors.push(m.text());
    });
    await page.goto(url);
    const f = page.frameLocator("iframe");
    await f.locator("#portrait").evaluate((i) => i.decode());
    if (width === 390) await page.getByText("导航", { exact: true }).click();
    await page
      .getByRole("button", { name: "页面根节点", exact: true })
      .waitFor();
    await page.getByText("组件", { exact: true }).click();
    await page.getByRole("button", { name: "弹性布局", exact: true }).waitFor();
    await page.getByRole("button", { name: "集合列表", exact: true }).waitFor();
    await page.screenshot({
      path: dest + `/components-${width}-dpr${dpr}.png`,
    });
    await page.getByText("结构", { exact: true }).click();
    await page.locator('[data-node="intro"]').click();
    if (width === 390) await page.getByText("属性", { exact: true }).click();
    const state = page.getByLabel("样式状态");
    const direction = page.getByLabel("排列");
    await state.selectOption({ label: "鼠标悬停" });
    await direction.selectOption({ label: "纵向" });
    assert.equal(await state.inputValue(), "hover");
    assert.equal(await direction.inputValue(), "column");
    await page.screenshot({
      path: dest + `/properties-${width}-dpr${dpr}.png`,
    });
    await page.getByRole("button", { name: "撤销" }).click();
    await state.selectOption({ label: "默认" });
    if (width === 390) await page.getByText("画布", { exact: true }).click();
    await page.screenshot({
      path: dest + "/editor-" + width + "-dpr" + dpr + ".png",
    });
    if (width === 1440) {
      for (const zoom of ["0.5", "1", "1.5"]) {
        await page.getByLabel("缩放").selectOption(zoom);
        await page.getByText("组件", { exact: true }).click();
        if (zoom === "1.5")
          await page.locator("main").evaluate((el) => (el.scrollTop = 60));
        const src = page.getByRole("button", { name: "分割线", exact: true });
        const start = await src.boundingBox();
        const target = await f.locator("#portrait").boundingBox();
        await page.mouse.move(start.x + 10, start.y + 12);
        await page.mouse.down();
        await page.mouse.move(target.x + 10, target.y + 8, { steps: 16 });
        await page.mouse.move(target.x + 14, target.y + 9);
        await page.mouse.up();
        await f.locator("#intro>hr").waitFor({ state: "attached" });
        await page.getByRole("button", { name: "撤销" }).click();
        await f.locator("#intro>hr").waitFor({ state: "detached" });
      }
      const dragItem = page.getByRole("button", {
        name: "分割线",
        exact: true,
      });
      await page.getByText("组件", { exact: true }).click();
      const dragBox = await dragItem.boundingBox();
      const stage = page.locator("main");
      await stage.evaluate((el) => (el.scrollTop = 0));
      const rect = await stage.boundingBox();
      await page.mouse.move(dragBox.x + 5, dragBox.y + 5);
      await page.mouse.down();
      await page.mouse.move(rect.x + 100, rect.y + rect.height - 16, {
        steps: 14,
      });
      for (let x = 110; x <= 330; x += 8)
        await page.mouse.move(rect.x + x, rect.y + rect.height - 16);
      await page.keyboard.press("Escape");
      await page.mouse.up();
      assert.ok((await stage.evaluate((el) => el.scrollTop)) > 140);
      await stage.evaluate((el) => (el.scrollTop = 0));
      await page.getByLabel("缩放").selectOption("0");
      console.log("edge scrolling OK", dpr);
      if (dpr === 2) {
        console.log("DPR 2 zoom drag OK");
        await device.close();
        continue;
      }
      await page.getByText("结构", { exact: true }).click();
      await page.locator('[data-node="bio"]').press("Alt+ArrowUp");
      await f.locator("#bio + h1").waitFor();
      await page.getByRole("button", { name: "撤销" }).click();
      await f.locator("h1 + #bio").waitFor();
    }
    if (width === 1440) {
      await page.getByText("样式类与设计变量").click();
      await page.getByLabel("变量名").fill("pine");
      await page.getByPlaceholder("#203D30").fill("#234433");
      await page.getByText("保存变量", { exact: true }).click();
      await page.getByText("$pine · #234433").waitFor();
      await page.getByText("页面", { exact: true }).click();
      await page.getByText("模板、布局与历史").click();
      await page.getByText("载入历史版本").click();
      await page.getByRole("button", { name: "修订 2", exact: true }).click();
      await f.getByText("林间手记", { exact: true }).waitFor();
      await page.getByRole("button", { name: "撤销" }).click();
      await f.getByText("保存中继续输入", { exact: true }).waitFor();
      console.log("history and keyboard OK");
      const download = page.waitForEvent("download");
      await page.getByText("导出模板", { exact: true }).click();
      const file = await download;
      await page.getByLabel("导入模板").setInputFiles(await file.path());
      await page.getByText("已保存", { exact: true }).waitFor();
      await page.getByText("结构", { exact: true }).click();
    }
    await f.locator("#bio").click();
    if (width === 390) await page.getByText("属性", { exact: true }).click();
    await page.waitForFunction(() =>
      document.querySelector("textarea")?.value.includes("山野"),
    );
    await page.locator("textarea").fill("山路");
    await page.locator("textarea").blur();
    await f.getByText("山路").waitFor();
    await page.getByTitle("复制", { exact: true }).click();
    assert.equal(await page.locator("[data-node]").count(), 10);
    await page.getByTitle("删除", { exact: true }).click();
    assert.equal(await page.locator("[data-node]").count(), 9);
    if (width === 390) await page.getByText("导航", { exact: true }).click();
    await page.locator('[data-node="intro"]').click();
    await page.getByText("组件", { exact: true }).click();
    await page.getByRole("button", { name: "正文", exact: true }).click();
    await f.getByText("正文").waitFor();
    if (width === 390) await page.getByText("画布", { exact: true }).click();
    await page
      .getByText("重新连接画布")
      .first()
      .evaluate((e) => e.click());
    await f.getByText("山路").waitFor();
    assert.deepEqual(errors, []);
    for (let i = 0; i < 4; i++)
      await page.getByRole("button", { name: "撤销" }).click();
    await page.getByText("已保存", { exact: true }).waitFor();
    if (width === 1440) {
      await page
        .locator("header select")
        .first()
        .selectOption({ label: "关于" });
      await f.locator("#heading_about").waitFor();
      await page.locator("textarea").evaluate(async (input) => {
        for (let i = 0; i < 101; i++) {
          input.value = "step " + i;
          input.dispatchEvent(new Event("change", { bubbles: true }));
          await Promise.resolve();
        }
      });
      await f.getByText("step 100").waitFor();
      await page.getByRole("button", { name: "撤销" }).evaluate(async (el) => {
        for (let i = 0; i < 100; i++) {
          el.click();
          await Promise.resolve();
        }
      });
      await f.getByText("step 0", { exact: true }).waitFor();
      assert.ok(await page.getByRole("button", { name: "撤销" }).isDisabled());
      await page.getByRole("button", { name: "重做" }).click();
      await f.getByText("step 1", { exact: true }).waitFor();
      await page.getByText("已保存", { exact: true }).waitFor();
    }
    await page.close();
    console.log(width, "OK");
  }
}
