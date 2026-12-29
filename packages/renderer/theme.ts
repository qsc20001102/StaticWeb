import type { Block, PageDoc, Theme } from "./types";
export const defaultTheme = (): Theme => ({
  mobile: 767,
  tablet: 991,
  tokens: {},
  classes: {},
});
export function token(theme: Theme, key: string) {
  const seen = new Set<string>();
  while (!seen.has(key) && Object.hasOwn(theme.tokens, key)) {
    seen.add(key);
    const v = theme.tokens[key];
    if (!v.startsWith("$")) return v;
    key = v.slice(1);
  }
  throw Error("变量缺失或循环引用 " + key);
}
export function inspectTheme(doc: PageDoc) {
  const theme = doc.theme || defaultTheme();
  if (theme.mobile >= theme.tablet) throw Error("手机断点必须小于平板断点");
  for (const key of Object.keys(theme.tokens)) token(theme, key);
  function check(group: Block["style_overrides"]) {
    for (const styles of Object.values(group))
      for (const [k, v] of Object.entries(styles)) {
        if (
          typeof v === "string" &&
          v.startsWith("$") &&
          token(theme, v.slice(1)).startsWith("#") !== k.endsWith("color")
        )
          throw Error("变量类型不匹配");
      }
  }
  Object.values(theme.classes).forEach(check);
  function visit(n: Block) {
    for (const name of n.classes)
      if (!Object.hasOwn(theme.classes, name))
        throw Error("找不到样式类 " + name);
    check(n.style_overrides);
    Object.values(n.states || {}).forEach(check);
    n.children.forEach(visit);
  }
  doc.root.children.forEach(visit);
}
export function rules(doc: PageDoc, base: string) {
  const theme = doc.theme || defaultTheme();
  let css = base;
  const vars = Object.keys(theme.tokens).sort();
  if (vars.length)
    css +=
      ":root{" +
      vars.map((k) => "--" + k + ":" + token(theme, k)).join(";") +
      "}";
  const sources: Record<
    string,
    Record<string, Record<string, string>>
  > = Object.create(null);
  const breakpoints = ["base", "tablet", "mobile"];
  for (const [i, bp] of breakpoints.entries()) {
    if (i)
      css +=
        "@media(max-width:" + (i === 1 ? theme.tablet : theme.mobile) + "px){";
    function visit(n: Block) {
      const refs: Record<string, string> = {},
        values: Record<string, string | number> = {};
      function merge(group: Block["style_overrides"], name = "") {
        for (const layer of breakpoints.slice(0, i + 1))
          for (const [k, v] of Object.entries(group[layer] || {})) {
            values[k] =
              typeof v === "string" && v.startsWith("$")
                ? "var(--" + v.slice(1) + ")"
                : v;
            refs[k] = name + layer;
          }
      }
      function emit(suffix = "") {
        if (Object.keys(values).length)
          css +=
            "#" +
            n.id +
            suffix +
            "{" +
            Object.keys(values)
              .sort()
              .map((k) => k.replaceAll("_", "-") + ":" + values[k])
              .join(";") +
            "}";
      }
      for (const name of n.classes) merge(theme.classes[name], name + ".");
      merge(n.style_overrides);
      (sources[n.id] ??= {})[bp] = refs;
      emit();
      for (const state of ["hover", "focus", "active"]) {
        const group = n.states?.[state];
        if (group) {
          for (const k of Object.keys(values)) delete values[k];
          merge(group, state + ".");
          emit(":" + state);
        }
      }
      n.children.forEach(visit);
    }
    doc.root.children.forEach(visit);
    if (i) css += "}";
  }
  return { css, sources };
}
