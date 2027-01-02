<script setup lang="ts">
import { ArrowUp, ArrowDown, Trash2, Plus } from "lucide-vue-next";
import { useConfirmation } from "./confirmation";
const ask = useConfirmation();
type Row = { title: string; url: string; children?: Row[] };
defineProps<{ sub?: boolean; routes: Row[] }>();
const rows = defineModel<Row[]>("rows", { required: true });
function move(i: number, d: number) {
  const a = rows.value;
  a.splice(i + d, 0, ...a.splice(i, 1));
}
const ids = new WeakMap<Row, number>();
let next = 0;
function rowKey(row: Row) {
  if (!ids.has(row)) ids.set(row, ++next);
  return ids.get(row)!;
}
async function remove(i: number) {
  if (
    !rows.value[i].children?.length ||
    (await ask(
      "移除主菜单？",
      "下属子菜单将一起移除，保存菜单后生效。",
      "确认移除",
    ))
  )
    rows.value.splice(i, 1);
}
</script>
<template>
  <div :class="{ nested: sub }">
    <TransitionGroup name="sort"
      ><div v-for="(item, i) in rows" :key="rowKey(item)" class="menu-row">
        <div class="flex">
          <input
            v-model.trim="item.title"
            :aria-label="sub ? '子菜单名称' : '主菜单名称'"
            placeholder="菜单名称"
            maxlength="120"
            required
          />
          <select
            :aria-label="sub ? '子菜单目标' : '主菜单目标'"
            :value="
              routes.some((r) => r.url === item.url)
                ? item.url
                : item.url
                  ? 'external'
                  : ''
            "
            @change="
              item.url =
                ($event.target as HTMLSelectElement).value === 'external'
                  ? 'https://'
                  : ($event.target as HTMLSelectElement).value
            "
          >
            <option value="">选择链接</option>
            <option v-for="r in routes" :key="r.url" :value="r.url">
              {{ r.title }}
            </option>
            <option value="external">外部网址</option>
          </select>
          <input
            v-if="!routes.some((r) => r.url === item.url)"
            v-model.trim="item.url"
            :aria-label="sub ? '子菜单链接' : '主菜单链接'"
            :required="!item.children?.length"
            :placeholder="
              item.children?.length
                ? '仅展开子菜单（可留空）'
                : '选择站内链接或填写 https://…'
            "
          />
          <button
            type="button"
            title="上移"
            :disabled="!i"
            @click="move(i, -1)"
          >
            <ArrowUp />
          </button>
          <button
            type="button"
            title="下移"
            :disabled="i === rows.length - 1"
            @click="move(i, 1)"
          >
            <ArrowDown />
          </button>
          <button type="button" title="移除菜单" @click="remove(i)">
            <Trash2 />
          </button>
        </div>
        <MenuRows
          v-if="item.children"
          v-model:rows="item.children"
          :routes="routes"
          sub
        /></div
    ></TransitionGroup>
    <button
      type="button"
      @click="
        rows.push(
          sub ? { title: '', url: '' } : { title: '', url: '', children: [] },
        )
      "
    >
      <Plus />{{ sub ? "添加子菜单" : "添加主菜单" }}
    </button>
  </div>
</template>
