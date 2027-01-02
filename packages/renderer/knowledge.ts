import { h, createSSRApp } from "vue";
import { renderToString } from "vue/server-renderer";
import { flowcharts } from "./flowchart";

import MarkdownIt from "markdown-it";
import { prefix } from "./index";

type Link = { title: string; url: string };
type Article = {
  title: string;
  hidden?: boolean;
  pinned?: boolean;
  slug: string;
  source_name: string | null;
  category: string;
  tags: string[];
  summary: string;
  published_at: string;
  body: string;
  cover: string | null;
  files: { filename: string; asset_id: string; mime_type: string }[];
};
type Picture = {
  width: number;
  height: number;
  choices: { width: number; id: string }[];
};
type Site = {
  pictures?: Record<string, Picture>;
  tone?: "free" | "light" | "dark";
  icon_shape?: "square" | "rounded" | "circle";
  icon: string | null;
  description: string;
  icp: string;
  menu: (Link & { children: Link[] })[];
  articles: Article[];
  listings?: Record<string, { kind: "tag" | "category"; name: string }>;
};

const ordinal = (n: number) => String(n).padStart(2, "0");

// Indices in the 4 × 4 sprite sheet. Never derive a URL from user text.
const topics: [RegExp, number][] = [
  [/收藏|宝藏/, 0],
  [/docker/i, 1],
  [/\bgit\b/i, 2],
  [/机器人|astrbot/i, 15],
  [/剑网|剑三/, 9],
  [/游戏|王者/, 5],
  [/西门子|工业|siemens/i, 6],
  [/服务器|frp/i, 8],
  [/网络|nginx/i, 7],
  [/ubuntu|windows/i, 4],
  [/实用|工具/, 12],
];
function articleIcon(a: Article) {
  const text = [...a.tags, a.title, a.category].join(" ");
  return topics.find(([match]) => match.test(text))?.[1] ?? (a.pinned ? 0 : 13);
}
// Keep the full-resolution source out of the browser's candidate list.
function imageAttrs(
  site: Site,
  files: Record<string, string>,
  id: string,
  cover = false,
): Record<string, string> {
  const original = files[id];
  const attrs: Record<string, string> = {
    src: original,
    decoding: "async",
    loading: cover ? "eager" : "lazy",
  };
  const info = site.pictures?.[id];
  if (!info) return attrs;
  attrs.width = String(info.width);
  attrs.height = String(info.height);
  const choices = info.choices;
  if (choices.length) {
    const fallback =
      choices.find((c) => c.width >= 960) ?? choices[choices.length - 1];
    attrs.src = files[fallback.id];
    attrs["data-original"] = original;
    attrs.srcset = choices
      .map((c) => files[c.id] + " " + c.width + "w")
      .join(", ");
    attrs.sizes =
      "(max-width: 680px) 91vw, (max-width: 980px) 92vw, (max-width: 1170px) calc(92vw - 228px), (max-width: 1240px) calc(88vw - 228px), 768px";
  }
  return attrs;
}
function markdown(article: Article, files: Record<string, string>, site: Site) {
  const md = new MarkdownIt({ html: false, linkify: false });
  flowcharts(md);
  const hidden = new Set(
    site.articles.filter((a) => a.hidden).map((a) => "/articles/" + a.slug),
  );
  const outline: { id: string; label: string; level: number }[] = [];
  md.core.ruler.after("inline", "outline", (state) => {
    state.tokens.forEach((token, i) => {
      if (token.type !== "heading_open") return;
      const id = "section-" + (outline.length + 1);
      token.attrSet("id", id);
      const line = state.tokens[i + 1];
      const label =
        line.children
          ?.map((x) => x.content)
          .join("")
          .trim() ||
        line.content ||
        "章节 " + (outline.length + 1);
      outline.push({ id, label, level: Number(token.tag.slice(1)) });
    });
  });
  // Resolve local links only against this article's attachments, including nested export paths.
  md.core.ruler.after("inline", "attachments", (state) => {
    for (const block of state.tokens)
      for (const token of block.children || []) {
        if (token.type !== "image" && token.type !== "link_open") continue;
        const image = token.type === "image",
          attr = image ? "src" : "href",
          url = String(token.attrGet(attr) || "");
        if (!image) {
          token.attrSet("target", "_blank");
          token.attrSet("rel", "noopener noreferrer");
          try {
            const link = new URL(
              url,
              "https://local.invalid/articles/" + article.slug + "/",
            );
            const path = decodeURIComponent(link.pathname).replace(
              /(?:\/index\.html|\/)$/,
              "",
            );
            if (hidden.has(path)) {
              token.attrSet("href", "#top");
              continue;
            }
            if (
              !/^[a-z]+:|^\/\//i.test(url) &&
              url[0] !== "#" &&
              site.articles.some((a) => path === "/articles/" + a.slug)
            ) {
              token.attrSet(
                "href",
                "../../" +
                  path.slice(1) +
                  "/index.html" +
                  link.search +
                  link.hash,
              );
              continue;
            }
          } catch {
            token.attrSet("href", "#top");
            continue;
          }
        }
        if (!image && /^(https?:\/\/|mailto:|#)/i.test(url)) continue;
        let name = "";
        try {
          name = decodeURIComponent(url.split(/[?#]/)[0].split("/").pop()!);
        } catch {
          /* malformed filename */
        }
        const match = article.files.find(
          (f) =>
            f.filename === name && (!image || f.mime_type.startsWith("image/")),
        );
        if (match && !/^(?:[a-z]+:|\/\/)/i.test(url)) {
          if (image) {
            for (const [key, value] of Object.entries(
              imageAttrs(site, files, match.asset_id),
            ))
              token.attrSet(key, value);
          } else token.attrSet("href", files[match.asset_id]);
        } else if (image) {
          token.type = "text";
          token.content = "[图片未上传：" + (token.content || name) + "]";
        } else token.attrSet("href", "#top");
      }
  });
  // Use CSS for table alignment, keeping the static CSP free of inline styles.
  md.renderer.rules.th_open = (tokens, i) => {
    tokens[i].attrs = null;
    return "<th>";
  };
  md.renderer.rules.td_open = (tokens, i) => {
    tokens[i].attrs = null;
    return "<td>";
  };
  const html = md.render(article.body.replace(/^\s*#[ \t]+[^\n]*(?:\n|$)/, ""));
  return { html, outline };
}

export async function renderKnowledge(
  site: Site,
  title: string,
  route: string,
  files: Record<string, string>,
  pilot: string,
  pilotSmall: string,
) {
  const pre = prefix(route),
    home = pre + "index.html";
  const item =
    route === "/"
      ? null
      : site.articles.find((a) => route === "/articles/" + a.slug + "/");
  const flat =
    site.menu.length <= 6 &&
    site.menu.every(
      (l) => !l.children.length && Array.from(l.title).length <= 4,
    );
  const link = (l: Link) =>
    h(
      "a",
      {
        href: l.url.startsWith("/")
          ? pre + l.url.slice(1) + "index.html"
          : l.url,
        class: l.url === route ? "current" : "",
        "aria-current": l.url === route ? "page" : undefined,
      },
      l.title,
    );
  const tags = (a: Article) =>
    h(
      "div",
      { class: "tags" },
      a.tags.map((tag) =>
        h(
          "a",
          { href: home + "?tag=" + encodeURIComponent(tag), "data-tag": tag },
          "# " + tag,
        ),
      ),
    );
  const icon = (d: string) =>
    h(
      "svg",
      {
        class: "icon",
        viewBox: "0 0 24 24",
        width: 24,
        height: 24,
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 1.6,
        "aria-hidden": "true",
      },
      [h("path", { d })],
    );
  const published = (a: Article) =>
    h(
      "time",
      { datetime: a.published_at },
      a.published_at.slice(0, 10).replaceAll("-", "."),
    );
  const term = site.listings?.[route];
  const visible = site.articles.filter((a) => !a.hidden);
  const rows = term
    ? visible.filter((a) =>
        term.kind === "tag"
          ? a.tags.includes(term.name)
          : a.category === term.name,
      )
    : visible;
  const labels = [...new Set(rows.flatMap((a) => a.tags))];
  function intro() {
    const heading = term?.name || title;
    return h(
      "section",
      { id: "scene", class: term ? "intro scope" : "intro" },
      [
        h("div", { class: "sky", "aria-hidden": true }),
        h("div", { class: "stars", "aria-hidden": true }),
        h("div", { class: "wrap hero" }, [
          h("div", { class: "caption" }, [
            h("h1", { "data-text": heading }, heading),
            term
              ? h("p", [
                  rows.length + " 篇文章 · " + labels.length + " 个标签",
                  h("a", { href: home }, "返回全部文章"),
                ])
              : h("p", site.description),
          ]),
          h("div", { class: "pilot" }, [
            h("button", { id: "pig", "aria-label": "让小野猪翻个跟头" }, [
              h("span", [
                h("img", {
                  src: pilot,
                  srcset: pilotSmall + " 384w, " + pilot + " 960w",
                  sizes:
                    "(max-width: 680px) 42vw, (max-width: 960px) 36vw, min(32vw, 448px)",
                  fetchpriority: "high",
                  decoding: "async",
                  alt: "",
                  draggable: false,
                  width: 1536,
                  height: 1024,
                }),
                ...Array.from({ length: 5 }, () => h("b")),
              ]),
            ]),
          ]),
        ]),
      ],
    );
  }
  function listing() {
    return [
      h("div", { class: "rail" }, [
        h("button", { id: "prev", "aria-label": "前面的标签", hidden: true }, [
          icon("m15 5-7 7 7 7"),
        ]),
        h(
          "div",
          { class: "filters", role: "group", "aria-label": "按标签筛选" },
          [
            h("i", { id: "glide" }),
            ...["", ...labels].map((c) =>
              h(
                "button",
                {
                  "data-filter-tag": c,
                  "aria-pressed": String(!c),
                  "data-count": c ? undefined : ordinal(rows.length),
                  "aria-label": c || "全部",
                },
                c || "全部",
              ),
            ),
          ],
        ),
        h("button", { id: "next", "aria-label": "后面的标签", hidden: true }, [
          icon("m9 5 7 7-7 7"),
        ]),
      ]),
      ...rows.map((a) =>
        h("article", { "data-topic": a.category }, [
          h("i", {
            class: "sprite",
            "data-icon": articleIcon(a),
            "aria-hidden": true,
          }),
          h("section", { class: "copy" }, [
            h("div", { class: "headline" }, [
              h(
                "h2",
                { class: a.title.startsWith("【") ? "prefixed" : undefined },
                [
                  h(
                    "a",
                    { href: pre + "articles/" + a.slug + "/index.html" },
                    a.title,
                  ),
                ],
              ),
              a.pinned
                ? h("span", { class: "pinned", title: "置顶" }, [
                    icon("m16 3 5 5-3 1-5 6v4L5 11h4l6-5zM9 15l-6 6"),
                    "置顶",
                  ])
                : null,
            ]),
            a.summary ? h("p", a.summary) : null,
            tags(a),
          ]),
          h("div", { class: "meta" }, [
            a.category ? h("span", { class: "category" }, a.category) : null,
            published(a),
          ]),
          icon("M5 19 19 5M6 5h13v13"),
        ]),
      ),
      h(
        "p",
        { id: "empty", hidden: !!rows.length },
        rows.length ? "没有匹配的文章" : "暂无文章",
      ),
    ];
  }
  function detail(a: Article) {
    const parsed = a.source_name ? markdown(a, files, site) : null;
    const outline = parsed?.outline || [];
    if (!outline.length) outline.push({ id: "top", label: a.title, level: 1 });
    const toc = outline.length
      ? h("aside", { class: "toc" }, [
          h("b", "文章大纲"),
          ...outline.map((x) =>
            h(
              "a",
              {
                href: "#" + x.id,
                class: "level-" + x.level,
              },
              x.label,
            ),
          ),
        ])
      : null;
    return [
      h("div", { class: "detail" }, [
        h("a", { href: home, class: "return" }, [
          icon("M20 12H4m7 7-7-7 7-7"),
          "返回首页",
        ]),
        h("h1", a.title),
        h("div", { class: "byline" }, [
          h("small", [published(a), a.category ? " · " + a.category : ""]),
          tags(a),
        ]),
        a.cover
          ? h("img", {
              ...imageAttrs(site, files, a.cover, true),
              alt: a.title,
            })
          : null,
        parsed
          ? h("div", { class: "prose", innerHTML: parsed.html })
          : h("div", { class: "prose legacy" }, a.body),
        h("a", { href: "#top", class: "back" }, "返回顶部"),
      ]),
      toc,
      h("div", { class: "reading-tools" }, [
        h(
          "button",
          {
            id: "copy-link",
            "aria-label": "复制当前文章链接",
            title: "复制当前文章链接",
          },
          [
            icon(
              "M10 13a5 5 0 0 0 7 .6l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7-.6l-3 3a5 5 0 0 0 7 7l1.7-1.7",
            ),
          ],
        ),
        h(
          "button",
          { id: "read-up", "aria-label": "回到顶部", title: "回到顶部" },
          [icon("M5 4h14M12 21V8m-6 6 6-6 6 6")],
        ),
        h("span", { role: "status" }),
      ]),
      h("dialog", { id: "zoom", "aria-label": "查看大图" }, [
        h("button", { "aria-label": "关闭大图" }, "×"),
      ]),
    ];
  }
  return renderToString(
    createSSRApp({
      render: () =>
        h(
          "div",
          { id: "top", class: site.tone === "dark" ? "dark" : undefined },
          [
            h("header", [
              h("div", { class: "wrap top" }, [
                h(
                  "a",
                  {
                    class: "brand",
                    href: home,
                    "data-shape": site.icon_shape ?? "square",
                  },
                  [
                    site.icon
                      ? h("img", {
                          src: files["site-logo"] ?? files[site.icon],
                          alt: "",
                        })
                      : h("i", { class: "sprite", "aria-hidden": true }),
                    title,
                  ],
                ),
                site.menu.length && !flat
                  ? h(
                      "button",
                      {
                        id: "menu-toggle",
                        "aria-expanded": "false",
                        "aria-controls": "navigation",
                        "aria-label": "切换导航",
                      },
                      [icon("M3 5H21M3 12H21M3 19H21")],
                    )
                  : null,
                h("nav", { id: "navigation", class: flat ? "flat" : "" }, [
                  h("i", { id: "bar" }),
                  ...site.menu.map((l) =>
                    l.children.length
                      ? h("details", [
                          h("summary", l.title),
                          h("div", [
                            ...(l.url ? [link(l)] : []),
                            ...l.children.map(link),
                          ]),
                        ])
                      : link(l),
                  ),
                ]),
                !item
                  ? h("label", { class: "search" }, [
                      icon("M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6"),
                      h("input", {
                        type: "search",
                        "aria-label": "搜索文章",
                        placeholder: "搜索文章…",
                      }),
                    ])
                  : null,
                site.tone && site.tone !== "free"
                  ? null
                  : h("button", { id: "mode", "aria-label": "切换明暗主题" }, [
                      icon("M21 13A9 9 0 0 1 11 3 9 9 0 1 0 21 13Z"),
                      icon(
                        "M16 12a4 4 0 1 0-8 0 4 4 0 1 0 8 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4m11.2-11.2L19 5",
                      ),
                    ]),
              ]),
              h("div", { id: "progress" }),
            ]),
            !item ? intro() : null,
            h(
              "main",
              { class: item ? "wrap reading" : "wrap index" },
              item ? detail(item) : listing(),
            ),
            !item
              ? h("button", { id: "up", "aria-label": "回到顶部" }, [
                  icon("M12 21V3m-7 7 7-7 7 7"),
                ])
              : null,
            h("footer", { class: "wrap" }, [
              "© " + title,
              h("time", { id: "clock" }),
              site.icp
                ? h("a", { href: "https://beian.miit.gov.cn/" }, site.icp)
                : null,
            ]),
          ],
        ),
    }),
  );
}
