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
    <label :for="id">{{ label }}</label>
    <div class="admin-search-controls">
      <input :id="id" ref="input" v-model="query" type="search" autocomplete="off"
        :aria-controls="controls" :placeholder="placeholder">
      <button type="button" class="button button-outline" :disabled="!query" @click="clear">清除</button>
    </div>
    <p class="sr-only" role="status">{{ announcement }}</p>
  </form>
</template>
