import { build } from "esbuild";
import fs from "node:fs";
const result = await build({
  entryPoints: ["apps/admin/canvas.ts"],
  bundle: true,
  write: false,
  minify: true,
  define: { "process.env.NODE_ENV": '"production"' },
});
fs.writeFileSync("apps/admin/bridge.txt", result.outputFiles[0].text);
