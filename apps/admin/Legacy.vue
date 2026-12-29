<script setup lang="ts">
import { randomId } from "../../packages/editor-core/random";
import { ref, shallowRef, onMounted, computed } from "vue";
import Releases from "./Releases.vue";
const showVersions = ref(false);
import { delivery } from "./delivery";
const { build, phase, src, route, visible, preview, start, clear } = delivery();
async function showPreview() {
  await save();
  await start(site.value.site_revision);
}
import { Layers, Check, Eye } from "lucide-vue-next";
import Editor from "./Editor.vue";
import { api, Failure, client } from "./api";
import type { PageDoc } from "../../packages/renderer/types";
import { migrate, validateDocument } from "../../packages/renderer/validate";
import { tree } from "../../packages/editor-core";
import home from "../../contracts/fixtures/home.v1.json";
import about from "../../contracts/fixtures/about.v1.json";
import photo from "../../contracts/forest.png";
import Content from "./Content.vue";
const content = ref(false),
  seo = ref("");
async function manageImage(aid: string, e?: Event) {
  await save();
  let data;
  if (e) {
    const file = (e.target as HTMLInputElement).files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    form.append("alt", file.name);
    data = await api("assets/" + aid, "PUT", form);
  } else {
    if (!confirm("从素材库移除这张图片？")) return;
    data = await api("assets/" + aid, "DELETE");
  }
  site.value.site_revision = data.site_revision;
  await media();
}
type Page = {
  seo: string;
  page_id: string;
  name: string;
  slug: string;
  route: string;
  is_home: number;
};
type Asset = { asset_id: string; alt: string; sha256: string };
const auth = ref(false),
  loading = ref(true),
  username = ref("admin"),
  password = ref(""),
  error = ref(""),
  info = ref("");
const site = ref({ title: "", site_revision: 0 }),
  pages = ref<Page[]>([]),
  assets = shallowRef<Record<string, ArrayBuffer>>({}),
  items = ref<Asset[]>([]);
const current = ref(""),
  revision = ref(0),
  seq = ref(0),
  saved = ref(0),
  saving = ref(false),
  conflict = ref(0),
  version = ref(0);
const draft = shallowRef<PageDoc>(),
  page = computed(() => pages.value.find((p) => p.page_id === current.value));
const dirty = computed(() => seq.value !== saved.value);
const status = computed(() =>
  conflict.value
    ? "冲突"
    : saving.value
      ? "保存中"
      : dirty.value
        ? "未保存"
        : "已保存",
);
const name = ref(""),
  slug = ref(""),
  busy = ref(false);
async function attempt(fn: () => Promise<unknown>) {
  try {
    error.value = info.value = "";
    await fn();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "连接失败";
  }
}
async function session() {
  auth.value = (await api("auth/session")).authenticated;
  if (auth.value) await refresh();
}
onMounted(async () => {
  await attempt(session);
  loading.value = false;
});
window.addEventListener("beforeunload", (e) => {
  if (dirty.value) {
    e.preventDefault();
    e.returnValue = true;
  }
});
async function login() {
  await api("auth/login", "POST", {
    username: username.value,
    password: password.value,
  });
  password.value = "";
  auth.value = true;
  await refresh();
}
async function logout() {
  if (dirty.value && !confirm("放弃未保存的内容并退出？")) return;
  await api("auth/logout", "POST");
  seq.value = saved.value;
  location.reload();
}
async function media() {
  items.value = await api("assets");
  const next: Record<string, ArrayBuffer> = {};
  for (const item of items.value) {
    const { data, response } = await client.GET("/api/assets/{aid}/content", {
      params: { path: { aid: item.asset_id } },
      parseAs: "arrayBuffer",
    });
    if (!response.ok || !data) throw Error("图片读取失败");
    next[item.asset_id] = data;
  }
  assets.value = next;
}
async function refresh(id = "") {
  site.value = await api("site");
  pages.value = await api("pages");
  await media();
  if (pages.value.length) await open(id || pages.value[0].page_id);
}
async function open(id: string) {
  const data = await api("pages/" + id + "/document");
  draft.value = migrate(data.document);
  revision.value = data.revision_no;
  site.value.site_revision = data.site_revision;
  current.value = id;
  seq.value = saved.value = conflict.value = 0;
  version.value++;
  name.value = page.value!.name;
  seo.value = page.value!.seo;
  slug.value = page.value!.slug;
  pending = undefined;
}
let timer: number,
  flight: Promise<void> | undefined,
  pending:
    | {
        key: string;
        seq: number;
        doc: PageDoc;
        rev: number;
      }
    | undefined;
