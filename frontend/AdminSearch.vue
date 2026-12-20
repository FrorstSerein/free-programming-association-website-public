<script setup>
import { ref } from "vue";

defineProps({
  id: { type: String, required: true },
  label: { type: String, required: true },
  controls: { type: String, required: true },
  placeholder: { type: String, required: true },
  announcement: { type: String, default: "" },
});
const query = defineModel({ type: String, required: true });
const input = ref(null);

function focus() {
  input.value?.focus();
}

function clear() {
  query.value = "";
  focus();
}

defineExpose({ focus });
</script>

<template>
  <form class="admin-search" role="search" :aria-label="label" @submit.prevent>
    <label class="sr-only" :for="id">{{ label }}</label>
    <div class="admin-search-controls">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15.5 15.5 5.5 5.5"/></svg>
      <input :id="id" ref="input" v-model="query" type="search" autocomplete="off"
        :aria-controls="controls" :placeholder="placeholder">
      <button v-show="query" type="button" class="clear-search" :aria-label="'清除' + label" @click="clear">×</button>
    </div>
    <p class="sr-only" role="status">{{ announcement }}</p>
  </form>
</template>
