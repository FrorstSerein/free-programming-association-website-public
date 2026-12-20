<script setup>
import { computed, nextTick, onMounted, ref } from "vue";
import { api } from "../api-client.js";
import AdminSearch from "./AdminSearch.vue";
import AdminDrawer from "./AdminDrawer.vue";
import { matchesSearch, searchTerms } from "./admin-search.js";

const endpoint = "/api/admin/competitions";
const records = ref([]);
const search = ref("");
const busy = ref(false);
const status = ref("");
const failed = ref(false);
const titleInput = ref(null);
const editor = ref(null);
const blank = () => ({ title: "", body: "", mode: "signup", deadline: "", signup_url: "", year: null });
const draft = ref(blank());
let initial = JSON.stringify(draft.value);
const filtered = computed(() => {
  const terms = searchTerms(search.value);
  return records.value.filter((row) => matchesSearch(terms, [
    row.title, row.body, row.deadline, row.year, row.accepting ? "报名中" : "往期",
  ]));
});

async function request(payload) {
  if (busy.value) return;
  busy.value = true;
  failed.value = false;
  status.value = "";
  try {
    const result = await api(endpoint, payload);
    records.value = result.competitions;
    if (payload) {
      const saved = payload.action === "save";
      if (saved || draft.value.id === payload.id) {
        draft.value = blank();
        initial = JSON.stringify(draft.value);
      }
      if (saved) editor.value.close();
      status.value = saved ? "赛事已保存，比赛信息页已更新。" : "赛事已删除。";
      if (saved) search.value = "";
    }
  } catch (error) {
    status.value = error.message;
    failed.value = true;
  } finally {
    busy.value = false;
  }
}

async function edit(row = null) {
  if (draft.value.id !== row?.id) {
    if (JSON.stringify(draft.value) !== initial && !window.confirm("切换赛事会丢弃当前未保存的内容，确定切换？")) return;
    draft.value = row ? { id: row.id, title: row.title, body: row.body, year: row.year,
      mode: row.deadline ? "signup" : "history", deadline: row.deadline || "", signup_url: row.signup_url || "" } : blank();
    initial = JSON.stringify(draft.value);
  }
  failed.value = false;
  status.value = "";
  await nextTick();
  editor.value.open();
  titleInput.value.focus();
}

function remove(row) {
  if (window.confirm("确定删除赛事「" + row.title + "」？删除后无法恢复。")) {
    request({ action: "delete", id: row.id });
  }
}

onMounted(() => request());
</script>

<template>
  <p v-if="status" class="form-status" :class="{ 'is-error': failed }" role="status">{{ status }}</p>
  <div class="admin-surface" :aria-busy="busy">
    <div class="admin-tools">
      <AdminSearch id="contest-search" v-model="search" label="搜索赛事" controls="contest-list"
        placeholder="搜索赛事名称、年份或说明" :announcement="search ? filtered.length + ' 项赛事' : ''" />
      <span class="admin-result">共 {{ filtered.length }} 项</span>
      <button class="button button-primary" type="button" :disabled="busy" aria-haspopup="dialog" @click="edit()">新增赛事</button>
    </div>
    <AdminDrawer ref="editor" :title="draft.id ? '编辑赛事' : '新增赛事'" :busy="busy">
      <form class="editor-form" id="competition-form" @submit.prevent="request({ ...draft, action: 'save' })">
        <label for="contest-title">赛事名称</label>
        <input ref="titleInput" v-model.trim="draft.title" id="contest-title" maxlength="80" required>
        <label for="contest-mode">信息类型</label>
        <select id="contest-mode" v-model="draft.mode">
          <option value="signup">报名通知</option>
          <option value="history">历届赛事</option>
        </select>
        <template v-if="draft.mode === 'signup'">
          <label for="contest-deadline">报名截止日期</label>
          <input v-model="draft.deadline" id="contest-deadline" type="date" required>
          <p class="field-note">按北京时间计算，截止日结束后自动归入历届赛事。</p>
          <label for="contest-link">报名链接</label>
          <input v-model.trim="draft.signup_url" id="contest-link" type="url" placeholder="https://" maxlength="1024" required>
        </template>
        <template v-else>
          <label for="contest-year">赛事年份</label>
          <input v-model.number="draft.year" id="contest-year" type="number" min="1000" max="9999" required>
        </template>
        <label for="contest-body">赛事说明</label>
        <textarea v-model="draft.body" id="contest-body" rows="4" maxlength="2000" required></textarea>
        <p v-if="failed" class="form-status is-error" role="alert">{{ status }}</p>
        <div class="inline-links">
          <button class="button button-primary" type="submit" :disabled="busy">保存赛事</button>
          <button class="button button-outline" type="button" :disabled="busy" @click="editor.close()">收起</button>
        </div>
      </form>
    </AdminDrawer>
    <div>
      <ul id="contest-list" class="site-content-list">
        <li v-for="row in filtered" :key="row.id" class="site-content-row">
          <div>
            <p class="activity-meta" :class="{ accepting: row.accepting }">{{ row.accepting ? "报名中" : "往期" }} · {{ row.deadline || row.year }}</p>
            <a class="text-link" :href="'competitions.html#competition-' + row.id">{{ row.title }}</a>
          </div>
          <div class="inline-links">
            <button class="button button-outline" type="button" :disabled="busy" @click="edit(row)">编辑</button>
            <button class="button button-outline button-danger" type="button" :disabled="busy" @click="remove(row)">删除</button>
          </div>
        </li>
      </ul>
      <p v-if="!busy && !filtered.length" class="list-message">没有符合条件的赛事。</p>
      <button v-if="failed" type="button" class="button button-outline" @click="request()">重新读取</button>
    </div>
  </div>
</template>
