<script setup lang="ts">
import {
  computed,
  ref,
  shallowRef,
  onMounted,
  onUnmounted,
  watch,
  nextTick,
} from "vue";
import {
  Layers,
  Monitor,
  Tablet,
  Smartphone,
  Undo2,
  Redo2,
  ChevronDown,
  SquareDashed,
  Columns2,
  Type,
  AlignLeft,
  Link,
  Image,
  File,
  Square,
  Trash2,
  Copy,
  ArrowUp,
  ArrowDown,
  IndentIncrease,
  IndentDecrease,
} from "lucide-vue-next";
import type { Block, PageDoc } from "../../packages/renderer/types";
import { registry, containers, compileStyles } from "../../packages/renderer";
import { command, tree, hit } from "../../packages/editor-core";
import schema from "../../contracts/page.v2.schema.json";
import {
  componentNames,
  optionName,
  styleSourceName,
  styleStates,
} from "./editor-labels";
import ThemePanel from "./Theme.vue";
import { validateDocument } from "../../packages/renderer/validate";
import type { Theme } from "../../packages/renderer/types";
function replaceDocument(d: PageDoc) {
  try {
    const next = validateDocument(d, Object.keys(props.assets));
    history.value = [...history.value.slice(-99), state()];
    future.value = [];
    apply({
      doc: next,
      id: tree(next).some((r) => r.n.id === id.value) ? id.value : null,
    });
  } catch (e) {
    error.value = String(e);
  }
}
function updateTheme(theme: Theme) {
  replaceDocument({ ...doc.value, theme });
}
defineExpose({ replaceDocument });
const mode = ref("normal");
const overrides = computed(() =>
  mode.value === "normal"
    ? node.value?.style_overrides || {}
    : node.value?.states?.[mode.value] || {},
);
function setLayer(group: Record<string, string | number>) {
  const layers = { ...overrides.value, [bp.value]: group };
  run(
    "update",
    "",
    "",
    mode.value === "normal"
      ? { style_overrides: layers }
      : { states: { ...node.value?.states, [mode.value]: layers } },
  );
}
import { connect } from "./channel";
const props = defineProps<{
  initial: PageDoc;
  assets: Record<string, ArrayBuffer>;
  route: string;
}>();
const emit = defineEmits<{ change: [doc: PageDoc] }>();
const doc = shallowRef(props.initial),
  id = ref<string | null>(
    tree(props.initial).find((r) => r.n.type === "Heading")?.n.id || null,
  );
const rows = computed(() => tree(doc.value)),
  current = computed(() => rows.value.find((r) => r.n.id === id.value)),
  node = computed(() => current.value?.n);
const icons: Record<string, typeof File> = {
  PageRoot: File,
  Grid: Columns2,
  Div: Square,
  Button: Link,
  Divider: AlignLeft,
  CollectionList: File,
  ArticleDetail: File,
  Section: SquareDashed,
  Container: Square,
  Flex: Columns2,
  Heading: Type,
  Text: AlignLeft,
  Link,
  Image,
};
const labels: Record<string, string> = {
  collection: "集合标识",
  grid_template_columns: "网格列",
  border_width: "边框宽度",
  border_style: "边框样式",
  border_color: "边框颜色",
  font_family: "字体",
  text: "文本",
  href: "链接地址",
  level: "标题级别",
  variant: "外观",
  asset_id: "图片",
  alt: "替代文字",
  width: "宽度",
  max_width: "最大宽度",
  min_height: "最小高度",
  margin: "外边距",
  padding: "内边距",
  gap: "间距",
  color: "文字颜色",
  background_color: "背景色",
  border_radius: "圆角",
  font_size: "字体大小",
  font_weight: "字重",
  flex_direction: "排列",
  align_items: "交叉轴",
  justify_content: "主轴",
  text_align: "对齐",
};
const options: Record<string, (string | number)[]> = {
  level: [1, 2, 3, 4, 5, 6],
  variant: ["plain", "button"],
};
for (const [k, v] of Object.entries(schema.$defs.styles.properties))
  if ("enum" in v) options[k] = v.enum;
const devices = [Monitor, Tablet, Smartphone],
  widths = computed(() => {
    const t = doc.value.theme || { mobile: 767, tablet: 991 };
    return [
      Math.max(t.tablet + 1, 1080),
      Math.min(t.tablet, Math.max(t.mobile + 1, 820)),
      Math.min(t.mobile, 390),
    ];
  }),
  device = ref(window.innerWidth < 600 ? 2 : 0),
  bp = computed(() => ["base", "tablet", "mobile"][device.value]);
