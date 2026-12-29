import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";
import assert from "node:assert/strict";
const spec = "contracts/openapi.json",
  client = "apps/admin/generated.ts";
const proc = spawnSync(
  "uv",
  ["run", "--frozen", "python", "-m", "services.api.main"],
  { encoding: "utf8", env: { ...process.env, PYTHONUTF8: "1" } },
);
if (proc.status !== 0) throw Error(proc.stderr);
const ts = astToString(await openapiTS(JSON.parse(proc.stdout)));
for (const [name, contents] of [
  [spec, proc.stdout.replaceAll("\r\n", "\n")],
  [client, ts],
]) {
  if (process.argv.includes("--write")) writeFileSync(name, contents);
  else
    assert.ok(
      readFileSync(name, "utf8").replaceAll("\r\n", "\n") === contents,
      name + " 已过期，请执行 npm run client",
    );
}
