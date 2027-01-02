<script setup lang="ts">
import { ref, onMounted } from "vue";
import { delivery } from "./delivery";
import Sheet from "./Sheet.vue";
import { useConfirmation } from "./confirmation";
const ask = useConfirmation();
import { api } from "./api";
const props = defineProps<{
  build?: { site_revision: number; manifest_hash: string; build_id: string };
  revision: number;
  dirty: boolean;
  knowledge?: boolean;
}>();
defineEmits(["close", "preview"]);
const { wait, phase } = delivery();
const version = ref(""),
  notes = ref("");
type Version = {
  version: string;
  notes: string;
  release_id: string;
  site_revision: number;
  published_at: string;
};
const versions = ref<Version[]>([]),
  current = ref<string | null>(null),
  error = ref(""),
  message = ref(""),
  loaded = ref(false),
  health = ref("");
async function load() {
  const state = await api("releases");
  current.value = state.current;
  versions.value = state.items;
  const d = await api("diagnostics");
  health.value =
    (d.problem || (d.worker_alive ? "构建服务正常" : "构建服务未响应")) +
    " · 队列 " +
    d.queued +
    " · 公开资源 " +
    (d.public_bytes / 1048576).toFixed(1) +
    " MB · 可用磁盘 " +
    (d.disk_free / 1073741824).toFixed(1) +
    " GB · 最近自动备份 " +
    (d.last_backup || "暂无") +
    " · 超时 " +
    d.stalled;
  loaded.value = true;
}
onMounted(() => load().catch((e) => (error.value = e.message)));
async function act(kind: string, rid = "") {
  if (
    kind === "delete" &&
    !(await ask("删除历史版本？", "删除后无法再回滚到这个版本。", "确认删除"))
  )
    return;
  if (
    kind === "rollback" &&
    !(await ask(
      "回滚线上版本？",
      "网站将切换到所选版本，当前草稿会保留。",
      "确认回滚",
    ))
  )
    return;
  if (!loaded.value || phase.value) return;
  if (
    kind === "publish" &&
    version.value.trim() &&
    !/^[Vv]?\d+\.\d+\.\d+([-+][A-Za-z0-9.-]+)?$/.test(version.value.trim())
  ) {
    error.value = "请使用 V1.0.0 格式的版本号";
    return;
  }
  phase.value = "提交中";
  error.value = message.value = "";
  try {
    const confirmBody = { confirm: true, expected_current: current.value };
    const data =
      kind === "publish"
        ? {
            ...confirmBody,
            version: version.value.trim(),
            notes: notes.value.trim(),
            manifest_hash: props.build!.manifest_hash,
            build_id: props.build!.build_id,
          }
        : kind === "rollback" || kind === "delete"
          ? confirmBody
          : {};
    const job = await api(
      kind === "publish" ? "releases" : "releases/" + rid + "/" + kind,
      "POST",
      data,
    );
    const result = await wait("operations/" + job.operation_id);
    if (kind === "exports") {
      const a = document.createElement("a");
      a.href = result.download_url;
      a.download = "site.zip";
      a.click();
      message.value = "导出完成";
    } else
      message.value =
        kind === "delete"
          ? "已删除历史版本"
          : kind === "rollback"
            ? "已回滚"
            : "发布成功";
    await load();
  } catch (e) {
    error.value = String(e);
  } finally {
    phase.value = "";
  }
}
</script>
<template>
  <component
    :is="knowledge ? Sheet : 'div'"
    :class="{ shade: !knowledge }"
    :locked="!!phase"
    aria-label="版本与发布"
    @dismiss="$emit('close')"
  >
    <section class="panel" :class="{ releasePanel: knowledge }">
      <header>
        <h2>版本与发布</h2>
        <button :disabled="!!phase" @click="$emit('close')">关闭</button>
      </header>
      <article>
        <div class="releaseFacts">
          <span
            >当前草稿 <b>{{ revision }}{{ dirty ? "（未保存）" : "" }}</b></span
          >
          <span
            >线上版本
            <b>
              {{
                versions.find((x) => x.release_id === current)?.version ||
                versions.find((x) => x.release_id === current)?.site_revision ||
                "尚未发布"
              }}
            </b></span
          >
        </div>
        <p class="health">{{ health }}</p>
        <template v-if="build"
          ><p>
            将发布预览修订 {{ build.site_revision }}，之后的编辑不会进入此版本。
          </p>
          <label
            >版本号<input
              v-model="version"
              placeholder="例如 V1.0.0，留空使用修订号"
              maxlength="48"
          /></label>
          <label
            >修改说明<textarea
              v-model="notes"
              rows="3"
              maxlength="1000"
              placeholder="记录本次变更（选填）"
            ></textarea>
          </label>
          <button
            class="primary"
            :disabled="!!phase || !loaded"
            @click="act('publish')"
          >
            确认发布
          </button></template
        >
        <template v-else-if="knowledge"
          ><p>
            已发布的隐藏文章仍可通过链接访问，所有已发布文章的附件也将公开。
          </p>
          <button
            class="primary"
            :disabled="!!phase || dirty"
            @click="$emit('preview')"
          >
            构建预览
          </button>
          <p v-if="dirty">请先保存设置。</p></template
        >
        <p v-else>先点击预览，检查构建后再发布。</p>
        <p role="status" :class="{ bad: error }">
          {{ error || phase || message }}
        </p>
      </article>
      <ul class="history" v-if="versions.length" aria-label="历史版本">
        <li class="releaseHead">
          <span>版本</span><span>发布时间</span><span>修改说明</span
          ><span>操作</span>
        </li>
        <li
          v-for="v in versions"
          :key="v.release_id"
          :class="{ online: current === v.release_id }"
          :aria-current="current === v.release_id"
        >
          <div>
            <strong>{{ v.version || "修订 " + v.site_revision }}</strong><small
              v-if="v.version"
              >修订 {{ v.site_revision }}</small
            >
          </div>
          <time
            ><small v-if="knowledge && current === v.release_id">当前在线</small
            >{{ new Date(v.published_at).toLocaleString() }}</time
          >
          <div class="notes">{{ v.notes || "—" }}</div>
          <div class="buttons">
            <button
              v-if="current !== v.release_id"
              :disabled="!!phase"
              @click="act('rollback', v.release_id)"
            >
              回滚</button
            ><button :disabled="!!phase" @click="act('exports', v.release_id)">
              导出 ZIP</button
            ><button
              class="danger"
              v-if="current !== v.release_id"
              :disabled="!!phase"
              @click="act('delete', v.release_id)"
            >
              删除版本
            </button>
          </div>
        </li>
      </ul>
    </section>
  </component>
