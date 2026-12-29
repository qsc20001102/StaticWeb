import { spawnSync } from "node:child_process";
import net from "node:net";
import fs from "node:fs";
console.log(process.platform, process.arch, process.execPath, process.version);
if (process.versions.node.split(".")[0] !== "24") process.exitCode = 1;
for (const [name, args, optional] of [
  ["npm", ["-v"]],
  ["uv", ["--version"]],
  ["uv", ["run", "--frozen", "python", "-V"]],
  ["docker", ["compose", "version"], true],
  ["docker", ["info", "--format", "{{.ServerVersion}}"], true],
]) {
  const r =
    name === "npm" && process.platform === "win32"
      ? spawnSync("cmd.exe", ["/d", "/c", "npm.cmd -v"], { encoding: "utf8" })
      : spawnSync(name, args, { encoding: "utf8" });
  const path = spawnSync(
    process.platform === "win32" ? "where.exe" : "which",
    [name],
    { encoding: "utf8" },
  ).stdout?.split(/\r?\n/)[0];
  console.log(
    optional ? "部署" : "必需",
    name,
    args[0],
    path,
    r.status === 0 ? r.stdout.trim() : "不可用",
  );
  if (!optional && r.status !== 0) process.exitCode = 1;
}
try {
  const { chromium } = await import("@playwright/test");
  console.log("Chromium", chromium.executablePath());
  const b = await chromium.launch();
  console.log(b.version());
  await b.close();
} catch {
  console.log("浏览器暂缺，请执行 npx playwright install chromium");
}
for (const port of [18080, 18081, 5173])
  await new Promise((resolve) => {
    const s = net
      .createServer()
      .once("error", () => {
        console.log(port, "占用或不可用");
        resolve();
      })
      .listen(port, "127.0.0.1", () => {
        console.log(port, "空闲");
        s.close(resolve);
      });
  });
console.log("Python 环境", fs.existsSync(".venv"));