const tab = ref("结构"),
  mobile = ref("画布"),
  error = ref(""),
  zoom = ref(0),
  space = ref(800);
const scale = computed(
  () => zoom.value || Math.min(1, space.value / widths.value[device.value]),
);
const frame = ref<HTMLIFrameElement>(),
  stage = ref<HTMLElement>();
let channel: ReturnType<typeof connect>, observer: ResizeObserver;
function paint() {
  try {
    channel?.update(doc.value, props.route, props.assets, id.value);
  } catch (e) {
    error.value = String(e);
  }
}
function reconnect() {
  channel?.close();
  channel = connect(
    frame.value!,
    (v) => {
      id.value = v;
    },
    paint,
    canvasDrop,
  );
}
onMounted(() => {
  observer = new ResizeObserver(
    () => (space.value = Math.max(250, stage.value!.clientWidth - 32)),
  );
  observer.observe(stage.value!);
  reconnect();
});
onUnmounted(() => {
  observer?.disconnect();
  channel?.close();
});
watch(id, (v) => channel?.select(v));
watch(() => props.assets, paint);
const history = shallowRef<{ doc: PageDoc; id: string | null }[]>([]),
  future = shallowRef<typeof history.value>([]);
const state = () => ({ doc: doc.value, id: id.value });
function apply(next: ReturnType<typeof state>) {
  doc.value = next.doc;
  id.value = next.id;
  emit("change", next.doc);
  paint();
}
function undo(redo = false) {
  const [a, b] = redo ? [future, history] : [history, future];
  if (a.value.length) {
    b.value = [...b.value, state()];
    apply(a.value.at(-1)!);
    a.value = a.value.slice(0, -1);
  }
}
function run(
  kind: string,
  target = "",
  position = "inside",
  patch: Partial<Block> = {},
  source = id.value || doc.value.root.id,
) {
  try {
    if (kind === "add" && target === "Image") {
      const aid = Object.keys(props.assets)[0];
      if (!aid) throw Error("请先在资源中上传图片");
      patch = { props: { asset_id: aid, alt: "" } };
    }
    const next = command(doc.value, source, kind, target, position, patch);
    if (JSON.stringify(next.doc) === JSON.stringify(doc.value)) return;
    history.value = [...history.value.slice(-99), state()];
    future.value = [];
    error.value = "";
    apply(next);
  } catch (e) {
    error.value = "修改失败，请检查取值或位置。" + String(e);
  }
}
function field(k: string, value: string, style = false) {
  const n = node.value!;
  const v = ["level", "font_weight"].includes(k) ? Number(value) : value;
  if (style) {
    const key = bp.value,
      group = { ...overrides.value[key] };
    if (value === "") delete group[k];
    else group[k] = v;
    setLayer(group);
  } else run("update", "", "", { props: { ...n.props, [k]: v } });
}
function move(dir: string) {
  const p = current.value?.parent,
    n = node.value;
  if (!p || !n) return;
  const i = p.children.indexOf(n);
  if (dir === "out" && p !== doc.value.root) run("move", p.id, "after");
  else if (dir === "in" && i > 0) run("move", p.children[i - 1].id);
  else if (dir === "up" && i > 0) run("move", p.children[i - 1].id, "before");
  else if (dir === "down" && i < p.children.length - 1)
    run("move", p.children[i + 1].id, "after");
}
const drag = ref(""),
  over = ref(""),
  position = ref("");
