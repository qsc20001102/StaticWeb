<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted, watch } from "vue";
import {
  BookOpen,
  Eye,
  EyeOff,
  Bookmark,
  Ellipsis,
  ChevronRight,
  Globe,
  Link2,
  FileText,
  Paperclip,
  Tag,
  Layers,
  Settings,
  Search,
  LogOut,
  Plus,
  Folder,
  Send,
  X,
  Trash2,
  Download,
  Upload,
  Check,
  ChevronLeft,
} from "lucide-vue-next";
import { api, Failure } from "./api";
import MenuRows from "./MenuRows.vue";
import Releases from "./Releases.vue";
import BuildProgress from "./BuildProgress.vue";
import { delivery } from "./delivery";
import "./knowledge.css";
import type { components } from "./generated";
import { provideConfirmation } from "./confirmation";
import Sheet from "./Sheet.vue";
import Appearance from "./Appearance.vue";
const { question, ask } = provideConfirmation();
type Config = Omit<components["schemas"]["Settings"], "expected_site_revision">;
type Article = {
  entry_id: string;
  title: string;
  slug: string;
  source_name: string | null;
  category: string;
  tags: string[];
  status: string;
  pinned: boolean;
  hidden: boolean;
  published_at: string | null;
  files: {
    asset_id: string;
    filename: string;
    mime_type: string;
    bytes: number;
  }[];
};
type Term = { id: number; kind: "category" | "tag"; name: string };
type State = Config & {
  terms: Term[];

  site_revision: number;
  articles: Article[];
};
const tabs = ["文章管理", "附件管理", "分类标签", "菜单配置", "站点属性"];
const icons = [FileText, Paperclip, Tag, Layers, Settings];
const state = ref<State>(),
  settings = ref<Config>(),
  tab = ref(0),
  username = ref("admin"),
  password = ref(""),
  busy = ref(false),
  loading = ref(true),
  error = ref(""),
  notice = ref(""),
  oldPass = ref(""),
  newPass = ref(""),
  versions = ref(false);
const { buildPhase, visible, preview, route, src, build, start, clear } =
  delivery();
const articles = computed(() => state.value?.articles || []);
const groups = [
  { kind: "category", label: "分类" },
  { kind: "tag", label: "标签" },
] as const;
const inputs = ref({ category: "", tag: "" });
const terms = (kind: string) =>
  state.value?.terms.filter((t) => t.kind === kind) || [];
const categories = computed(() => terms("category").map((t) => t.name));
const tags = computed(() => terms("tag").map((t) => t.name));
const routes = computed(() => [
  { title: "首页", url: "/" },
  ...groups.flatMap((g) =>
    terms(g.kind).map((t) => ({
      title: g.label + " · " + t.name,
      url: "/" + t.kind + "/" + t.id + "/",
    })),
  ),
  ...articles.value.map((a) => ({
    title: "文章 · " + a.title,
    url: "/articles/" + a.slug + "/",
  })),
]);
const more = ref<Article>();
const search = ref<HTMLInputElement>();
function searchShortcut(e: KeyboardEvent) {
  if (
    e.key !== "/" ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    document.querySelector("dialog[open]") ||
    visible.value ||
    (e.target as Element)?.matches("input,textarea,select")
  )
    return;
  if (search.value) {
    e.preventDefault();
    search.value.focus();
  }
}
onMounted(() => window.addEventListener("keydown", searchShortcut));
onUnmounted(() => window.removeEventListener("keydown", searchShortcut));
const source = ref<{ title: string; body: string }>();
const replacing = ref<Article>();
async function addTerm(kind: Term["kind"]) {
  await api("knowledge/terms", "POST", {
    kind,
    name: inputs.value[kind],
    ...revision(),
  });
  inputs.value[kind] = "";
  await refresh();
}
async function removeTerm(t: Term) {
  if (
    !(await ask(
      "删除「" + t.name + "」？",
      "所有相关文章都会解除关联，文章会保留。",
      "确认删除",
    ))
  )
    return;
  await api(
    "knowledge/terms/" +
      t.id +
      "?expected_site_revision=" +
      state.value!.site_revision,
    "DELETE",
  );
  await refresh();
}
async function readSource(a: Article) {
  const data = await api(path(a) + "/source");
  source.value = { title: a.title, body: data.body };
}
const query = ref(""),
  category = ref(""),
  tag = ref(""),
  status = ref(""),
  folder = ref(""),
  selected = ref<Article>(),
  meta = ref({ category: "", tags: [] as string[], date: "" });
