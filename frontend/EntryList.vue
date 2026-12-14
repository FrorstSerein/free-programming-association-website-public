<script setup>
import EntryCard from "./EntryCard.vue";

defineProps({
  state: { type: Object, required: true },
  loadMore: Function,
  idPrefix: { type: String, default: "entry-" },
  loadingLabel: { type: String, required: true },
  emptyLabel: { type: String, required: true },
  pending: { type: Set, default: undefined },
});
const emit = defineEmits(["moderate"]);
</script>

<template>
  <p v-if="state.error" class="list-message is-error" role="status">{{ state.error }}</p>
  <template v-if="state.entries.length">
    <EntryCard v-for="entry in state.entries" :key="entry.id" :entry="entry" :id-prefix="idPrefix"
      :moderation="!!pending" :busy="pending?.has(entry.id)"
      @moderate="(id, action) => emit('moderate', id, action)" />
  </template>
  <p v-else-if="!state.error" class="list-message">{{ state.loading ? loadingLabel : emptyLabel }}</p>
  <button v-if="loadMore && state.next" type="button" class="button button-outline entry-more"
    :disabled="state.loading" @click="loadMore">{{ state.loading ? "正在读取…" : "加载更多" }}</button>
</template>