function edit(doc: PageDoc) {
  if (doc.document_id !== draft.value?.document_id) {
    error.value = "页面已切换，请重新选择组件";
    return;
  }
  draft.value = doc;
  seq.value++;
  clearTimeout(timer);
  timer = window.setTimeout(() => {
    if (!conflict.value) attempt(save);
  }, 1000);
}
async function flush() {
  if (conflict.value) throw Error("请先处理草稿冲突");
  saving.value = true;
  try {
    while (dirty.value) {
      pending ??= {
        seq: seq.value,
        doc: draft.value!,
        rev: revision.value,
        key: randomId(),
      };
      const data = await api(
        "pages/" + current.value + "/document",
        "PUT",
        { expected_revision_no: pending.rev, document: pending.doc },
        pending.key,
      );
      saved.value = pending.seq;
      pending = undefined;
      revision.value = data.revision_no;
      site.value.site_revision = data.site_revision;
    }
  } catch (e) {
    if (e instanceof Failure && e.status === 422) pending = undefined;
    if (e instanceof Failure && e.status === 409)
      conflict.value = e.details.actual_revision_no || -1;
    throw e;
  } finally {
    saving.value = false;
    flight = undefined;
  }
}
async function save() {
  clearTimeout(timer);
  if (!dirty.value) return;
  return (flight ??= flush());
}
async function select(e: Event) {
  const s = e.target as HTMLSelectElement,
    id = s.value;
  s.value = current.value;
  if (busy.value) return;
  busy.value = true;
  try {
    await save();
    await open(id);
  } finally {
    busy.value = false;
  }
}
async function upload(file: File) {
  const form = new FormData();
  form.append("file", file);
  form.append("alt", file.name);
  const item = await api("assets", "POST", form);
  site.value.site_revision = item.site_revision;
  return item.asset_id;
}
async function createPage(copy = false) {
  await save();
  const data = await api("pages", "POST", {
    name: name.value,
    slug: slug.value,
    copy_from: copy ? current.value : null,
  });
  await refresh(data.page_id);
}
async function sample() {
  if (busy.value) return;
  busy.value = true;
  try {
    const file = new File([await (await fetch(photo)).blob()], "forest.png", {
      type: "image/png",
    });
    const aid = await upload(file);
    let first = "";
    for (const [label, path, source] of [
      ["首页", "home", home],
      ["关于", "about", about],
    ] as const) {
      const data = await api("pages", "POST", { name: label, slug: path });
      const doc = validateDocument(structuredClone(source));
      doc.document_id = data.document.document_id;
      for (const { n } of tree(doc))
        if (n.type === "Image") {
          n.props.asset_id = aid;
          n.style_overrides.base.width = "46%";
          n.style_overrides.mobile = { width: "100%" };
        }
      if (path === "home") {
        first = data.page_id;
        doc.root.children[0].style_overrides.base.padding = "72px";
      }
      await api("pages/" + data.page_id + "/document", "PUT", {
        document: doc,
        expected_revision_no: 1,
      });
    }
    await refresh(first);
  } finally {
    busy.value = false;
  }
}
async function meta(action: string) {
  await save();
  const expected_site_revision = site.value.site_revision,
    url = "pages/" + current.value;
  if (action === "delete") {
    if (!confirm("确认删除此页面？")) return;
    await api(
      url + "?expected_site_revision=" + expected_site_revision,
      "DELETE",
    );
  } else
    await api(
      url,
      "PATCH",
      action === "home"
        ? { expected_site_revision, is_home: true }
        : {
            expected_site_revision,
            name: name.value,
            slug: slug.value,
            seo: seo.value,
          },
    );
  await refresh(action === "delete" ? "" : current.value);
}
async function rename() {
  const title = prompt("站点名称", site.value.title);
  if (title)
    site.value = await api("site", "PATCH", {
      title,
      expected_site_revision: site.value.site_revision,
    });
}
function download() {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(draft.value)], { type: "application/json" }),
  );
  a.download = "草稿.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
async function pick(e: Event) {
  const el = e.target as HTMLInputElement;
  if (el.files?.[0]) {
    await upload(el.files[0]);
    await media();
    el.value = "";
    info.value = "上传完成";
  }
}
const oldPass = ref(""),
  newPass = ref("");
