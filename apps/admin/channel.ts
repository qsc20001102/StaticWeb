import { randomId } from "../../packages/editor-core/random";
import script from "./bridge.txt?raw";
import { accept, tree } from "../../packages/editor-core";
import { validateDocument } from "../../packages/renderer/validate";
import type { PageDoc } from "../../packages/renderer/types";
export function connect(
  frame: HTMLIFrameElement,
  choose: (id: string | null) => void,
  ready: () => void,
  drop?: (target: string, position: string, source: string) => void,
) {
  let port: MessagePort,
    seq = 0,
    last = 0,
    nonce = "",
    localSeq = 0,
    ids: string[] = [];
  frame.onload = () => {
    port?.close();
    const channel = new MessageChannel();
    port = channel.port1;
    seq = last = 0;
    nonce = randomId();
    port.onmessage = ({ data: m }) => {
      if (!accept(m, nonce, last, ["READY", "SELECT", "RENDERED", "DROP"]))
        return;
      last = m.seq;
      if (m.type === "DROP" && m.payload.localSeq === localSeq) {
        const { target, position, source } = m.payload;
        if (
          typeof target === "string" &&
          ids.includes(target) &&
          typeof position === "string" &&
          ["before", "after", "inside"].includes(position) &&
          typeof source === "string" &&
          (!source || ids.includes(source))
        )
          drop?.(target, position, source);
      }
      if (m.type === "READY") ready();
      if (m.type === "SELECT" && m.payload.localSeq === localSeq) {
        const id = m.payload.id;
        if (id === null || (typeof id === "string" && ids.includes(id)))
          choose(id);
      }
    };
    frame.contentWindow!.postMessage({ v: 1, type: "INIT", nonce }, "*", [
      channel.port2,
    ]);
  };
  const key = randomId();
  frame.srcdoc =
    '<!doctype html><html lang="zh-CN" data-origin="' +
    location.origin +
    '"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src blob:; script-src \'nonce-' +
    key +
    "'; base-uri 'none'; form-action 'none'\"></head><body><script nonce=\"" +
    key +
    '">' +
    script.replace(/<\/script/gi, "<\\/script") +
    "</script></body></html>";
  function send(type: string, payload: object, transfer: Transferable[] = []) {
    port?.postMessage({ v: 1, seq: ++seq, nonce, type, payload }, transfer);
  }
  return {
    hit: (x: number, y: number, action: string) =>
      send("HIT", { x, y, action }),
    select: (id: string | null) => send("SET_SELECTION", { id }),
    close: () => port?.close(),
    update(
      doc: PageDoc,
      route: string,
      assets: Record<string, ArrayBuffer>,
      id: string | null,
    ) {
      const copy = validateDocument(
        JSON.parse(JSON.stringify(doc)),
        Object.keys(assets),
      );
      ids = tree(copy).map((r) => r.n.id);
      for (const aid of new Set(
        tree(copy)
          .filter((r) => r.n.type === "Image")
          .map((r) => String(r.n.props.asset_id)),
      )) {
        const bytes = assets[aid].slice(0);
        const magic = new Uint8Array(bytes)[0];
        send(
          "SET_ASSET",
          {
            id: aid,
            bytes,
            mime:
              magic === 137
                ? "image/png"
                : magic === 255
                  ? "image/jpeg"
                  : "image/webp",
          },
          [bytes],
        );
      }
      send("SET_DOCUMENT", { doc: copy, route, localSeq: ++localSeq });
      send("SET_SELECTION", { id });
    },
  };
}
