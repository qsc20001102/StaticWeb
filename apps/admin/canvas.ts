import { createApp, shallowRef, h, nextTick } from "vue";
import { renderPage, compileStyles } from "../../packages/renderer";
import type { PageDoc } from "../../packages/renderer/types";
import { accept } from "../../packages/editor-core/protocol";
import type { Block } from "../../packages/renderer/types";
const doc = shallowRef<PageDoc>(),
  images: Record<string, string> = Object.create(null);
let route = "/";
const style = document.head.appendChild(document.createElement("style"));
const overlay = document.body.appendChild(document.createElement("div"));
overlay.style.cssText =
  "position:fixed;pointer-events:none;border:2px solid #5047ee;display:none;z-index:100;box-sizing:border-box";
let selection: string | null = null;
function highlight() {
  const target = selection && document.getElementById(selection);
  if (!target) {
    overlay.style.display = "none";
    return;
  }
  const { x, y, width, height } = target.getBoundingClientRect();
  Object.assign(overlay.style, {
    display: "block",
    left: x + "px",
    top: y + "px",
    width: width + "px",
    height: height + "px",
  });
}
addEventListener("scroll", highlight);
addEventListener("resize", highlight);
document.addEventListener("load", highlight, true);
createApp({
  render: () =>
    doc.value ? renderPage(doc.value, { route, images }) : h("main"),
}).mount(document.body.appendChild(document.createElement("div")));
function init(e: MessageEvent) {
  if (
    e.source !== parent ||
    e.origin !== document.documentElement.dataset.origin ||
    !e.ports[0] ||
    e.data?.type !== "INIT" ||
    e.data.v !== 1 ||
    typeof e.data.nonce !== "string" ||
    e.data.nonce.length !== 36
  )
    return;
  removeEventListener("message", init);
  const port = e.ports[0],
    nonce = e.data.nonce;
  let seq = 0,
    last = 0,
    localSeq = 0;
  const send = (type: string, payload: object) =>
    port.postMessage({ v: 1, nonce, seq: ++seq, type, payload });
  let moving = "",
    active = false,
    originX = 0,
    originY = 0;
  const line = document.body.appendChild(document.createElement("div"));
  line.style.cssText =
    "position:fixed;pointer-events:none;z-index:300;border:2px solid #5248ff;display:none";
  function locate(x: number, y: number, action: string, source = "") {
    line.style.display = "none";
    if (action === "cancel" || !doc.value) return;
    if (action === "hover" && (y < 38 || y > innerHeight - 38))
      scrollBy(0, y < 38 ? -18 : 18);
    const el =
      document.elementFromPoint(x, y)?.closest<HTMLElement>("[id]") ||
      document.querySelector("main")!;
    const rect = el.getBoundingClientRect();
    const f = (y - rect.y) / Math.max(rect.height, 1);
    const position =
      el.tagName === "MAIN" ||
      (["DIV", "SECTION"].includes(el.tagName) && f >= 0.25 && f <= 0.75)
        ? "inside"
        : f < 0.5
          ? "before"
          : "after";
    if (action === "drop") {
      send("DROP", { localSeq, target: el.id, position, source });
      return;
    }
    Object.assign(line.style, {
      display: "block",
      left: rect.x + "px",
      width: rect.width + "px",
      height: (position === "inside" ? Math.max(10, rect.height) : 0) + "px",
      top: (position === "after" ? rect.bottom : rect.top) + "px",
    });
  }
  document.addEventListener("dragstart", (e) => e.preventDefault());
  document.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    const el = (e.target as Element).closest<HTMLElement>("[id]");
    if (el && el.tagName !== "MAIN") {
      moving = el.id;
      originX = e.clientX;
      originY = e.clientY;
      active = false;
      el.setPointerCapture(e.pointerId);
    }
  });
  document.addEventListener("pointermove", (e) => {
    if (!moving || !(e.buttons & 1)) return;
    if (Math.hypot(e.clientX - originX, e.clientY - originY) > 6) active = true;
    if (active) {
      getSelection()?.removeAllRanges();
      locate(e.clientX, e.clientY, "hover");
    }
  });
  document.addEventListener("pointerup", (e) => {
    if (moving && active) locate(e.clientX, e.clientY, "drop", moving);
    moving = "";
  });
  function cancel() {
    moving = "";
    active = false;
    line.style.display = "none";
  }
  document.addEventListener("pointercancel", cancel);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") cancel();
  });
  document.addEventListener("click", (e) => {
    if (active) {
      e.preventDefault();
      active = false;
      return;
    }
    e.preventDefault();
    const id = (e.target as Element).closest("[id]")?.id || null;
    send("SELECT", { id, localSeq });
  });
  port.onmessage = async ({ data: m }) => {
    if (
      !accept(m, nonce, last, [
        "SET_DOCUMENT",
        "SET_SELECTION",
        "SET_ASSET",
        "HIT",
      ])
    )
      return;
    last = m.seq;
    const p = m.payload;
    if (
      m.type === "HIT" &&
      Number.isFinite(p.x) &&
      Number.isFinite(p.y) &&
      ["hover", "drop", "cancel"].includes(String(p.action))
    ) {
      locate(Number(p.x), Number(p.y), String(p.action));
      return;
    }
    if (
      m.type === "SET_ASSET" &&
      typeof p.id === "string" &&
      p.bytes instanceof ArrayBuffer &&
      p.bytes.byteLength <= 52428800 &&
      /^image\/(png|webp|jpeg)$/.test(String(p.mime))
    ) {
      if (images[p.id]) URL.revokeObjectURL(images[p.id]);
      images[p.id] = URL.createObjectURL(
        new Blob([p.bytes], { type: String(p.mime) }),
      );
    } else if (m.type === "SET_DOCUMENT") {
      const d = p.doc as PageDoc;
      if (!Number.isSafeInteger(p.localSeq) || Number(p.localSeq) < localSeq)
        return;
      localSeq = Number(p.localSeq);
      route = String(p.route);
      const ids = new Set<string>();
      function visit(n: Block) {
        if (n.type === "Image") ids.add(String(n.props.asset_id));
        n.children.forEach(visit);
      }
      d.root.children.forEach(visit);
      for (const k of Object.keys(images))
        if (!ids.has(k)) {
          URL.revokeObjectURL(images[k]);
          delete images[k];
        }
      style.textContent = compileStyles(d).css;
      doc.value = d;
      await nextTick();
      highlight();
      send("RENDERED", { localSeq });
    } else if (m.type === "SET_SELECTION") {
      selection = typeof p.id === "string" ? p.id : null;
      highlight();
    }
  };
  send("READY", {});
}
addEventListener("message", init);