function hover(e: DragEvent, n: Block) {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  over.value = n.id;
  position.value =
    n === doc.value.root ? "inside" : hit(n.type, (e.clientY - r.y) / r.height);
}
let pendingDrop = "";
function canvasDrop(target: string, where: string, source: string) {
  const from = source || pendingDrop;
  pendingDrop = "";
  if (!from) return;
  if (from.startsWith("+")) run("add", from.slice(1), where, {}, target);
  else run("move", target, where, {}, from);
}
function canvasHit(e: DragEvent, action: string) {
  if (!drag.value) return;
  const stageRect = stage.value!.getBoundingClientRect();
  if (action === "hover") {
    if (e.clientY > stageRect.bottom - 40) stage.value!.scrollBy(0, 18);
    if (e.clientY < stageRect.top + 40) stage.value!.scrollBy(0, -18);
  }
  const r = frame.value!.getBoundingClientRect();
  if (action === "drop") pendingDrop = drag.value;
  channel.hit(
    (e.clientX - r.left) / scale.value,
    (e.clientY - r.top) / scale.value,
    action,
  );
}
function drop() {
  if (drag.value) run("move", over.value, position.value, {}, drag.value);
  drag.value = over.value = "";
}
const refs = computed(() => {
  const sources = compileStyles(doc.value).sources[id.value || ""]?.[bp.value];
  return Object.fromEntries(
    Object.entries(sources || {}).map(([key, source]) => [
      key,
      styleSourceName(source),
    ]),
  );
});
function add(type: string) {
  run("add", type);
  nextTick(() => {
    if (!error.value) tab.value = "结构";
  });
}
const groups = {
  布局: [
    "flex_direction",
    "align_items",
    "justify_content",
    "gap",
    "grid_template_columns",
  ],
  尺寸: ["width", "max_width", "min_height", "margin", "padding"],
  字体: ["font_size", "font_weight", "text_align", "color", "font_family"],
  外观: [
    "background_color",
    "border_radius",
    "border_width",
    "border_style",
    "border_color",
  ],
};
const moveTitles: Record<string, string> = {
  up: "上移",
  down: "下移",
  in: "移入上一项",
  out: "移出当前容器",
};
</script>
<template>
  <div class="editor" @keydown.esc="drag = over = ''">
    <header>
      <strong><Layers color="#5047ee" />StaticWeb</strong><slot name="status" />
      <div class="tools">
        <button aria-label="撤销" :disabled="!history.length" @click="undo()">
          <Undo2 /></button
        ><button
          aria-label="重做"
          :disabled="!future.length"
          @click="undo(true)"
        >
          <Redo2 />
        </button>
        <i /><button
          v-for="(icon, i) in devices"
          :key="i"
          :aria-label="['桌面', '平板', '手机'][i]"
          :class="{ active: device === i }"
          @click="device = i"
        >
          <component :is="icon" />
        </button>
        <select v-model="zoom" aria-label="缩放">
          <option :value="0">适应</option>
          <option v-for="z in [0.5, 0.75, 1, 1.5]" :key="z" :value="z">
            {{ z * 100 }}%
          </option>
        </select>
      </div>
      <slot name="actions" />
    </header>
    <aside :class="{ open: mobile === '导航' }">
      <nav>
        <button
          v-for="t in ['结构', '组件', '页面', '资源']"
          :key="t"
          :class="{ chosen: tab === t }"
          @click="tab = t"
        >
          {{ t }}
        </button>
      </nav>
      <div v-if="tab === '结构'" class="tree">
        <button
          v-for="{ n, depth } in rows"
          :key="n.id"
          :draggable="depth > 0"
          :data-node="n.id"
          :style="{ paddingLeft: depth * 14 + 4 + 'px' }"
          :class="[n.id === id ? 'active' : '', over === n.id ? position : '']"
          @keydown.alt.up.prevent="
            id = n.id;
            move('up');
          "
          @keydown.alt.down.prevent="
            id = n.id;
            move('down');
          "
          @keydown.alt.left.prevent="
            id = n.id;
            move('out');
          "
          @keydown.alt.right.prevent="
            id = n.id;
            move('in');
          "
          @click="id = n.id"
          @dragstart="drag = n.id"
          @dragend="drag = over = ''"
          @dragover.prevent="hover($event, n)"
          @drop.prevent="drop"
        >
          <ChevronDown
            :style="{ opacity: containers.includes(n.type) ? 1 : 0 }"
          /><component :is="icons[n.type]" />{{
            n.name || componentNames[n.type]
          }}
        </button>
        <p v-if="!doc.root.children.length">在「组件」中添加第一项</p>
      </div>
      <div v-else-if="tab === '组件'" class="tree">
        <button
          v-for="(_, type) in registry"
          :key="type"
          draggable="true"
          @dragstart="drag = '+' + String(type)"
          @dragend="
            drag = '';
            channel.hit(0, 0, 'cancel');
          "
          @click="add(String(type))"
        >
          <component :is="icons[type]" />{{ componentNames[type] }}
        </button>
      </div>
      <div v-else :key="tab">
        <slot :name="tab === '页面' ? 'pages' : 'assets'" />
      </div>
    </aside>
    <main ref="stage">
      <div
        class="paper"
        :style="{
          width: widths[device] * scale + 'px',
          height: Math.max(520, 850 * scale) + 'px',
        }"
      >
        <div
          v-if="drag"
          style="position: absolute; inset: 0; z-index: 3"
          @dragover.prevent="canvasHit($event, 'hover')"
          @dragleave="channel.hit(0, 0, 'cancel')"
          @drop.prevent="canvasHit($event, 'drop')"
        ></div>
        <iframe
          ref="frame"
          sandbox="allow-scripts"
          title="设计画布"
          :style="{
            width: widths[device] + 'px',
            height: Math.max(850, 520 / scale) + 'px',
            transform: 'scale(' + scale + ')',
          }"
        />
      </div>
    </main>
    <section :class="{ open: mobile === '属性' }" class="inspect">
      <template v-if="node && current?.parent">
        <h3>
          <component :is="icons[node.type]" />{{ componentNames[node.type]
          }}<span /><button title="复制" @click="run('duplicate')">
            <Copy /></button
          ><button title="删除" @click="run('remove')"><Trash2 /></button>
        </h3>
        <div class="order">
          <button
            v-for="(icon, key) in {
              up: ArrowUp,
              down: ArrowDown,
              in: IndentIncrease,
              out: IndentDecrease,
            }"
            :key="key"
            :title="moveTitles[key]"
            @click="move(key)"
          >
            <component :is="icon" />
          </button>
        </div>
        <article v-if="Object.keys(node.props).length">
          <label
            v-for="(v, k) in node.props"
            :key="node.id + k"
            :class="{ stack: k === 'text' }"
            >{{ labels[k] }}
            <textarea
              v-if="k === 'text'"
              :value="v"
              @change="
                field(k, ($event.target as HTMLTextAreaElement).value)
              " />
            <select
              v-else-if="options[k] || k === 'asset_id'"
              :value="v"
              @change="field(k, ($event.target as HTMLSelectElement).value)"
            >
              <option
                v-for="o in options[k] || Object.keys(assets)"
                :key="o"
                :value="o"
              >
                {{ optionName(k, o) }}
              </option>
            </select>
            <input
              v-else
              :value="v"
              @change="field(k, ($event.target as HTMLInputElement).value)"
          /></label>
        </article>
        <ThemePanel
          :doc="doc"
          :node="node"
          :bp="bp"
          @theme="updateTheme"
          @classes="run('update', '', '', { classes: $event })"
        />
        <article>
          <label
            >样式状态<select v-model="mode">
              <option
                v-for="(name, state) in styleStates"
                :key="state"
                :value="state"
              >
                {{ name }}
              </option>
            </select></label
          >
        </article>
        <template v-for="(keys, title) in groups" :key="title"
          ><article
            v-if="title !== '布局' || ['Grid', 'Flex'].includes(node.type)"
          >
            <b>{{ title }}</b>
            <label
              v-for="k in keys"
              :key="node.id + k + bp"
              :title="refs[k] || '组件默认'"
              >{{ labels[k] }}
              <select
                v-if="options[k]"
                :value="overrides[bp]?.[k] ?? ''"
                @change="
                  field(k, ($event.target as HTMLSelectElement).value, true)
                "
              >
                <option value="">继承</option>
                <option v-for="opt in options[k]" :key="opt" :value="opt">
                  {{ optionName(k, opt) }}
                </option>
              </select>
              <input
                v-else
                :value="overrides[bp]?.[k]"
                :placeholder="refs[k] || '继承'"
                @change="
                  field(k, ($event.target as HTMLInputElement).value, true)
                "
            /></label></article
        ></template>
        <button @click="setLayer({})">重置此断点</button>
      </template>
      <p v-else>点选组件以编辑内容和样式</p>
      <button @click="reconnect">重新连接画布</button>
    </section>
    <footer>
      <button
        v-for="t in ['导航', '画布', '属性']"
        :key="t"
        :class="{ active: mobile === t }"
        @click="mobile = t"
      >
        {{ t }}
      </button>
    </footer>
    <button v-if="error" class="error" @click="error = ''">
      {{ error }} ×
    </button>
  </div>
</template>
