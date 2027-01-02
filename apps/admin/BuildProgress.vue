<script setup lang="ts">
import { computed, onUnmounted, ref } from "vue";
import Sheet from "./Sheet.vue";

const props = defineProps<{ phase: string }>();
const started = Date.now();
const seconds = ref(0);
const timer = window.setInterval(() => {
  seconds.value = Math.floor((Date.now() - started) / 1000);
}, 1000);
onUnmounted(() => window.clearInterval(timer));

const steps = ["准备", "图片", "页面", "校验", "预览"];
const current = computed(() => {
  const [phase, done, total] = props.phase.split(":");
  switch (phase) {
    case "submitting":
      return { step: 0, label: "正在提交构建任务" };
    case "queued":
      return { step: 0, label: "正在排队，等待构建服务" };
    case "images":
      return {
        step: 1,
        label: "正在优化图片",
        count: `${done} / ${total} 张`,
        fraction: Number(done) / Number(total),
      };
    case "rendering":
      return { step: 2, label: "正在生成静态页面" };
    case "verifying":
      return { step: 3, label: "正在校验构建文件" };
    case "preview":
      return { step: 4, label: "正在载入预览" };
    default:
      return { step: 0, label: "正在准备站点资源" };
  }
});
</script>

<template>
  <Sheet locked aria-label="构建预览">
    <section class="buildProgress">
      <div class="line">
        <b>构建预览</b>
        <span>已用时 {{ seconds }} 秒</span>
      </div>
      <div class="line" role="status">
        <h2>{{ current.label }}</h2>
        <span v-if="current.count">{{ current.count }}</span>
      </div>
      <div
        class="track"
        role="progressbar"
        aria-label="构建进度"
        aria-valuemin="0"
        :aria-valuemax="steps.length"
        :aria-valuenow="current.step + (current.fraction ?? 0)"
        :aria-valuetext="
          [current.label, current.count].filter(Boolean).join(' ')
        "
      >
        <span
          v-for="(step, i) in steps"
          :key="step"
          :class="{ active: current.step === i, done: current.step > i }"
        >
          <i :class="{ measured: current.step === i && current.count }"
            ><em
              v-if="current.step === i && current.count"
              :style="{ transform: 'scaleX(' + current.fraction + ')' }"
          /></i>
          {{ step }}
        </span>
      </div>
    </section>
  </Sheet>
</template>

<style scoped>
.buildProgress {
  padding: clamp(20px, 5vw, 32px);
  color: var(--muted);
  font-size: 13px;
}
.line {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: baseline;
}
.line + .line {
  margin: 20px 0 16px;
}
.line h2 {
  font-size: clamp(18px, 4.5vw, 23px);
  color: var(--ink);
}
.line b,
.line[role="status"] span,
.active,
.done {
  color: var(--accent);
  font-weight: 600;
}
.track {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 6px;
  text-align: center;
}
.track i {
  display: block;
  position: relative;
  overflow: hidden;
  height: 5px;
  border-radius: 3px;
  background: var(--line);
  margin-bottom: 8px;
}
.done i,
.active em,
.active i::after {
  background: var(--accent);
}
.active i {
  background: #b2d7c9;
}
.active em,
.active i::after {
  position: absolute;
  inset: 0;
  transform-origin: left;
  transition: transform 0.3s ease;
}
.active i:not(.measured)::after {
  content: "";
  width: 36%;
}
@media (prefers-reduced-motion: no-preference) {
  .active i::after {
    animation: working 1.3s ease-in-out infinite;
  }
  @keyframes working {
    from {
      transform: translateX(-100%);
    }
    to {
      transform: translateX(280%);
    }
  }
}
</style>
