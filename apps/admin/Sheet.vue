<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from "vue";
defineProps<{ locked?: boolean }>();
defineEmits(["dismiss"]);
const dialog = ref<HTMLDialogElement>();
onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());
</script>
<template>
  <dialog
    ref="dialog"
    class="sheet"
    @cancel.prevent="!locked && $emit('dismiss')"
    @click.self="!locked && $emit('dismiss')"
  >
    <slot />
  </dialog>
</template>
