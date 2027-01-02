<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Sun,
  Moon,
  SunMoon,
  Square,
  SquareRoundCorner,
  Circle,
  Upload,
  X,
} from "lucide-vue-next";
import type { components } from "./generated";
type Settings = Omit<
  components["schemas"]["Settings"],
  "expected_site_revision"
>;
const settings = defineModel<Settings>({ required: true });
const file = defineModel<File>("file");
const tones = [
  ["light", "明", Sun],
  ["dark", "暗", Moon],
  ["free", "自由切换", SunMoon],
] as const;
const shapes = [
  ["square", "方形", Square],
  ["rounded", "圆角", SquareRoundCorner],
  ["circle", "圆形", Circle],
] as const;
const night = ref(false);
const dark = computed(() =>
  settings.value.tone === "free" ? night.value : settings.value.tone === "dark",
);
const temp = ref("");
watch(file, (val, _, cleanup) => {
  temp.value = val ? URL.createObjectURL(val) : "";
  const url = temp.value;
  if (url) cleanup(() => URL.revokeObjectURL(url));
});
const image = computed(
  () =>
    temp.value ||
    (settings.value.icon
      ? "/api/assets/" + settings.value.icon + "/content"
      : ""),
);
</script>
<template>
  <section class="appearance">
    <h2>发布外观</h2>
    <div class="proof" :class="{ night: dark }">
      <div class="proof-bar">
        <img
          v-if="image"
          :src="image"
          alt=""
          :data-shape="settings.icon_shape"
        />
        <i v-else class="default-icon" :data-shape="settings.icon_shape"></i>
        <b>{{ settings.title || "站点标题" }}</b>
        <button
          v-if="settings.tone === 'free'"
          type="button"
          class="bare"
          aria-label="切换预览明暗"
          @click="night = !night"
        >
          <Sun v-if="dark" /><Moon v-else />
        </button>
      </div>
      <div class="lake">
        <b>{{ settings.title }}</b><span>{{ settings.description }}</span>
      </div>
    </div>
    <fieldset>
      <legend>站点色调</legend>
      <div class="choices">
        <label v-for="[value, name, icon] in tones" :key="value">
          <input
            type="radio"
            v-model="settings.tone"
            :value="value"
            name="tone"
          /><component :is="icon" />{{ name }}
        </label>
      </div>
      <small>{{
        settings.tone === "free"
          ? "访客可以切换明暗，浏览器会记住选择。"
          : "发布后固定为" + (dark ? "暗" : "明") + "色，访客无法切换。"
      }}</small>
    </fieldset>
    <fieldset>
      <legend>图标形状</legend>
      <div class="choices">
        <label v-for="[value, name, icon] in shapes" :key="value">
          <input
            type="radio"
            v-model="settings.icon_shape"
            :value="value"
            name="icon-shape"
          /><component :is="icon" />{{ name }}
        </label>
      </div>
    </fieldset>
    <div class="flex upload-icon">
      <label
        ><Upload />{{ image ? "更换图标" : "上传图标"
        }}<input
          aria-label="站点图标"
          type="file"
          accept=".png,.jpg,.jpeg,.webp"
          @change="
            file = ($event.target as HTMLInputElement).files?.[0] || file;
            ($event.target as HTMLInputElement).value = '';
          "
      /></label>
      <button
        type="button"
        v-if="image"
        class="bare"
        @click="
          settings.icon = null;
          file = undefined;
        "
      >
        <X />移除图标
      </button>
      <small v-if="file">{{ file.name }}</small>
    </div>
  </section>
</template>
