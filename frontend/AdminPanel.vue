<script setup>
import { computed, nextTick, reactive, ref, toRefs } from "vue";
import { api } from "../api-client.js";
import { statusMessage } from "../community-ui.js";
import { views } from "./moderation.js";
import { adminPage } from "./admin-page.js";
import AdminSearch from "./AdminSearch.vue";
import EntryList from "./EntryList.vue";

const emit = defineEmits(["entryRemoved"]);

const pending = reactive(new Set());
const list = ref(null);
const status = ref(null);
const search = ref(null);
const query = ref("");
const filter = ref("all");
const { state, refresh, turn } = adminPage("/api/admin/entries", () => ({ q: query.value, view: filter.value }));
const { pages, page } = toRefs(state);
const counts = computed(() => views.map(view => ({ ...view, count: state.counts[view.id] ?? 0 })));
const announcement = computed(() => state.loading ? "正在读取…" : '共 ' + state.total + ' 条');
const vIcon = { mounted: (element, binding) => element.append(siteIcon(binding.value)) };

async function turnPage(delta) {
  await turn(delta);
  await nextTick();
  list.value.focus({ preventScroll: true });
  list.value.closest("[data-admin-section]").scrollIntoView({ block: "start", behavior: "instant" });
}

const messages = {
  feature: "帖子已加入官网精选。",
  unfeature: "帖子已从官网精选撤下。",
  hide: "内容已隐藏。",
  restore: "内容已恢复显示。",
  delete: "内容和附件已删除。",
};

function actionButton(row, action) {
  return row?.querySelector(`[data-action="${action}"]:not(:disabled)`)
    || row?.querySelector("[data-action]:not(:disabled)");
}

async function moderate(id, action) {
  if (pending.has(id)) return;
  const row = list.value.querySelector("#entry-" + id);
  const button = actionButton(row, action);
  const neighbors = [row?.nextElementSibling, row?.previousElementSibling];
  const entry = state.entries.find(item => item.id === id);
  if (!entry) return;
  if (action === "delete" && !window.confirm(`确定删除「${entry.title}」及其附件？删除后无法恢复。`)) {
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
  if (list.value.closest("[hidden]")) return;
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
  if (!list.value.closest("[hidden]")) refresh();
}
defineExpose({ removeOwner, refresh });
</script>

<template>
  <div class="admin-metrics" role="group" aria-label="按发布类型或状态筛选">
    <button v-for="view in counts" :key="view.id" type="button" :data-view="view.id"
      :aria-pressed="filter === view.id" aria-controls="moderation-list" @click="filter = view.id">
      <span v-icon="view.icon" class="metric-symbol"></span>
      <span>{{ view.label }}</span>
      <strong>{{ state.loading && !state.entries.length ? "—" : view.count }}</strong>
    </button>
  </div>
  <div class="admin-surface">
    <div class="admin-tools">
      <AdminSearch id="moderation-search" ref="search" v-model="query" label="搜索会员发布"
        controls="moderation-list" placeholder="搜索内容、作者或文件名" :announcement="announcement" />
      <span class="admin-result">{{ announcement }}</span>
      <button type="button" class="button button-outline" :disabled="state.loading" @click="refresh">刷新列表</button>
    </div>
    <p ref="status" class="form-status" id="moderation-status" role="status" hidden></p>
    <div ref="list" class="entry-list" id="moderation-list" :aria-busy="state.loading" tabindex="-1">
      <EntryList :state="state" :pending="pending" loading-label="正在读取会员发布…"
        :empty-label="query.trim() ? '没有符合搜索条件的会员发布。' : '当前分类暂无内容。'" @moderate="moderate" />
    </div>
    <div v-if="pages > 1" class="accounts-paging">
      <button class="button button-outline" type="button" :disabled="state.loading || page <= 1" @click="turnPage(-1)">上一页</button>
      <span>{{ page }} / {{ pages }}</span>
      <button class="button button-outline" type="button" :disabled="state.loading || page >= pages" @click="turnPage(1)">下一页</button>
    </div>
  </div>
</template>
