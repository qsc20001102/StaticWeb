<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { api } from "./api";
import { componentNames } from "./editor-labels";
import type { PageDoc } from "../../packages/renderer/types";
const props = defineProps<{
  revision: number;
  doc: PageDoc;
  assets: { asset_id: string; alt: string }[];
}>();
const emit = defineEmits<{ close: []; revision: [n: number] }>();
type Collection = {
  title: string;
  slug: string;
  fields: string[];
  template?: PageDoc;
};
type Item = {
  entry_id?: string;
  title: string;
  slug: string;
  body: string;
  summary: string;
  collection: string;
  fields: Record<string, string>;
  cover: string | null;
  status: string;
  published_at: string | null;
};
const blank = (collection = "articles"): Item => ({
  collection,
  title: "",
  slug: "",
  body: "",
  summary: "",
  fields: {},
  cover: null,
  status: "draft",
  published_at: null,
});
const item = ref(blank()),
  cols = ref<Collection[]>([]),
  entries = ref<Item[]>([]),
  message = ref("");
const label = ref(""),
  key = ref(""),
  fields = ref(""),
  useTemplate = ref(false);
const active = computed(() =>
  cols.value.find((c) => c.slug === item.value.collection),
);
async function load() {
  cols.value = await api("collections");
  entries.value = await api("entries");
}
onMounted(() => load().catch((e) => (message.value = e.message)));
async function write(kind: string) {
  try {
    let res;
    if (kind === "collection") {
      res = await api("collections", "POST", {
        title: label.value,
        slug: key.value,
        fields: fields.value.split(/[,， ]+/).filter(Boolean),
        template: useTemplate.value ? props.doc : null,
      });
      item.value = blank(res.slug);
    } else if (kind === "delete") {
      if (!confirm("确认删除这篇内容？")) return;
      res = await api(
        "entries/" +
          item.value.entry_id +
          "?expected_site_revision=" +
          props.revision,
        "DELETE",
      );
      item.value = blank(item.value.collection);
    } else {
      const { entry_id, ...body } = item.value;
      res = await api(
        entry_id ? "entries/" + entry_id : "entries",
        entry_id ? "PUT" : "POST",
        {
          ...body,
          published_at: body.published_at || null,
          expected_site_revision: props.revision,
        },
      );
      item.value.entry_id = res.entry_id;
    }
    emit("revision", res.site_revision);
    await load();
    message.value = "内容已保存";
  } catch (e) {
    message.value = String(e);
  }
}
</script>
<template>
  <div class="shade">
    <section class="panel content">
      <header>
        <h2>文章与集合</h2>
        <button @click="emit('close')">关闭</button>
      </header>
      <article>
        <details>
          <summary>配置集合</summary>
          <label>名称<input v-model="label" /></label
          ><label>标识<input v-model="key" placeholder="works" /></label
          ><label
            >自定义字段<input v-model="fields" placeholder="year,location"
          /></label>
          <label
            >详情模板<input
              v-model="useTemplate"
              type="checkbox"
              :title="`使用当前页面中的${componentNames.ArticleDetail}组件`"
          /></label>
          <p>
            同标识将更新集合。启用详情模板时，当前页面需包含对应的{{
              componentNames.ArticleDetail
            }}组件。
          </p>
          <button @click="write('collection')">保存集合</button>
        </details>
        <label
          >当前集合<select
            :value="item.collection"
            @change="item = blank(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="c in cols" :key="c.slug" :value="c.slug">
              {{ c.title }}
            </option>
          </select></label
        >
        <div class="buttons">
          <button
            @click="
              item = blank(item.collection);
              message = '';
            "
          >
            ＋ 新内容
          </button>
          <button
            v-for="e in entries.filter((x) => x.collection === item.collection)"
            :key="e.entry_id"
            @click="
              item = JSON.parse(JSON.stringify(e));
              message = '';
            "
          >
            {{ e.title }}
          </button>
        </div>
      </article>
      <article>
        <label>文章标题<input v-model="item.title" /></label
        ><label>文章标识<input v-model="item.slug" /></label
        ><label>摘要<input v-model="item.summary" /></label
        ><label>正文<textarea v-model="item.body" rows="6" /></label>
        <label v-for="f in active?.fields" :key="f"
          >{{ f }}<input v-model="item.fields[f]"
        /></label>
        <label
          >封面<select v-model="item.cover">
            <option :value="null">无</option>
            <option v-for="a in assets" :key="a.asset_id" :value="a.asset_id">
              {{ a.alt || a.asset_id }}
            </option>
          </select></label
        >
        <label
          >发布时间<input
            v-model="item.published_at"
            placeholder="留空立即，或 ISO 8601 时间"
        /></label>
        <label
          >文章状态<select v-model="item.status">
            <option value="draft">草稿</option>
            <option value="published">加入下次构建</option>
          </select></label
        >
        <p>{{ message }}</p>
        <div class="buttons">
          <button class="primary" @click="write('entry')">保存内容</button
          ><button v-if="item.entry_id" @click="write('delete')">
            删除内容
          </button>
        </div>
      </article>
    </section>
  </div>
</template>
<style>
.content {
  width: min(630px, 94vw);
}
.content article {
  padding-block: 10px;
}
.content label {
  margin-top: 6px;
}
summary {
  cursor: pointer;
}
</style>
