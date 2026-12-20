<script setup>
import { ref } from "vue";

defineProps({ title: { type: String, required: true }, busy: Boolean });
const dialog = ref(null);

function open() {
  dialog.value.showModal();
  dialog.value.scrollTop = 0;
}
function close() {
  dialog.value.close();
}
defineExpose({ open, close });
</script>

<template>
  <dialog ref="dialog" class="admin-drawer" :aria-label="title" @cancel="busy && $event.preventDefault()">
    <div class="drawer-top">
      <h3>{{ title }}</h3>
      <button type="button" class="drawer-close" aria-label="收起面板" :disabled="busy" @click="close">×</button>
    </div>
    <fieldset class="drawer-body" :disabled="busy" :aria-busy="busy" :aria-label="title">
      <slot />
    </fieldset>
  </dialog>
</template>
