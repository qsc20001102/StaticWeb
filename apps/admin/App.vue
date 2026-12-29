<script setup lang="ts">
import { computed, ref, onMounted } from "vue";
import {
  BookOpen,
  Eye,
  EyeOff,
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
import { delivery } from "./delivery";
import "./knowledge.css";
type Link = { title: string; url: string };
type Config = {
  article_base_url: string;
  title: string;
  icp: string;
  description: string;
  icon: string | null;
  menu: (Link & { children: Link[] })[];
};
type Article = {
  entry_id: string;
  title: string;
  slug: string;
  source_name: string | null;
  category: string;
  tags: string[];
  status: string;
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
const { phase, visible, preview, route, src, build, start, clear } = delivery();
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
    !confirm("删除「" + t.name + "」？将解除所有相关文章的关联，文章会保留。")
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
  const { title, description, icp, icon, menu, article_base_url } = s;
  return {
    title,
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
  if (!discard()) return;
  await api("auth/logout", "POST");
  location.reload();
}
function discard() {
  if (dirty.value && !confirm("放弃未保存的设置？")) return false;
  iconFile.value = undefined;
  settings.value = config(state.value!);
  return true;
}
function go(i: number, id = "") {
  if (!discard()) return;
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
async function toggle(a: Article, visibility = false) {
  await api(path(a), "PATCH", {
    ...revision(),
    category: a.category,
    tags: a.tags,
    hidden: visibility ? !a.hidden : a.hidden,
    status: visibility
      ? a.status
      : a.status === "draft"
        ? "published"
        : "draft",
  });
  await refresh();
}
async function removeArticle(a: Article) {
  if (!confirm("删除《" + a.title + "》及其附件目录？已发布的版本不受影响。"))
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
  if (mode === "icon") {
    iconFile.value = files[0];
    return;
  }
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
        go(0);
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
async function detach(id: string) {
  if (!confirm("从本篇文章移除该附件？正文中引用它的位置将无法显示。")) return;
  await api(
    path(opened.value!) +
      "/assets/" +
      id +
      "?expected_site_revision=" +
      state.value!.site_revision,
    "DELETE",
  );
  await refresh();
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
      <strong><BookOpen /> StaticWeb</strong>
      <h2>登录站点管理</h2>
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
    <aside>
      <strong><BookOpen />StaticWeb</strong>
      <nav>
        <button
          v-for="(name, i) in tabs"
          :key="name"
          :class="{ active: i === tab }"
          @click="go(i)"
        >
          <component :is="icons[i]" />{{ name }}
        </button>
      </nav>
      <button class="logout" @click="act(logout)"><LogOut />退出登录</button>
    </aside>
    <div class="work">
      <header>
        <b>{{ state.title }}</b><button
          class="outline"
          :disabled="busy"
          @click="versions = true"
        >
          <Send />{{ phase || "发布管理" }}
        </button>
      </header>
      <main :inert="busy">
        <h1>{{ tabs[tab] }}</h1>
        <template v-if="tab === 2">
          <section class="terms" v-for="g in groups" :key="g.kind">
            <h3>{{ g.label }} · {{ terms(g.kind).length }}</h3>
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
            <div class="flex">
              <span class="chip" v-for="t in terms(g.kind)" :key="t.id"
                >{{ t.name
                }}<button
                  class="bare"
                  :aria-label="'删除' + g.label + ' · ' + t.name"
                  @click="act(() => removeTerm(t))"
                >
                  <X /></button
              ></span>
            </div></section
        ></template>
        <template v-else-if="tab === 0">
          <button class="primary" @click="upload?.click()">
            <Plus />导入 Markdown
          </button>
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
                v-model="query"
                aria-label="搜索文章"
                placeholder="搜索文章标题或文件名…"
              />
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
            <div v-for="a in rows" :key="a.entry_id" class="row">
              <button class="bare name" @click="act(() => readSource(a))">
                <FileText /><span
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
              <time class="published" :datetime="a.published_at || undefined">{{
                a.published_at
                  ? localDate(a.published_at).replace("T", " ")
                  : "发布时确定"
              }}</time>
              <button
                class="bare status"
                :class="{ live: a.status === 'published' }"
                title="切换状态，在下一次发布时生效"
                @click="act(() => toggle(a), '状态已更新，下次发布站点时生效')"
              >
                {{ a.status === "draft" ? "未发布" : "已发布" }}
              </button>
              <div class="flex actions">
                <button
                  class="bare"
                  :class="{ unlisted: a.hidden }"
                  :title="a.hidden ? '已隐藏，点击显示' : '已显示，点击隐藏'"
                  :aria-label="
                    (a.hidden ? '显示文章' : '隐藏文章') + ' · ' + a.title
                  "
                  @click="
                    act(
                      () => toggle(a, true),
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
                  title="重新导入"
                  :aria-label="'重新导入 · ' + a.title"
                  @click="
                    replacing = a;
                    replacement?.click();
                  "
                >
                  <Upload />
                </button>
                <button
                  class="bare danger"
                  title="删除文章"
                  :aria-label="'删除文章 · ' + a.title"
                  @click="act(() => removeArticle(a))"
                >
                  <Trash2 />
                </button>
              </div>
            </div>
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
            <button class="primary" @click="attachments?.click()">
              <Upload />上传附件
            </button>
            <input
              type="file"
              hidden
              multiple
              ref="attachments"
              accept=".jpg,.jpeg,.png,.webp,.pdf,.txt"
              @change="choose($event, 'files')"
            />
            <div class="file" v-for="f in opened.files" :key="f.asset_id">
              <a :href="asset(f.asset_id)" target="_blank" rel="noopener"
                ><img
                  v-if="f.mime_type.startsWith('image/')"
                  :src="asset(f.asset_id)"
                  :alt="f.filename"
                /><Paperclip v-else />{{ f.filename }}</a
              ><small>{{ Math.ceil(f.bytes / 1024) }} KB</small>
              <a
                :href="asset(f.asset_id)"
                :download="f.filename"
                aria-label="下载附件"
                ><Download
              /></a>
              <button
                class="bare"
                @click="act(() => detach(f.asset_id))"
                title="移除附件"
              >
                <Trash2 />
              </button>
            </div>
            <p v-if="!opened.files.length">此文件夹为空。</p>
          </template>
          <template v-else
            ><div class="search">
              <Search /><input v-model="query" placeholder="搜索文章文件夹…" />
            </div>
            <button
              class="folder"
              v-for="a in rows"
              :key="a.entry_id"
              @click="folder = a.entry_id"
            >
              <Folder />{{ a.title }}<small>{{ a.source_name }}</small
              ><span>{{ a.files.length }} 个附件</span>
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
          @submit.prevent="act(saveConfig, '菜单已保存')"
        >
          <p>
            选择首页、文章、分类或标签，也可填写外部网址。带子菜单的主菜单可以留空链接。
          </p>
          <MenuRows v-model:rows="settings.menu" :routes="routes" />
          <button class="primary save">保存菜单</button>
        </form>
        <template v-else>
          <form
            class="properties"
            @submit.prevent="act(saveConfig, '站点属性已保存')"
          >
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
            <label
              >站点图标<input
                type="file"
                accept=".png,.jpg,.jpeg,.webp"
                @change="choose($event, 'icon')"
            /></label>
            <div class="flex" v-if="iconFile || settings.icon">
              <span v-if="iconFile">{{ iconFile.name }}</span><img
                v-else-if="settings.icon"
                :src="asset(settings.icon)"
                alt="站点图标"
              /><button
                type="button"
                @click="
                  settings.icon = null;
                  iconFile = undefined;
                "
              >
                移除图标
              </button>
            </div>
            <button class="primary save">保存站点属性</button>
          </form>
          <details>
            <summary>修改密码</summary>
            <form
              class="properties"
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
    <div
      v-if="source"
      class="shade"
      @click.self="source = undefined"
      @keydown.esc="source = undefined"
    >
      <section class="panel source" role="dialog" aria-label="Markdown 原文">
        <header>
          <h2>{{ source.title }}</h2>
          <button class="bare" aria-label="关闭" @click="source = undefined">
            <X />
          </button>
        </header>
        <pre>{{ source.body }}</pre>
      </section>
    </div>
    <div v-if="selected" class="shade" @click.self="selected = undefined">
      <form
        class="panel"
        role="dialog"
        aria-label="文章设置"
        @submit.prevent="act(saveMeta, '文章设置已保存')"
      >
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
          <button class="primary save" :disabled="busy">
            <Check />保存设置
          </button>
        </article>
      </form>
    </div>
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
    v-if="error || notice"
    class="toast"
    :class="{ bad: error }"
    role="status"
    @click="error = notice = ''"
  >
    {{ error || notice }}<X />
  </button>
</template>
