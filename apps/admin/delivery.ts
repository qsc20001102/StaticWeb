import { ref } from "vue";
import { api } from "./api";
import { sha256 } from "@noble/hashes/sha2";
type FileEntry = { path: string; sha256: string; mime: string };
type Build = {
  build_id: string;
  site_revision: number;
  preview_url: string;
  manifest_hash: string;
  manifest: { files: FileEntry[]; routes: string[] };
};
export function delivery() {
  const build = ref<Build>(),
    phase = ref(""),
    src = ref(""),
    route = ref("/"),
    visible = ref(false);

  function clear() {
    src.value = "";
  }
  async function preview() {
    clear();
    const b = build.value!;
    const name = route.value.slice(1) + "index.html";
    const base = new URL(b.preview_url, location.origin);
    async function read(path: string) {
      const f = b.manifest.files.find((x) => x.path === path);
      if (!f) throw Error("预览资源不在清单内");
      const r = await fetch(base.href + path);
      if (!r.ok) throw Error("预览不可用，请检查会话和构建状态");
      const bytes = await r.arrayBuffer();
      const digest = Array.from(sha256(new Uint8Array(bytes)), (v) =>
        v.toString(16).padStart(2, "0"),
      ).join("");
      if (digest !== f.sha256) throw Error("预览校验失败");
      return new Blob([bytes], { type: f.mime });
    }
    const html = await (await read(name)).text();
    const doc = document.implementation.createHTMLDocument("");
    const template = doc.createElement("template");
    template.innerHTML = html;
    template.content
      .querySelectorAll("script,link[rel=icon]")
      .forEach((node) => node.remove());
    for (const el of template.content.querySelectorAll(
      "link[rel=stylesheet],img",
    )) {
      const attr = el.tagName === "IMG" ? "src" : "href";
      const u = new URL(el.getAttribute(attr)!, base.href + name);
      if (!u.href.startsWith(base.href)) throw Error("资源越界");
      const file = await read(u.href.slice(base.href.length));
      if (
        attr === "href"
          ? file.type !== "text/css"
          : !["image/png", "image/jpeg", "image/webp"].includes(file.type)
      )
        throw Error("无效的预览资源");
      const url = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      el.setAttribute(attr, url);
    }
    template.content
      .querySelectorAll("a")
      .forEach((a) => a.removeAttribute("href"));
    src.value =
      "<!doctype html><html lang=\"zh-CN\"><head><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src data:; img-src data:; base-uri 'none'; form-action 'none'\"></head><body>" +
      template.innerHTML +
      "</body></html>";
    visible.value = true;
  }
  async function wait(path: string) {
    for (let i = 0; i < 500; i++) {
      const job = await api(path);
      if (job.status === "succeeded") return job;
      if (!["queued", "running"].includes(job.status))
        throw Error(job.error || "任务失败，请检查诊断");
      phase.value = job.status === "queued" ? "等待处理" : "处理中";
      await new Promise((r) => setTimeout(r, 400));
    }
    throw Error("任务仍未完成，请检查 Worker 状态");
  }
  async function start(rev: number, path = "builds") {
    phase.value = "正在构建";
    try {
      const { build_id } = await api(path, "POST", {
        expected_site_revision: rev,
      });
      build.value = await wait("builds/" + build_id);
      route.value = "/";
      await preview();
    } finally {
      phase.value = "";
    }
  }
  return { build, phase, src, route, visible, preview, start, clear, wait };
}
