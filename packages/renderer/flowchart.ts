import { renderMermaidSVG } from "beautiful-mermaid";
import { SaxesParser } from "saxes";
import type MarkdownIt from "markdown-it";

// Rebuild the geometry only. Never copy embedded styles, fonts, hrefs or events.
const elements = new Set(
  "svg defs marker polygon polyline line path rect circle ellipse g text tspan".split(
    " ",
  ),
);
const attrs = new Set(
  "viewBox x y x1 x2 y1 y2 cx cy rx ry r width height d dy dx points transform text-anchor font-size font-weight stroke-width stroke-linejoin stroke-linecap stroke-dasharray markerWidth markerHeight refX refY orient dominant-baseline".split(
    " ",
  ),
);

// The renderer accepts ASCII node IDs and spaced edge labels. Keep the original
// text as a label, assigning a stable ID to each bare Unicode node in a graph.
function normalizeEdges(source: string) {
  const ids = new Map<string, string>();
  let prefix = "swNode";
  while (source.includes(prefix)) prefix += "_";
  function node(label: string) {
    if (/^\w+$/.test(label)) return label;
    const known = ids.get(label);
    if (known) return known;
    const id = prefix + ids.size;
    ids.set(label, id);
    return id + "[" + label + "]";
  }
  return source
    .split("\n")
    .map((line) => {
      const edge = line.match(
        /^\s*([\p{L}\p{N}_]+)\s*(<?--(?:[^<>|]*?--)?>(?:\|[^|]+\|)?)\s*([\p{L}\p{N}_]+)\s*;?\s*$/u,
      );
      if (!edge) return line;
      const arrow = edge[2].replace(
        /^(<?--)(.+)-->$/,
        (_, start, label) => start + ">|" + label.trim() + "|",
      );
      return node(edge[1]) + " " + arrow + " " + node(edge[3]);
    })
    .join("\n");
}

function diagram(source: string, index: number, escape: (s: string) => string) {
  const xml = renderMermaidSVG(normalizeEdges(source), {
    padding: 14,
    layerSpacing: 30,
  });
  const parser = new SaxesParser();
  let html = "",
    skip = 0,
    nodes = 0;
  parser.on("opentag", ({ name, attributes }) => {
    if (skip || !elements.has(name)) {
      skip++;
      return;
    }
    html += "<" + name;
    if (name === "svg") html += ' role="img" aria-label="流程图"';
    if (attributes.class === "node") nodes++;
    for (const [key, value] of Object.entries(attributes)) {
      if (attrs.has(key)) html += " " + key + '="' + escape(value) + '"';
      else if (
        (key === "fill" || key === "stroke") &&
        /^(?:none|var\(--[a-z_-]+\)|#[a-f0-9]{3,8})$/i.test(value)
      )
        html += " " + key + '="' + value + '"';
      else if (key === "id" && /^arrowhead(-start)?$/.test(value))
        html += ' id="flow-' + index + "-" + value + '"';
      else if (
        (key === "marker-start" || key === "marker-end") &&
        /^url\(#arrowhead(-start)?\)$/.test(value)
      )
        html +=
          " " + key + '="' + value.replace("#", "#flow-" + index + "-") + '"';
    }
    html += ">";
  });
  parser.on("text", (text) => {
    if (!skip) html += escape(text);
  });
  parser.on("closetag", ({ name }) => {
    if (skip) skip--;
    else html += "</" + name + ">";
  });
  parser.write(xml).close();
  if (!nodes) throw Error("流程图没有节点");
  return '<figure class="flowchart">' + html + "</figure>";
}

export function flowcharts(md: InstanceType<typeof MarkdownIt>) {
  const fallback = md.renderer.rules.fence!;
  md.renderer.rules.fence = (tokens, i, ...args) => {
    const token = tokens[i];
    if (token.info.trim().toLowerCase() !== "mermaid")
      return fallback(tokens, i, ...args);
    const source = token.content.trim();
    if (
      source.length <= 32768 &&
      /^(?:flowchart|graph)\s+(TD|TB|BT|LR|RL)\b/i.test(source)
    ) {
      try {
        return diagram(source, i, md.utils.escapeHtml);
      } catch {
        /* Keep the readable source on parse failure. */
      }
    }
    return "<p>流程图未能渲染，以下为原文。</p>" + fallback(tokens, i, ...args);
  };
}
