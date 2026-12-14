<script setup>
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { api } from "../api-client.js";
import { statusMessage } from "../community-ui.js";
import { matchesSearch, searchTerms } from "./admin-search.js";
import { entryList } from "./entry-list.js";
import AdminSearch from "./AdminSearch.vue";
import EntryList from "./EntryList.vue";

const emit = defineEmits(["entryRemoved"]);

// Search spans all posts and resources. Keep the list and its focus during moderation.
const { state, refresh } = entryList(() => api("/api/admin/entries"), { keepOnRefresh: true });
const pending = reactive(new Set());
const list = ref(null);
const status = ref(null);
const search = ref(null);
const query = ref("");
const terms = computed(() => searchTerms(query.value));
const noMatches = "没有符合搜索条件的会员发布。";
const displayed = computed(() => ({
  ...state,
  entries: terms.value.length ? state.entries.filter((entry) => matchesSearch(terms.value, [
    entry.title, entry.author, entry.category, entry.body, entry.kind === "post" ? "帖子" : "资料",
    entry.attachment?.name, ...(entry.images || []).map((image) => image.name),
  ])) : state.entries,
}));
const announcement = computed(() => {
  if (!terms.value.length || !state.entries.length || state.loading || state.error) return "";
  const count = displayed.value.entries.length;
  return count ? `${count} 条会员发布符合搜索。` : noMatches;
});
const messages = {
  feature: "帖子已加入官网精选。",
  unfeature: "帖子已从官网精选撤下。",
  hide: "内容已隐藏。",
  restore: "内容已恢复显示。",
  delete: "内容和附件已删除。",
};

function actionButton(row, action) {
  return row?.querySelector(`[data-action="${action}"]:not(:disabled)`)
    || row?.querySelector("button:not(:disabled)");
}

async function moderate(id, action) {
  if (pending.has(id)) return;
  const row = list.value.querySelector("#entry-" + id);
  const button = actionButton(row, action);
  const neighbors = [row?.nextElementSibling, row?.previousElementSibling];
  if (action === "delete" && !window.confirm("确定删除这条会员发布及其附件？删除后无法恢复。")) {
    button?.focus();
    return;
  }
  pending.add(id);
  statusMessage(status.value, "");
  let success = false;
  try {
    await api("/api/admin/entries/" + id, { action });
    success = true;
    statusMessage(status.value, messages[action]);
    if (action === "delete") {
      state.entries = state.entries.filter((entry) => entry.id !== id);
      emit("entryRemoved");
    }
    await refresh();
  } catch (error) {
    statusMessage(status.value, error.message, true);
  } finally {
    pending.delete(id);
  }
  await nextTick();
  const remaining = list.value.querySelector("#entry-" + id);
  if (success) animateNavigation(remaining?.querySelector("h3"), "feedback");
  if (document.activeElement !== document.body && document.activeElement !== button) return;
  const target = actionButton(remaining, action)
    || neighbors.filter((item) => item?.isConnected).map((item) => actionButton(item, action)).find(Boolean)
    || actionButton(list.value, action);
  if (target) target.focus();
  else search.value.focus();
}

function removeOwner(id) {
  state.entries = state.entries.filter((entry) => entry.owner_id !== id);
  refresh();
}

defineExpose({ removeOwner });
onMounted(refresh);
</script>

<template>
  <p ref="status" class="form-status" id="moderation-status" role="status" hidden></p>
  <AdminSearch id="moderation-search" ref="search" v-model="query" label="搜索会员发布"
    controls="moderation-list" placeholder="标题、作者、分类、正文或文件名" :announcement="announcement" />
  <div ref="list" class="entry-list" id="moderation-list" :aria-busy="state.loading" tabindex="-1">
    <EntryList :state="displayed" :pending="pending" loading-label="正在读取会员发布…"
      :empty-label="state.entries.length ? noMatches : '目前没有会员发布。'" @moderate="moderate" />
  </div>
</template>
