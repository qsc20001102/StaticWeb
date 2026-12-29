import { h, createSSRApp } from "vue";
import { renderToString } from "vue/server-renderer";
import { flowcharts } from "./flowchart";
import MarkdownIt from "markdown-it";
import { prefix } from "./index";

type Link = { title: string; url: string };
type Article = {
  title: string;
  hidden?: boolean;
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
type Site = {
  icon: string | null;
  description: string;
  icp: string;
  menu: (Link & { children: Link[] })[];
  articles: Article[];
  listings?: Record<string, { kind: "tag" | "category"; name: string }>;
};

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
        if (match && !/^(?:[a-z]+:|\/\/)/i.test(url))
          token.attrSet(attr, files[match.asset_id]);
        else if (image) {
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
) {
  const pre = prefix(route),
    home = pre + "index.html";
  const item =
    route === "/"
      ? null
      : site.articles.find((a) => route === "/articles/" + a.slug + "/");
  const link = (l: Link) =>
    h(
      "a",
      {
        href: l.url.startsWith("/")
          ? pre + l.url.slice(1) + "index.html"
          : l.url,
        class: l.url === route ? "current" : "",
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
  function listing() {
    const term = site.listings?.[route];
    const visible = site.articles.filter((a) => !a.hidden);
    const rows = term
      ? visible.filter((a) =>
          term.kind === "tag"
            ? a.tags.includes(term.name)
            : a.category === term.name,
        )
      : visible;
    const categories = [
      ...new Set(rows.map((a) => a.category).filter(Boolean)),
    ];
    return [
      h("section", { class: "intro" }, [
        h("div", [
          h(
            "h1",
            term
              ? (term.kind === "tag" ? "标签 · " : "分类 · ") + term.name
              : title,
          ),
          term
            ? h("a", { href: home }, "返回全部文章")
            : h("p", site.description),
        ]),
        h("label", [
          icon("M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6"),
          h("input", {
            type: "search",
            "aria-label": "搜索文章",
            placeholder: "搜索文章、主题或标签…",
          }),
        ]),
      ]),
      h(
        "div",
        { class: "filters" },
        ["", ...categories].map((c) =>
          h(
            "button",
            { "data-category": c, "aria-pressed": String(!c) },
            c || "全部",
          ),
        ),
      ),
      ...rows.map((a) =>
        h("article", { "data-topic": a.category }, [
          h("time", { datetime: a.published_at }, [
            a.published_at.slice(0, 4) + " 年",
            h(
              "span",
              a.published_at.slice(5, 7) +
                " 月 " +
                a.published_at.slice(8, 10) +
                " 日",
            ),
          ]),
          h("section", [
            h("h2", [
              h(
                "a",
                { href: pre + "articles/" + a.slug + "/index.html" },
                a.title,
              ),
            ]),
            h("p", a.summary),
            tags(a),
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
            h("a", { href: "#" + x.id, class: "level-" + x.level }, x.label),
          ),
        ])
      : null;
    return [
      h("div", { class: "detail" }, [
        h("a", { href: home }, "返回首页"),
        h("h1", a.title),
        h("small", [
          h("time", { datetime: a.published_at }, a.published_at.slice(0, 10)),
          a.category ? " · " + a.category : "",
        ]),
        tags(a),
        a.cover ? h("img", { src: files[a.cover], alt: a.title }) : null,
        parsed
          ? h("div", { class: "prose", innerHTML: parsed.html })
          : h("div", { class: "prose legacy" }, a.body),
        h("a", { href: "#top", class: "back" }, "返回顶部"),
      ]),
      toc,
      h("dialog", { id: "zoom", "aria-label": "查看大图" }, [
        h("button", { "aria-label": "关闭大图" }, "×"),
      ]),
    ];
  }
  return renderToString(
    createSSRApp({
      render: () =>
        h("div", { id: "top" }, [
          h("header", [
            h("a", { class: "brand", href: home }, [
              site.icon
                ? h("img", { src: files[site.icon], alt: "" })
                : icon(
                    "M12 6Q7 2 1 5V20Q7 17 12 21Q17 17 23 20V5Q17 2 12 6V21",
                  ),
              title,
            ]),
            h("nav", [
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
              h("button", { id: "mode", "aria-label": "切换明暗主题" }, [
                icon("M21 13A9 9 0 0 1 11 3 9 9 0 1 0 21 13Z"),
              ]),
            ]),
          ]),
          h(
            "main",
            { class: item ? "reading" : "" },
            item ? detail(item) : listing(),
          ),
          h("footer", [
            "© " + title,
            h("time", { id: "clock" }),
            site.icp
              ? h("a", { href: "https://beian.miit.gov.cn/" }, site.icp)
              : null,
          ]),
        ]),
    }),
  );
}