async function passwordChange() {
  await api("auth/password", "POST", {
    current_password: oldPass.value,
    new_password: newPass.value,
  });
  oldPass.value = newPass.value = "";
  info.value = "已修改密码，其他会话已失效";
}
async function saveCopy() {
  const slug = prompt("新页面路径标识");
  if (!slug || !draft.value) return;
  const copy = await api("pages", "POST", { name: name.value + " 副本", slug });
  await api("pages/" + copy.page_id + "/document", "PUT", {
    document: { ...draft.value, document_id: copy.document.document_id },
    expected_revision_no: 1,
  });
  await refresh(copy.page_id);
}
async function windowConfirm() {
  if (confirm("覆盖本地草稿？")) await open(current.value);
}
import Library from "./Library.vue";
const editor = ref<InstanceType<typeof Editor>>();
async function updateSiteTheme() {
  if (!draft.value?.theme) throw Error("请先设置变量或公共类");
  if (!confirm("将本页主题应用到全部 " + pages.value.length + " 个页面？"))
    return;
  await save();
  await api("styles", "PUT", {
    theme: draft.value.theme,
    expected_site_revision: site.value.site_revision,
  });
  await refresh(current.value);
}
</script>
<template>
  <div v-if="loading" class="welcome">正在载入…</div>
  <div v-else-if="!auth" class="welcome">
    <form @submit.prevent="attempt(login)">
      <strong><Layers color="#5047ee" />StaticWeb</strong>
      <h2>登录站点管理</h2>
      <label class="stack"
        >用户名<input
          v-model="username"
          autocomplete="username"
          required /></label
      ><label class="stack"
        >密码<input
          v-model="password"
          type="password"
          autocomplete="current-password"
          required /></label
      ><button class="primary">登录</button>
    </form>
  </div>
  <div v-else-if="!draft" class="welcome">
    <form @submit.prevent="attempt(() => createPage())">
      <strong><Layers color="#5047ee" />StaticWeb</strong>
      <h2>创建第一个页面</h2>
      <label class="stack"
        >页面名称<input v-model="name" required placeholder="首页" /></label
      ><label class="stack"
        >路径标识<input v-model="slug" required placeholder="home" /></label
      ><button class="primary" :disabled="busy">创建空白页</button
      ><button type="button" :disabled="busy" @click="attempt(sample)">
        使用示例站
      </button>
    </form>
  </div>
  <Editor
    ref="editor"
    v-else
    :inert="busy"
    :key="version"
    :initial="draft"
    :assets="assets"
    :route="page?.route || '/'"
    @change="edit"
  >
    <template #status
      ><select
        aria-label="当前页面"
        :value="current"
        :disabled="saving"
        @change="attempt(() => select($event))"
      >
        <option v-for="p in pages" :key="p.page_id" :value="p.page_id">
          {{ p.name }}
        </option></select
      ><small
        ><Check v-if="!dirty" color="#219760" />{{ status }}</small
      ></template
    >
    <template #actions
      ><button :disabled="!!conflict || saving" @click="attempt(save)">
        保存</button
      ><button :disabled="!!phase" @click="attempt(showPreview)">
        <Eye />{{ phase || "预览" }}</button
      ><button class="primary" @click="showVersions = true">
        发布
      </button></template
    >
    <template #pages
      ><article>
        <button @click="attempt(rename)">{{ site.title }} · 修改</button>
        <div class="buttons">
          <button
            @click="
              attempt(async () => {
                await save();
                content = true;
              })
            "
          >
            文章与集合
          </button>
        </div>
        <p>页面设置</p>
        <label class="stack">名称<input v-model="name" /></label
        ><label class="stack">标识<input v-model="slug" /></label
        ><label class="stack">搜索摘要<input v-model="seo" /></label>
        <div class="buttons">
          <button @click="attempt(() => meta('update'))">更新</button
          ><button @click="attempt(() => createPage())">新建</button
          ><button @click="attempt(() => createPage(true))">复制为新页</button
          ><button v-if="!page?.is_home" @click="attempt(() => meta('home'))">
            设为首页</button
          ><button v-if="!page?.is_home" @click="attempt(() => meta('delete'))">
            删除页
          </button>
        </div>
      </article>
      <article>
        <button @click="attempt(updateSiteTheme)">主题应用到全站</button>
        <details>
          <summary>修改密码</summary>
          <label class="stack"
            >现有密码<input
              type="password"
              v-model="oldPass"
              autocomplete="current-password" /></label
          ><label class="stack"
            >新密码<input
              type="password"
              v-model="newPass"
              autocomplete="new-password" /></label
          ><button @click="attempt(passwordChange)">确认修改</button>
        </details>
        <button @click="attempt(logout)">退出登录</button>
      </article>
      <Library
        :doc="draft"
        :revision="site.site_revision"
        :pid="current"
        :save="save"
        @replace="editor?.replaceDocument($event)"
        @revision="site.site_revision = $event"
    /></template>
    <template #assets
      ><article>
        <input
          type="file"
          accept="image/jpeg,image/webp,image/png"
          @change="attempt(() => pick($event))"
        />
        <figure v-for="a in items" :key="a.asset_id">
          <img :src="'/api/assets/' + a.asset_id + '/content'" />
          <figcaption>{{ a.alt }} · {{ a.asset_id }}</figcaption>
          <label class="stack"
            >替换图片<input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              @change="attempt(() => manageImage(a.asset_id, $event))" /></label
          ><button @click="attempt(() => manageImage(a.asset_id))">
            移除图片
          </button>
        </figure>
      </article></template
    > </Editor
  ><Content
    v-if="content && draft"
    :doc="draft"
    :assets="items"
    :revision="site.site_revision"
    @revision="site.site_revision = $event"
    @close="content = false"
  />
  <div
    v-if="visible && build"
    class="preview"
    :data-preview="build.preview_url"
  >
    <header>
      预览修订 {{ build.site_revision }} · 当前草稿 {{ site.site_revision
      }}<select
        v-model="route"
        aria-label="预览页面"
        @change="attempt(preview)"
      >
        <option v-for="r in build.manifest.routes" :key="r">
          {{ r }}
        </option></select
      ><button
        @click="
          visible = false;
          clear();
        "
      >
        关闭预览
      </button>
      <button class="primary" @click="showVersions = true">发布此版本</button>
    </header>
    <iframe title="构建预览" sandbox="" :srcdoc="src" />
  </div>
  <Releases
    v-if="showVersions"
    :revision="site.site_revision"
    :build="build"
    :dirty="dirty"
    @close="showVersions = false"
  />
  <div v-if="conflict" class="conflict">
    服务器版本 {{ conflict }}，本地修改已保留。<button @click="download">
      下载草稿</button
    ><button @click="attempt(saveCopy)">另存为新页</button
    ><button @click="attempt(() => windowConfirm())">加载服务器版本</button>
  </div>
  <button v-if="error || info" class="error" @click="error = info = ''">
    {{ error || info }}
  </button>
