<script setup lang="ts">
import { ref, nextTick } from "vue";
import { api } from "./api";
import type { PageDoc } from "../../packages/renderer/types";
import { migrate, validateDocument } from "../../packages/renderer/validate";
import { tree, uid } from "../../packages/editor-core";
const props = defineProps<{
  pid: string;
  doc: PageDoc;
  revision: number;
  save: () => Promise<void>;
}>();
const emit = defineEmits<{
  replace: [doc: PageDoc];
  revision: [revision: number];
}>();
const kind = ref("template"),
  name = ref(""),
  message = ref("");
const layouts = ref<
    { name: string; kind: string; layout_id: string; document: PageDoc }[]
  >([]),
  history = ref<{ revision_no: number; document: PageDoc }[]>([]);
async function load() {
  layouts.value = await api("layouts");
  history.value = await api("pages/" + props.pid + "/history");
}
async function store(remove = "") {
  try {
    await props.save();
    await nextTick();
    if (
      !remove &&
      ["header", "footer"].includes(kind.value) &&
      !confirm("替换全站布局？将在下次构建生效。")
    )
      return;
    const r = remove
      ? await api(
          "layouts/" + remove + "?expected_site_revision=" + props.revision,
          "DELETE",
        )
      : await api("layouts", "POST", {
          kind: kind.value,
          name: name.value,
          document: props.doc,
          expected_site_revision: props.revision,
        });
    emit("revision", r.site_revision);
    message.value = "已更新";
    await load();
  } catch (e) {
    message.value = String(e);
  }
}
function use(source: PageDoc, append = false) {
  try {
    const copy = migrate(validateDocument(JSON.parse(JSON.stringify(source))));
    copy.document_id = props.doc.document_id;
    if (append) {
      for (const { n } of tree(copy)) n.id = uid();
      copy.root.children.unshift(...props.doc.root.children);
      copy.theme = props.doc.theme || copy.theme;
    }
    emit("replace", copy);
  } catch (e) {
    message.value = String(e);
  }
}
function download() {
  const a = document.createElement("a");
  a.download = "layout.json";
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(props.doc)], { type: "application/json" }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
async function read(e: Event) {
  try {
    const file = (e.target as HTMLInputElement).files![0];
    if (file.size > 1048576) throw Error("模板超限");
    use(JSON.parse(await file.text()));
  } catch (e) {
    message.value = String(e);
  }
}
</script>
<template>
  <article>
    <details @toggle="load">
      <summary>模板、布局与历史</summary>
      <label
        >保存为<select v-model="kind">
          <option value="template">页面模板</option>
          <option value="block">复用区块</option>
          <option value="header">全站页头</option>
          <option value="footer">全站页尾</option>
        </select></label
      >
      <label>名称<input v-model="name" /></label>
      <button @click="store()">保存当前布局</button>
      <p v-if="message">{{ message }}</p>
      <div v-for="l in layouts" :key="l.layout_id" class="buttons">
        <button @click="use(l.document, l.kind === 'block')">
          {{ l.name }}</button><button @click="store(l.layout_id)">移除</button>
      </div>
      <button @click="download">导出模板</button>
      <label class="stack"
        >导入模板<input type="file" accept=".json" @change="read"
      /></label>
      <details>
        <summary>载入历史版本</summary>
        <button
          v-for="v in history"
          :key="v.revision_no"
          @click="use(v.document)"
        >
          修订 {{ v.revision_no }}
        </button>
      </details>
    </details>
  </article>
</template>
