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
    buildPhase = ref(""),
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
    function dataUrl(file: Blob) {
      return new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    }
    // A data: stylesheet has no directory. Resolve only the compiler's
    // content-addressed textures through the same verified manifest as <img>.
    async function inlineTextures(file: Blob, sheet: URL) {
      let css = await file.text();
      const textures = css.match(
        /\.\.\/\.\.\/assets\/images\/[a-f0-9]{64}\.webp/g,
      );
      if (!textures) return file;
      await Promise.all(
        [...new Set(textures)].map(async (path) => {
          const url = new URL(path, sheet);
          if (!url.href.startsWith(base.href)) throw Error("预览图片越界");
          const image = await read(url.href.slice(base.href.length));
          if (image.type !== "image/webp") throw Error("预览图片类型无效");
          const inline = await dataUrl(image);
          css = css.replaceAll(path, inline);
        }),
      );
      return new Blob([css], { type: file.type });
    }
    const html = await (await read(name)).text();
    const doc = document.implementation.createHTMLDocument("");
    const template = doc.createElement("template");
    template.innerHTML = html;
    template.content
      .querySelectorAll("script,link[rel=icon]")
      .forEach((node) => node.remove());
    // The sandbox displays a single verified fallback per picture. A relative
    // srcset in srcdoc would otherwise override the verified data URL.
    for (const img of template.content.querySelectorAll("img")) {
      img.removeAttribute("srcset");
      img.removeAttribute("sizes");
      img.removeAttribute("data-original");
      img.removeAttribute("loading");
    }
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
      el.setAttribute(
        attr,
        await dataUrl(attr === "href" ? await inlineTextures(file, u) : file),
      );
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
  async function wait(path: string, onProgress?: (value: string) => void) {
    for (let i = 0; i < 500; i++) {
      const job = await api(path);
      if (job.status === "succeeded") return job;
      if (!["queued", "running"].includes(job.status))
        throw Error(job.error || "任务失败，请检查诊断");
      onProgress?.(job.phase || job.status);
      phase.value = job.status === "queued" ? "等待处理" : "处理中";
      await new Promise((r) => setTimeout(r, 400));
    }
    throw Error("任务仍未完成，请检查 Worker 状态");
  }
  async function start(rev: number, path = "builds") {
    phase.value = "正在构建";
    buildPhase.value = "submitting";
    try {
      const { build_id } = await api(path, "POST", {
        expected_site_revision: rev,
      });
      buildPhase.value = "queued";
      build.value = await wait("builds/" + build_id, (value) => {
        buildPhase.value = value;
      });
      buildPhase.value = "preview";
      route.value = "/";
      await preview();
    } finally {
      phase.value = "";
      buildPhase.value = "";
    }
  }
  return {
    build,
    buildPhase,
    phase,
    src,
    route,
    visible,
    preview,
    start,
    clear,
    wait,
  };
}
