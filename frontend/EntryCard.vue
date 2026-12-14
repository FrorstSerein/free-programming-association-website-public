<script setup>
import { computed, ref, watchPostEffect } from "vue";
import { entryContent } from "../entry-card.js";

const props = defineProps({
  entry: { type: Object, required: true },
  moderation: Boolean,
  idPrefix: { type: String, default: "entry-" },
  busy: Boolean,
});
const emit = defineEmits(["moderate"]);
const content = ref(null);
watchPostEffect(() => content.value?.replaceChildren(...entryContent(props.entry)));

const actions = computed(() => {
  const entry = props.entry;
  const remove = ["delete", "删除"];
  if (entry.hidden) return [["restore", "恢复显示"], remove];
  const hide = ["hide", "隐藏"];
  if (entry.kind !== "post") return [hide, remove];
  const feature = entry.featured ? ["unfeature", "撤下精选"] : ["feature", "推荐到官网"];
  return [feature, hide, remove];
});
</script>

<template>
  <article :id="idPrefix + entry.id" class="entry">
    <div ref="content"></div>
    <div v-if="moderation" class="entry-actions">
      <button v-for="[action, label] in actions" :key="action" type="button"
        class="button button-outline" :class="{ 'button-danger': action === 'delete' }"
        :data-action="action" :data-id="entry.id" :disabled="busy"
        @click="emit('moderate', entry.id, action)">{{ label }}</button>
    </div>
  </article>
</template>
