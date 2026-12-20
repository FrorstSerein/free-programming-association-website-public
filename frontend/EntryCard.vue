<script setup>
import { computed, ref, watchPostEffect } from "vue";
import { entryContent } from "../entry-card.js";
import AdminDrawer from "./AdminDrawer.vue";

const props = defineProps({
  entry: { type: Object, required: true },
  moderation: Boolean,
  idPrefix: { type: String, default: "entry-" },
  busy: Boolean,
});
const emit = defineEmits(["moderate"]);
const content = ref(null);
const reader = ref(null);
const expanded = ref(false);
const date = computed(() => new Date(props.entry.created_at * 1000).toLocaleDateString("zh-CN", { timeZone: "Asia/Shanghai" }));
const vCoverIcon = { mounted: (el, binding) => el.append(siteIcon(binding.value)) };

function read() {
  expanded.value = true;
  reader.value.open();
}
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
    <div v-if="!moderation" ref="content"></div>
    <template v-else>
      <div class="entry-summary">
        <button class="entry-cover photo-frame" type="button" :data-kind="entry.kind" aria-haspopup="dialog"
          :aria-label="'查看「' + entry.title + '」详情'" @click="read">
          <img v-if="entry.images?.length" :src="entry.images[0].url" alt="" loading="lazy" decoding="async">
          <span v-else v-cover-icon="entry.kind === 'resource' ? 'folder' : 'chat'"></span>
          <small v-if="entry.images?.length > 1">{{ entry.images.length }} 图</small>
        </button>
        <div>
          <h3>
            <button type="button" aria-haspopup="dialog" @click="read">{{ entry.title }}</button>
            <span v-if="entry.hidden" class="entry-flag is-hidden">已隐藏</span>
            <span v-else-if="entry.featured" class="entry-flag">官网精选</span>
          </h3>
          <p class="entry-meta">
            <span class="entry-category">{{ entry.category }}</span><span>{{ entry.author }}</span><time>{{ date }}</time>
          </p>
          <a v-if="entry.kind === 'resource' && entry.attachment" class="resource-link"
            :download="entry.attachment.name" :href="entry.attachment.url">下载 {{ entry.attachment.name }}</a>
        </div>
      </div>
      <AdminDrawer ref="reader" :title="entry.kind === 'post' ? '帖子详情' : '资料详情'" @close="expanded = false">
        <div v-if="expanded" ref="content" class="entry"></div>
      </AdminDrawer>
    </template>
    <div v-if="moderation" class="entry-actions">
      <button v-for="[action, label] in actions" :key="action" type="button"
        class="button button-outline" :class="{ 'button-danger': action === 'delete' }"
        :data-action="action" :data-id="entry.id" :disabled="busy"
        @click="emit('moderate', entry.id, action)">{{ label }}</button>
    </div>
  </article>
</template>
