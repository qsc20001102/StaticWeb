import { h, cloneVNode, type VNode } from "vue";
import type { Block, PageDoc } from "./types";
import defaults from "../../contracts/defaults.v2.json";
import { rules } from "./theme";
export const containers = [
  "PageRoot",
  "Section",
  "Container",
  "Flex",
  "Grid",
  "Div",
];
type Context = { route: string; images: Record<string, string> };
export function prefix(route: string) {
  return "../".repeat(route.split("/").length - 2) || "./";
}
type View = (n: Block, ctx: Context, children: VNode[]) => VNode;
const views: Record<string, View> = {
  Grid: (_, __, c) => h("div", { class: "grid" }, c),
  Div: (_, __, c) => h("div", c),
  Divider: () => h("hr"),
  Button: (n, c) => views.Link(n, c, []),
  CollectionList: (n) => h("section", "集合 · " + n.props.collection),
  ArticleDetail: (n) => h("article", "详情 · " + n.props.collection),
  Section: (_, __, c) => h("section", c),
  Container: (_, __, c) => h("div", { class: "wrap" }, c),
  Flex: (_, __, c) => h("div", { class: "flex" }, c),
  Heading: (n) => h("h" + n.props.level, n.props.text),
  Text: (n) => h("p", n.props.text),
  Image: (n, c) =>
    h("img", { alt: n.props.alt, src: c.images[n.props.asset_id] }),
  Link: (n, c) => {
    const url = String(n.props.href);
    return h(
      "a",
      {
        class: n.props.variant,
        href: url.startsWith("/") ? prefix(c.route) + url.slice(1) : url,
      },
      n.props.text,
    );
  },
};
export const registry = Object.fromEntries(
  Object.entries(defaults).map(([type, props]) => [
    type,
    {
      props,
      fields: Object.keys(props),
      container: containers.includes(type),
      component: ({
        node,
        context,
        children,
      }: {
        node: Block;
        context: Context;
        children: VNode[];
      }) => cloneVNode(views[type](node, context, children), { id: node.id }),
    },
  ]),
);
export function renderPage(doc: PageDoc, context: Context) {
  function render(node: Block): VNode {
    if (node.type === "Image" && !context.images[node.props.asset_id])
      throw Error("缺少图片 " + node.id);
    return h(registry[node.type].component, {
      node,
      context,
      children: node.children.map(render),
      id: node.id,
      key: node.id,
    });
  }
  return h("main", { id: doc.root.id }, doc.root.children.map(render));
}
const base =
  "*{box-sizing:border-box}body,h1,h2,h3,h4,h5,h6,p{margin:0}body{font:18px/1.6 system-ui,sans-serif;color:#203d30;overflow-wrap:anywhere}h1,h2,h3,h4,h5,h6{line-height:1.25}.grid{display:grid;grid-template-columns:1fr 1fr}.wrap{margin:auto}.flex{display:flex}img{display:block;max-width:100%;height:auto}a{color:inherit}.button{display:inline-block;background:#275338;color:white;font-size:16px;text-decoration:none;padding:10px 24px;border-radius:8px}";
export function compileStyles(doc: PageDoc) {
  return rules(doc, base);
}