</template>
<style>
.preview {
  position: fixed;
  inset: 0;
  background: white;
  z-index: 4;
  display: flex;
  flex-direction: column;
}
.preview header {
  padding: 12px;
  flex-wrap: wrap;
}
.preview iframe {
  flex: 1;
  width: 100%;
}
.welcome {
  min-height: 100dvh;
  display: grid;
  place-items: center;
  background: #eef1f6;
  padding: 16px;
}
.welcome form {
  width: min(380px, 100%);
  padding: 36px;
  background: white;
  box-shadow: 0 6px 38px #1923480c;
  border-radius: 14px;
}
.welcome input {
  padding: 10px;
}
.welcome button {
  width: 100%;
  margin-top: 16px;
  padding: 10px;
}
.welcome h2 {
  margin: 28px 0 18px;
}
.buttons,
.conflict,
small {
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
}
.buttons {
  margin-top: 16px;
}
.conflict {
  position: fixed;
  bottom: 120px;
  left: 50%;
  transform: translateX(-50%);
  padding: 16px;
  background: white;
  box-shadow: 0 4px 24px #1112;
  z-index: 5;
}
figure {
  margin: 14px 0;
  overflow-wrap: anywhere;
}
figure img {
  width: 100%;
  border-radius: 8px;
}
header > select {
  min-width: 100px;
  margin-left: 12px;
}
header small {
  color: #586378;
}
@media (max-width: 700px) {
  header > strong {
    font-size: 0;
    gap: 0;
  }
  header > select {
    margin: 0;
    min-width: 64px;
  }
  header small svg,
  header > button svg {
    display: none;
  }
  header small {
    font-size: 12px;
  }
  .primary {
    padding-inline: 11px;
  }
}
</style>