</template>
<style scoped>
.panel.releasePanel {
  width: min(980px, 96vw);
}
.history {
  padding: 0;
  margin: 0;
  list-style: none;
  overflow-wrap: anywhere;
}
.history li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 150px minmax(0, 2fr) 232px;
  align-items: center;
  gap: 16px;
  padding: 15px 24px;
  border-bottom: 1px solid #dfe5ec;
  font-size: 14px;
}
.history strong {
  font-size: 16px;
}
.history small {
  display: block;
}
.history .releaseHead {
  background: #f5f7fb;
  font-weight: 600;
}
.history .online {
  background: #e5f1ff;
  box-shadow: inset 4px 0 #2563eb;
}
.panel .history .buttons {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin: 0;
}
.history button {
  padding: 6px 8px;
  font-size: 13px;
}
.history time {
  color: #52627a;
}
@media (max-width: 840px) {
  .history li {
    grid-template-columns: 1fr auto;
    gap: 10px;
    padding: 16px;
  }
  .history .releaseHead {
    display: none;
  }
  .history .notes,
  .history .buttons {
    grid-column: 1/-1;
  }
}

.notes {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
<style>
.shade {
  position: fixed;
  inset: 0;
  background: #0e183c55;
  display: grid;
  place-items: center;
  z-index: 8;
}
.panel {
  width: min(520px, 96vw);
  background: white;
  border-radius: 14px;
  max-height: 88dvh;
  overflow: auto;
}
.panel header {
  justify-content: space-between;
}
.panel p {
  margin: 10px 0;
}
.panel h2 {
  font-size: 18px;
}
</style>