const opened = computed(() =>
  articles.value.find((a) => a.entry_id === folder.value),
);
const checkedFiles = ref(new Set<string>());
const allChecked = computed(
  () =>
    !!opened.value?.files.length &&
    checkedFiles.value.size === opened.value.files.length,
);
watch(opened, () => checkedFiles.value.clear());
function toggleAll() {
  checkedFiles.value = new Set(
    allChecked.value ? [] : opened.value!.files.map((f) => f.asset_id),
  );
}
const rows = computed(() =>
  articles.value.filter(
    (a) =>
      (!category.value || category.value === a.category) &&
      (!tag.value || a.tags.includes(tag.value)) &&
      (!status.value || status.value === a.status) &&
      [a.title, a.category, ...a.tags, a.source_name]
        .join(" ")
        .toLowerCase()
        .includes(query.value.trim().toLowerCase()),
  ),
);
const upload = ref<HTMLInputElement>(),
  attachments = ref<HTMLInputElement>(),
  replacement = ref<HTMLInputElement>(),
  iconFile = ref<File>();
const asset = (id: string) => "/api/assets/" + id + "/content";
const path = (a: Article) => "knowledge/articles/" + a.entry_id;
const revision = () => ({ expected_site_revision: state.value!.site_revision });
function config(s: State): Config {
  const {
    title,
    description,
    icp,
    icon,
    menu,
    article_base_url,
    tone,
    icon_shape,
  } = s;
  return {
    title,
    tone,
    icon_shape,
    article_base_url,
    description,
    icp,
    icon,
    menu: JSON.parse(JSON.stringify(menu)),
  };
}
const dirty = computed(
  () =>
    !!state.value &&
    (!!iconFile.value ||
      JSON.stringify(config(state.value)) !== JSON.stringify(settings.value)),
);
window.addEventListener("beforeunload", (e) => {
  if (dirty.value) e.preventDefault();
});
let timer: number;
async function act(fn: () => Promise<unknown>, text = "") {
  if (busy.value) return;
  busy.value = true;
  clearTimeout(timer);
  notice.value = error.value = "";
  try {
    await fn();
    notice.value = text;
    timer = window.setTimeout(() => (notice.value = ""), 3200);
  } catch (e) {
    if (e instanceof Failure && e.status === 401 && state.value)
      location.reload();
    error.value = e instanceof Error ? e.message : "连接失败";
  } finally {
    busy.value = false;
  }
}
async function refresh() {
  const s: State = await api("knowledge");
  state.value = s;
  settings.value = config(s);
  iconFile.value = undefined;
  build.value = undefined;
}
onMounted(async () => {
  await act(async () => {
    if ((await api("auth/session")).authenticated) await refresh();
  });
  loading.value = false;
});
async function login() {
  await api("auth/login", "POST", {
    username: username.value,
    password: password.value,
  });
  password.value = "";
  await refresh();
}
async function logout() {
  if (!(await discard())) return;
  await api("auth/logout", "POST");
  location.reload();
}
async function discard() {
  if (
    dirty.value &&
    !(await ask("放弃修改？", "离开后，本页未保存的修改将丢失。", "放弃修改"))
  )
    return false;
  iconFile.value = undefined;
  settings.value = config(state.value!);
  return true;
}
async function go(i: number, id = "") {
  if (!(await discard())) return;
  tab.value = i;
  folder.value = id;
  query.value =
    category.value =
    tag.value =
    status.value =
    notice.value =
    error.value =
      "";
  window.scrollTo(0, 0);
}
function localDate(value: string | null) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 19);
}
const panelOrigin = location.origin;
function articleURL(base: string, slug: string) {
  return (
    (base.trim().replace(/\/+$/, "") || panelOrigin) + "/articles/" + slug + "/"
  );
}
async function copyArticle(a: Article) {
  const url = articleURL(state.value!.article_base_url, a.slug);
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(url);
      return;
    } catch {
      /* HTTP or restricted clipboard */
    }
  }
  const input = document.createElement("textarea");
  input.value = url;
  input.style.position = "fixed";
  input.style.opacity = "0";
  document.body.append(input);
  try {
    input.select();
    if (!document.execCommand("copy")) throw Error("请手动复制：" + url);
  } finally {
    input.remove();
  }
}
function setMeta(a: Article) {
  selected.value = a;
  meta.value = {
    category: a.category,
    tags: [...a.tags],
    date: localDate(a.published_at),
  };
}
async function saveMeta() {
  if (meta.value.tags.length > 20) throw Error("每篇文章最多选择 20 个标签");
  await api(path(selected.value!), "PATCH", {
    ...revision(),
    tags: meta.value.tags,
    category: meta.value.category,
    ...(meta.value.date === localDate(selected.value!.published_at)
      ? {}
      : {
          published_at: meta.value.date
            ? new Date(meta.value.date).toISOString()
            : null,
        }),
    status: selected.value!.status,
  });
  selected.value = undefined;
  await refresh();
}
async function toggle(
  a: Article,
  field: "status" | "hidden" | "pinned" = "status",
) {
  await api(path(a), "PATCH", {
    ...revision(),
    category: a.category,
    tags: a.tags,
    status: a.status,
    [field]:
      field === "status"
        ? a.status === "draft"
          ? "published"
          : "draft"
        : !a[field],
  });
  await refresh();
}
function requestRemoval(a: Article) {
  more.value = undefined;
  act(() => removeArticle(a));
}
async function removeArticle(a: Article) {
  if (
    !(await ask(
      "删除文章？",
      "《" + a.title + "》和附件目录将一起删除，已发布的版本不受影响。",
      "确认删除",
    ))
  )
    return;
  await api(
    "entries/" +
      a.entry_id +
      "?expected_site_revision=" +
      state.value!.site_revision,
    "DELETE",
  );
  selected.value = undefined;
  await refresh();
}
function choose(e: Event, mode: string) {
  const el = e.target as HTMLInputElement;
  const files = Array.from(el.files || []);
  el.value = "";
  if (!files.length) return;
  const target =
    mode === "new"
      ? "knowledge/articles"
      : mode === "replace"
        ? path(replacing.value!) + "/replace"
        : path(opened.value!) + "/assets";
  act(
    async () => {
      let id = "";
      for (const file of files) {
        const data = new FormData();
        data.append("file", file);
        data.append(
          "expected_site_revision",
          String(state.value!.site_revision),
        );
        try {
          const res = await api(target, "POST", data);
          state.value!.site_revision = res.site_revision;
          id = res.entry_id;
        } catch (e) {
          await refresh();
          throw Error(
            file.name + " · " + (e instanceof Error ? e.message : "上传失败"),
          );
        }
      }
      await refresh();
      selected.value = undefined;
      if (mode === "new") {
        await go(0);
        if (files.length === 1)
          setMeta(articles.value.find((x) => x.entry_id === id)!);
      }
    },
    mode === "new"
      ? "已导入 " + files.length + " 篇未发布文章"
      : mode === "replace"
        ? "已重新导入，保留原有链接和附件"
        : "附件已上传",
  );
}
async function removeFiles(ids: string[]) {
  if (
    !ids.length ||
    !(await ask(
      `删除 ${ids.length} 个附件？`,
      "删除后，正文中引用这些附件的图片和链接将失效。已发布的版本不受影响。",
      "确认删除",
    ))
  )
    return;
  await act(async () => {
    await api(path(opened.value!) + "/assets/delete", "POST", {
      ...revision(),
      asset_ids: ids,
    });
    await refresh();
  }, `已删除 ${ids.length} 个附件`);
}
const downloading = ref(false);
async function downloadFiles() {
  const article = opened.value!;
  downloading.value = true;
  try {
    const zip = await api(path(article) + "/assets/download", "POST", {
      ...revision(),
      asset_ids: [...checkedFiles.value],
    });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(zip);
    const name = article.source_name?.replace(/\.md$/i, "") || article.slug;
    link.download = name + "-附件.zip";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } finally {
    downloading.value = false;
  }
}
async function saveConfig() {
  if (iconFile.value) {
    const form = new FormData();
    form.append("file", iconFile.value);
    // Keep the revision check atomic with saving settings even when the icon changes.
    form.append("expected_site_revision", String(state.value!.site_revision));
    const result = await api("knowledge/assets/icon", "POST", form);
    state.value!.site_revision = result.site_revision;
    settings.value!.icon = result.asset_id;
    iconFile.value = undefined;
  }
  await api("knowledge", "PUT", { ...settings.value, ...revision() });
  await refresh();
}
async function changePassword() {
  await api("auth/password", "POST", {
    current_password: oldPass.value,
    new_password: newPass.value,
  });
  oldPass.value = newPass.value = "";
}
async function publish() {
  build.value = undefined;
  if (dirty.value) throw Error("请先保存设置");
  await start(state.value!.site_revision, "knowledge/builds");
}
</script>
<template>
  <div v-if="loading" class="welcome">正在载入…</div>
  <div v-else-if="!state || !settings" class="welcome">
    <form @submit.prevent="act(login)">
      <strong class="wordmark"><BookOpen /> StaticWeb</strong>
      <h2>登录站点管理</h2>
      <p>管理文章、附件与站点发布</p>
      <label
        >用户名<input v-model="username" autocomplete="username" required
      /></label>
      <label
        >密码<input
          type="password"
          v-model="password"
          autocomplete="current-password"
          required
      /></label>
      <button class="primary" :disabled="busy">登录</button>
    </form>
  </div>
  <div v-else class="workspace">
    <aside :inert="visible || busy">
      <strong class="wordmark"><BookOpen />StaticWeb</strong>
      <nav>
        <button
          v-for="(name, i) in tabs"
          :key="name"
          :aria-current="i === tab ? 'page' : undefined"
          :class="{ active: i === tab }"
          @click="go(i)"
        >
          <component :is="icons[i]" />{{ name
          }}<Bookmark v-if="i === tab" class="marker" />
        </button>
      </nav>
      <div class="edition">
        <span>当前草稿</span><b>修订 {{ state.site_revision }}</b>
        <small
          >{{ articles.length }} 篇文章 ·
          {{ articles.filter((a) => a.status === "published").length }}
          篇已发布</small
        >
      </div>
      <button class="logout" @click="act(logout)"><LogOut />退出登录</button>
    </aside>
    <div class="work" :inert="visible">
      <header>
        <img
          v-if="state.icon"
          :src="asset(state.icon)"
          :data-shape="state.icon_shape"
          alt=""
        /><Globe v-else /> <b>{{ state.title }}</b><ChevronRight
          class="crumb"
        /><span class="crumb">{{ tabs[tab] }}</span>
        <small v-if="dirty" class="unsaved">未保存</small
        ><button class="outline" :disabled="busy" @click="versions = true">
          <Send />发布管理
        </button>
      </header>
      <main :key="tab" :aria-busy="busy" :inert="busy">
        <div class="titlebar">
          <h1>{{ tabs[tab] }}</h1>
          <small v-if="tab === 0">{{ rows.length }} 篇</small>
          <button v-if="tab === 0" class="primary" @click="upload?.click()">
            <Plus />导入 Markdown
          </button>
          <button
            v-if="tab === 1 && opened"
            class="primary"
            @click="attachments?.click()"
          >
            <Upload />上传附件
          </button>
          <button
            v-if="tab === 3 || tab === 4"
            class="primary"
            form="site-settings"
          >
            <Check />{{ tab === 3 ? "保存菜单" : "保存站点属性" }}
          </button>
        </div>
        <div class="vocabulary" v-if="tab === 2">
          <section class="terms" v-for="g in groups" :key="g.kind">
            <h2>
              {{ g.label }} <small>{{ terms(g.kind).length }}</small>
            </h2>
            <form class="flex" @submit.prevent="act(() => addTerm(g.kind))">
              <input
                :aria-label="'新' + g.label"
                :placeholder="'输入' + g.label + '名称'"
                maxlength="40"
                required
                v-model.trim="inputs[g.kind]"
              />
              <button class="primary"><Plus />新增{{ g.label }}</button>
            </form>
            <p v-if="!terms(g.kind).length">还没有{{ g.label }}</p>
            <TransitionGroup name="sort" tag="div" class="flex term-list">
              <span class="chip" v-for="t in terms(g.kind)" :key="t.id"
                >{{ t.name
                }}<small
                  >{{
                    articles.filter((a) =>
                      g.kind === "tag"
                        ? a.tags.includes(t.name)
                        : a.category === t.name,
                    ).length
                  }}
                  篇</small
                ><button
                  class="bare"
                  :aria-label="'删除' + g.label + ' · ' + t.name"
                  @click="act(() => removeTerm(t))"
                >
                  <X /></button
              ></span>
            </TransitionGroup>
          </section>
        </div>
        <template v-else-if="tab === 0">
          <input
            ref="upload"
            hidden
            type="file"
            multiple
            accept=".md"
            @change="choose($event, 'new')"
          />
          <input
            hidden
            type="file"
            accept=".md"
            ref="replacement"
            @change="choose($event, 'replace')"
          />
          <div class="filters">
            <div class="search">
              <Search /><input
                type="search"
                ref="search"
                v-model="query"
                aria-label="搜索文章"
                placeholder="搜索标题、文件名或标签"
              /><kbd v-if="!query">/</kbd>
            </div>
            <select v-if="tab === 0" aria-label="分类筛选" v-model="category">
              <option value="">全部分类</option>
              <option v-for="c in categories" :key="c">{{ c }}</option>
            </select>
            <select v-model="status" aria-label="状态筛选">
              <option value="">全部状态</option>
              <option value="published">已发布</option>
              <option value="draft">未发布</option>
            </select>
            <button v-if="tag" @click="tag = ''">{{ tag }} <X /></button>
          </div>
          <div class="list">
            <div class="row head">
              <span>文章标题</span><span>分类</span><span>标签</span
              ><span>发布时间</span><span>状态</span><span>操作</span>
            </div>
            <TransitionGroup name="sort"
              ><div
                v-for="a in rows"
                :class="{ pinned: a.pinned }"
                :key="a.entry_id"
                class="row"
              >
                <button class="bare name" @click="act(() => readSource(a))">
                  <Bookmark
                    v-if="a.pinned"
                    class="marker"
                    aria-label="已置顶"
                  /><FileText v-else /><span
                    >{{ a.title
                    }}<small>{{ a.source_name || "历史文章" }}</small></span
                  >
                </button>
                <span
                  ><button
                    class="chip"
                    v-if="a.category"
                    @click="category = a.category"
                  >
                    {{ a.category }}</button
                  ><small v-else>未分类</small></span
                >
                <div class="flex chips">
                  <button
                    class="chip"
                    v-for="t in a.tags"
                    :key="t"
                    @click="tag = t"
                  >
                    {{ t }}
                  </button>
                </div>
                <time
                  class="published"
                  :datetime="a.published_at || undefined"
                  >{{
                    a.published_at
                      ? localDate(a.published_at).replace("T", " ")
                      : "发布时确定"
                  }}</time
                >
                <button
                  class="bare status"
                  :class="{ live: a.status === 'published' }"
                  title="切换状态，在下一次发布时生效"
                  @click="
                    act(() => toggle(a), '状态已更新，下次发布站点时生效')
                  "
                >
                  {{ a.status === "draft" ? "未发布" : "已发布" }}
                </button>
                <div class="flex actions">
                  <button
                    class="bare pin"
                    :aria-pressed="a.pinned"
                    :aria-label="
                      (a.pinned ? '取消置顶' : '置顶') + ' · ' + a.title
                    "
                    :title="a.pinned ? '取消置顶' : '置顶'"
                    @click="
                      act(
                        () => toggle(a, 'pinned'),
                        (a.pinned ? '已取消置顶' : '已置顶') +
                          '，下次发布站点时生效',
                      )
                    "
                  >
                    <Bookmark />
                  </button>
                  <button
                    class="bare"
                    :class="{ unlisted: a.hidden }"
                    :title="a.hidden ? '已隐藏，点击显示' : '已显示，点击隐藏'"
                    :aria-label="
                      (a.hidden ? '显示文章' : '隐藏文章') + ' · ' + a.title
                    "
                    @click="
                      act(
                        () => toggle(a, 'hidden'),
                        a.hidden
                          ? '下次发布后将显示文章'
                          : '下次发布后仅可通过链接访问',
                      )
                    "
                  >
                    <EyeOff v-if="a.hidden" /><Eye v-else />
                  </button>
                  <button
                    class="bare"
                    title="复制文章链接"
                    :aria-label="'复制链接 · ' + a.title"
                    @click="
                      act(
                        () => copyArticle(a),
                        a.status === 'draft'
                          ? '链接已复制，发布后可访问'
                          : '文章链接已复制',
                      )
                    "
                  >
                    <Link2 />
                  </button>
                  <button
                    class="bare"
                    :aria-label="'附件 · ' + a.title"
                    title="文章附件"
                    @click="go(1, a.entry_id)"
                  >
                    <Folder /></button
                  ><button
                    class="bare"
                    title="文章设置"
                    :aria-label="'管理 · ' + a.title"
                    @click="setMeta(a)"
                  >
                    <Settings /></button
                  ><button
                    class="bare"
                    title="更多操作"
                    :aria-label="'更多操作 · ' + a.title"
                    @click="more = a"
                  >
                    <Ellipsis />
                  </button>
                </div></div
            ></TransitionGroup>
            <div v-if="!rows.length" class="empty">
              <FileText />
              <h3>{{ articles.length ? "没有匹配的文章" : "还没有文章" }}</h3>
              {{
                articles.length
                  ? "请调整搜索条件"
                  : "导入 UTF-8 编码的 .md 文件，首行一级标题将作为文章标题。"
              }}
            </div>
          </div>
        </template>
        <template v-else-if="tab === 1">
          <template v-if="opened">
            <button class="bare" @click="folder = ''">
              <ChevronLeft />全部文件夹
            </button>
            <h2>{{ opened.title }}</h2>
            <p>
              支持 PNG、JPEG、WebP、PDF 和 UTF-8
              TXT。正文按文件名匹配附件，发布时整个文件夹将公开。
            </p>
            <input
              type="file"
              hidden
              multiple
              ref="attachments"
              accept=".jpg,.jpeg,.png,.webp,.pdf,.txt"
              @change="choose($event, 'files')"
            />
            <div class="fileTools" v-if="opened.files.length">
              <label
                ><input
                  type="checkbox"
                  :checked="allChecked"
                  :indeterminate="!!checkedFiles.size && !allChecked"
                  @change="toggleAll"
                />全选</label
              >
              <small aria-live="polite">{{
                checkedFiles.size
                  ? `已选 ${checkedFiles.size} / ${opened.files.length}`
                  : `共 ${opened.files.length} 个`
              }}</small>
              <div class="buttons">
                <button
                  class="outline"
                  :disabled="!checkedFiles.size"
                  @click="act(downloadFiles)"
                >
                  <Download />{{ downloading ? "打包中…" : "批量下载" }}
                </button>
                <button
                  class="danger"
                  :disabled="!checkedFiles.size"
                  @click="removeFiles([...checkedFiles])"
                >
                  <Trash2 />批量删除
                </button>
              </div>
            </div>
            <div class="file" v-for="f in opened.files" :key="f.asset_id">
              <input
                type="checkbox"
                v-model="checkedFiles"
                :value="f.asset_id"
                :aria-label="'选择 ' + f.filename"
              />
              <a :href="asset(f.asset_id)" target="_blank" rel="noopener"
                ><img
                  v-if="f.mime_type.startsWith('image/')"
                  :src="asset(f.asset_id)"
                  alt=""
                  loading="lazy"
                /><Paperclip v-else /><span>{{ f.filename }}</span></a
              ><small>{{ Math.ceil(f.bytes / 1024) }} KB</small>
              <a
                :href="asset(f.asset_id)"
                :download="f.filename"
                aria-label="下载附件"
                ><Download
              /></a>
              <button
                class="bare"
                @click="removeFiles([f.asset_id])"
                title="移除附件"
              >
                <Trash2 />
              </button>
            </div>
            <p v-if="!opened.files.length">此文件夹为空。</p>
          </template>
          <template v-else
            ><div class="search">
              <Search /><input
                v-model="query"
                type="search"
                ref="search"
                aria-label="搜索文件夹"
                placeholder="搜索文章文件夹"
              />
            </div>
            <button
              class="folder"
              v-for="a in rows"
              :key="a.entry_id"
              @click="folder = a.entry_id"
            >
              <Folder /><b
                >{{ a.title }}<small>{{ a.source_name }}</small></b
              ><span>{{ a.files.length }} 个附件</span><ChevronRight />
            </button>
            <p v-if="!rows.length">
              {{
                articles.length
                  ? "没有匹配的文件夹"
                  : "导入文章后会自动创建附件文件夹。"
              }}
            </p></template
          >
        </template>
        <form
          v-else-if="tab === 3"
          id="site-settings"
          class="menus"
          @submit.prevent="act(saveConfig, '菜单已保存')"
        >
          <p>
            选择首页、文章、分类或标签，也可填写外部网址。带子菜单的主菜单可以留空链接。
          </p>
          <MenuRows v-model:rows="settings.menu" :routes="routes" />
        </form>
        <template v-else>
          <form
            class="properties"
            id="site-settings"
            @submit.prevent="act(saveConfig, '站点属性已保存')"
          >
            <section class="basics">
              <h2>基本信息</h2>
              <label
                >站点标题<input
                  v-model.trim="settings.title"
                  required
                  maxlength="120"
              /></label>
              <label
                >站点简介<textarea
                  v-model="settings.description"
                  maxlength="500"
                  rows="3"
                ></textarea>
              </label>
              <label
                >文章链接地址<input
                  type="url"
                  maxlength="1024"
                  v-model.trim="settings.article_base_url"
                  :placeholder="panelOrigin"
              /></label>
              <small
                >留空使用当前管理面板地址。管理端和发布端分开时，请填写发布端网址。保存后复制链接立即生效。</small
              >
              <small class="urlPreview"
                >链接示例 ·
                {{
                  articleURL(
                    settings.article_base_url,
                    articles[0]?.slug || "example",
                  )
                }}</small
              >
              <label
                >ICP备案号<input
                  v-model.trim="settings.icp"
                  maxlength="120"
                  placeholder="选填，显示在页脚"
              /></label>
            </section>
            <Appearance v-model="settings" v-model:file="iconFile" />
          </form>
          <details>
            <summary>修改密码</summary>
            <form
              class="password"
              @submit.prevent="act(changePassword, '密码已修改')"
            >
              <label
                >现有密码<input
                  v-model="oldPass"
                  required
                  type="password"
                  autocomplete="current-password" /></label
              ><label
                >新密码<input
                  v-model="newPass"
                  required
                  type="password"
                  minlength="12"
                  autocomplete="new-password" /></label
              ><button>确认修改</button>
            </form>
          </details>
        </template>
      </main>
    </div>
    <Sheet
      v-if="question"
      role="alertdialog"
      :aria-label="question.title"
      @dismiss="question.answer(false)"
    >
      <section class="panel confirm">
        <h2>{{ question.title }}</h2>
        <p>{{ question.message }}</p>
        <div class="flex">
          <button autofocus @click="question.answer(false)">取消</button>
          <button class="destructive" @click="question.answer(true)">
            {{ question.action }}
          </button>
        </div>
      </section>
    </Sheet>
    <Sheet v-if="more" aria-label="更多操作" @dismiss="more = undefined">
      <section class="panel more">
        <header>
          <h2>{{ more.title }}</h2>
          <button class="bare" aria-label="关闭" @click="more = undefined">
            <X />
          </button>
        </header>
        <article>
          <button
            class="bare"
            title="重新导入"
            :aria-label="'重新导入 · ' + more.title"
            @click="
              replacing = more;
              more = undefined;
              replacement?.click();
            "
          >
            <Upload />重新导入
          </button>
          <button
            class="bare danger"
            title="删除文章"
            :aria-label="'删除文章 · ' + more.title"
            @click="requestRemoval(more)"
          >
            <Trash2 />删除文章
          </button>
        </article>
      </section>
    </Sheet>
    <Sheet
      v-if="source"
      aria-label="Markdown 原文"
      @dismiss="source = undefined"
    >
      <section class="panel source">
        <header>
          <div>
            <small>Markdown 原文 · 只读</small>
            <h2>{{ source.title }}</h2>
          </div>
          <button class="bare" aria-label="关闭" @click="source = undefined">
            <X />
          </button>
        </header>
        <pre>{{ source.body }}</pre>
      </section>
    </Sheet>
    <Sheet
      v-if="selected"
      aria-label="文章设置"
      :locked="busy"
      @dismiss="selected = undefined"
    >
      <form class="panel" @submit.prevent="act(saveMeta, '文章设置已保存')">
        <header>
          <h2>文章设置</h2>
          <button
            type="button"
            class="bare"
            aria-label="关闭"
            @click="selected = undefined"
          >
            <X />
          </button>
        </header>
        <article>
          <b>{{ selected.title }}</b><small>{{ selected.source_name }}</small>
          <label
            >发布时间<input type="datetime-local" step="1" v-model="meta.date"
          /></label>
          <small
            >按本地时间填写。留空时自动记录发布时间，未来日期需到期后重新构建发布。</small
          >
          <label
            >文章分类<select v-model="meta.category">
              <option value="">未分类</option>
              <option v-for="c in categories" :key="c">{{ c }}</option>
            </select></label
          >
          <p>文章标签（可多选）</p>
          <div class="flex chips">
            <button
              v-for="t in tags"
              :key="t"
              type="button"
              :aria-pressed="meta.tags.includes(t)"
              @click="
                meta.tags = meta.tags.includes(t)
                  ? meta.tags.filter((x) => x !== t)
                  : [...meta.tags, t]
              "
            >
              {{ t }}
            </button>
          </div>
          <p v-if="!tags.length || !categories.length">
            可在「分类标签」中添加分类和标签。
          </p>
          <p role="alert" v-if="error" class="bad">{{ error }}</p>
          <button class="primary save" :disabled="busy">
            <Check />保存设置
          </button>
        </article>
      </form>
    </Sheet>
    <BuildProgress v-if="buildPhase" :phase="buildPhase" />
    <div v-if="visible && build" class="preview">
      <header>
        静态预览<select
          aria-label="预览页面"
          v-model="route"
          @change="act(preview)"
        >
          <option v-for="r in build.manifest.routes" :key="r" :value="r">
            {{ r === "/" ? "首页" : routes.find((l) => l.url === r)?.title }}
          </option>
        </select>
        <button
          @click="
            visible = false;
            clear();
          "
        >
          关闭预览</button
        ><button class="primary" @click="versions = true">发布此版本</button>
      </header>
      <iframe title="构建预览" sandbox="" :srcdoc="src" />
    </div>
    <Releases
      v-if="versions"
      :revision="state.site_revision"
      :build="visible ? build : undefined"
      knowledge
      @preview="
        versions = false;
        act(publish);
      "
      :dirty="dirty"
      @close="versions = false"
    />
  </div>
  <button
    v-if="(error || notice) && !selected && !question && !source && !versions"
    class="toast"
    :class="{ bad: error }"
    role="status"
    @click="error = notice = ''"
  >
    {{ error || notice }}<X />
  </button>
</template>
