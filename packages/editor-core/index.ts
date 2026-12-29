import { randomId } from "./random";
import { containers, registry } from "../renderer";
import type { PageDoc, Block } from "../renderer/types";
import { validateDocument } from "../renderer/validate";
export const uid = () => "n" + randomId();
export function tree(doc: PageDoc) {
  const rows: { n: Block; parent: Block | null; depth: number }[] = [];
  function walk(n: Block, parent: Block | null, depth: number) {
    rows.push({ n, parent, depth });
    n.children.forEach((c) => walk(c, n, depth + 1));
  }
  walk(doc.root as Block, null, 0);
  return rows;
}
export function command(
  source: PageDoc,
  id: string,
  kind: string,
  target = "",
  position = "inside",
  patch: Partial<Block> = {},
) {
  const doc: PageDoc = JSON.parse(JSON.stringify(source));
  const find = (key: string) => {
    const r = tree(doc).find((r) => r.n.id === key);
    if (!r) throw Error("无效的放置位置");
    return r;
  };
  const { n, parent } = find(id);
  const index = parent?.children.indexOf(n) ?? 0;
  if (kind === "add") {
    const def = registry[target];
    if (!def) throw Error("未知组件");
    const item = {
      id: uid(),
      type: target,
      props: { ...def.props },
      style_overrides: {},
      children: [],
      classes: [],
      ...patch,
    };
    if (position === "inside" && containers.includes(n.type))
      n.children.push(item);
    else
      parent!.children.splice(index + (position === "before" ? 0 : 1), 0, item);
    id = item.id;
  } else {
    if (!parent) throw Error("不可修改根节点");
    if (kind === "remove") {
      parent.children.splice(index, 1);
      id = (parent.children[index] || parent.children[index - 1] || parent).id;
    } else if (kind === "duplicate") {
      const dup = structuredClone(n);
      function rekey(b: Block) {
        b.id = uid();
        b.children.forEach(rekey);
      }
      rekey(dup);
      parent.children.splice(index + 1, 0, dup);
      id = dup.id;
    } else if (kind === "move") {
      parent.children.splice(index, 1);
      const dest = find(target);
      if (position === "inside" && containers.includes(dest.n.type))
        dest.n.children.push(n);
      else if (dest.parent && ["before", "after"].includes(position))
        dest.parent.children.splice(
          dest.parent.children.indexOf(dest.n) + (position === "after" ? 1 : 0),
          0,
          n,
        );
      else throw Error("该节点不能嵌套");
    } else if (kind === "update") {
      Object.assign(n, patch);
    } else throw Error("命令不存在");
  }
  return { doc: validateDocument(doc), id };
}
export { accept } from "./protocol";
export function hit(type: string, fraction: number) {
  return containers.includes(type) && fraction >= 0.25 && fraction <= 0.75
    ? "inside"
    : fraction < 0.5
      ? "before"
      : "after";
}
