<script setup lang="ts">
import { computed, ref } from "vue";
import { defaultTheme } from "../../packages/renderer/theme";
import type { PageDoc, Theme, Block } from "../../packages/renderer/types";
import { tree } from "../../packages/editor-core";
import { breakpoints } from "./editor-labels";
const props = defineProps<{ doc: PageDoc; node: Block; bp: string }>();
const emit = defineEmits<{ theme: [t: Theme]; classes: [list: string[]] }>();
const value = computed(() => props.doc.theme || defaultTheme());
const token = ref(""),
  color = ref(""),
  name = ref("");
function update(key: string, n: string) {
  emit("theme", { ...value.value, [key]: Number(n) });
}
function setToken() {
  if (!token.value) return;
  const tokens = { ...value.value.tokens };
  if (color.value) tokens[token.value] = color.value;
  else delete tokens[token.value];
  emit("theme", { ...value.value, tokens });
}
function setClass() {
  if (!name.value) return;
  const classes = { ...value.value.classes };
  const count = tree(props.doc).filter((r) =>
    r.n.classes?.includes(name.value),
  ).length;
  if (
    !confirm(
      "将此元素的样式写入公共类 " +
        name.value +
        "，本页已使用 " +
        count +
        " 次。",
    )
  )
    return;
  classes[name.value] = structuredClone(props.node.style_overrides);
  emit("theme", { ...value.value, classes });
}
</script>
<template>
  <article>
    <details>
      <summary>样式类与设计变量</summary>
      <label class="stack"
        >应用类（从左到右）<input
          :value="node.classes.join(' ')"
          @change="
            emit(
              'classes',
              ($event.target as HTMLInputElement).value
                .split(/\s+/)
                .filter(Boolean),
            )
          "
      /></label>
      <div class="buttons">
        <button
          v-for="(_, key) in value.classes"
          :key="key"
          @click="emit('classes', [...node.classes, String(key)])"
        >
          + {{ key }}
        </button>
      </div>
      <label class="stack"
        >类名<input v-model="name" placeholder="lead" /></label
      ><button @click="setClass">以此元素更新公共类</button>
      <label>变量名<input v-model="token" placeholder="ink" /></label>
      <label>值<input v-model="color" placeholder="#203D30" /></label
      ><button @click="setToken">保存变量</button>
      <div v-for="(v, key) in value.tokens" :key="key">
        <button
          @click="
            token = String(key);
            color = v;
          "
        >
          {{ "$" + key }} · {{ v }}
        </button>
      </div>
      <label v-for="key in ['mobile', 'tablet'] as const" :key="key"
        >{{ breakpoints[key]
        }}<input
          type="number"
          :value="value[key]"
          @change="update(key, ($event.target as HTMLInputElement).value)"
      /></label>
    </details>
  </article>
</template>
