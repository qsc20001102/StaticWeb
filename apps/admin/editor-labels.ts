export const componentNames: Record<string, string> = {
  PageRoot: "页面根节点",
  Section: "区段",
  Container: "容器",
  Flex: "弹性布局",
  Grid: "网格布局",
  Div: "通用区块",
  Heading: "标题",
  Text: "正文",
  Link: "链接",
  Button: "按钮",
  Image: "图片",
  Divider: "分割线",
  CollectionList: "集合列表",
  ArticleDetail: "文章详情",
};

export const styleStates = {
  normal: "默认",
  hover: "鼠标悬停",
  focus: "获得焦点",
  active: "按下",
};

export const breakpoints: Record<string, string> = {
  base: "基础样式",
  tablet: "平板断点",
  mobile: "手机断点",
};

const optionNames: Record<string, Record<string, string>> = {
  level: {
    1: "一级标题",
    2: "二级标题",
    3: "三级标题",
    4: "四级标题",
    5: "五级标题",
    6: "六级标题",
  },
  variant: { plain: "普通链接", button: "按钮样式" },
  flex_direction: { row: "横向", column: "纵向" },
  align_items: {
    stretch: "拉伸填满",
    center: "居中",
    "flex-start": "起点对齐",
    "flex-end": "终点对齐",
  },
  justify_content: {
    "flex-start": "起点对齐",
    center: "居中",
    "flex-end": "终点对齐",
    "space-between": "两端对齐",
  },
  text_align: { left: "左对齐", center: "居中", right: "右对齐" },
  font_weight: {
    400: "常规（400）",
    500: "中等（500）",
    600: "半粗（600）",
    700: "粗体（700）",
  },
  grid_template_columns: {
    "1fr": "一列",
    "1fr 1fr": "两列等宽",
    "1fr 1fr 1fr": "三列等宽",
    "1fr 1fr 1fr 1fr": "四列等宽",
  },
  border_style: { solid: "实线", dashed: "虚线", dotted: "点线", none: "无" },
  font_family: {
    "system-ui": "系统字体",
    "sans-serif": "无衬线字体",
    serif: "衬线字体",
    monospace: "等宽字体",
  },
};

export function optionName(field: string, value: string | number) {
  return optionNames[field]?.[value] ?? value;
}

export function styleSourceName(source: string) {
  const [layer, classLayer] = source.split(".");
  return classLayer
    ? `${layer} · ${breakpoints[classLayer]}`
    : breakpoints[layer];
}
