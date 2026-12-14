<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { api } from "../api-client.js";
import { matchesSearch, searchTerms } from "./admin-search.js";
import AdminSearch from "./AdminSearch.vue";

const emit = defineEmits(["deleted"]);
const endpoint = "/api/admin/accounts";
const statuses = { active: "正常", restricted: "限制登录", blocked: "已拉黑" };
const roles = { member: "普通会员", admin: "管理员" };
const titles = { restrict: "限制登录", block: "拉黑账号", restore: "恢复登录", logout: "强制下线", delete: "删除账号" };
const durations = [[1, "1 小时"], [24, "1 天"], [72, "3 天"], [168, "7 天"], [720, "30 天"]];
const beijing = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
});
const accounts = ref([]);
const currentId = ref(null);
const busy = ref(false);
const message = ref("");
const error = ref("");
const search = ref(null);
const list = ref(null);
const query = ref("");
const role = ref("");
const status = ref("");
const page = ref(1);
const size = 10;
const dialog = ref(null);
const target = ref(null);
const action = ref("");
const hours = ref(24);
const confirmation = ref("");
const members = computed(() => accounts.value.filter(row => row.role === "member").length);
const filtered = computed(() => {
  const terms = searchTerms(query.value);
  return accounts.value.filter(row =>
    (!role.value || row.role === role.value) &&
    (!status.value || row.status === status.value) &&
    matchesSearch(terms, [row.username, "#" + row.id])
  );
});
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / size)));
const rows = computed(() => filtered.value.slice((page.value - 1) * size, page.value * size));
watch([query, role, status], () => { page.value = 1; });
watch(pages, count => { page.value = Math.min(page.value, count); });

let expiry;
function update(result) {
  accounts.value = result.accounts;
  currentId.value = result.currentId;
  clearTimeout(expiry);
  // Use server time for expiry, even when the administrator's clock is inaccurate.
  const received = Date.now();
  function expire() {
    const now = result.now + (Date.now() - received) / 1000;
    let next = Infinity;
    for (const row of accounts.value) {
      if (row.status !== "restricted") continue;
      if (row.restrictedUntil <= now) {
        row.status = "active";
        row.restrictedUntil = null;
      } else next = Math.min(next, row.restrictedUntil);
    }
    if (next < Infinity) expiry = setTimeout(expire, Math.min((next - now) * 1000 + 50, 2_000_000_000));
  }
  expire();
}
onUnmounted(() => clearTimeout(expiry));

async function refresh() {
  if (busy.value) return;
  busy.value = true;
  message.value = error.value = "";
  try {
    update(await api(endpoint));
  } catch (reason) {
    error.value = reason.message;
  } finally {
    busy.value = false;
  }
}
function updatePresence(usage) {
  if (busy.value) return;
  for (const row of accounts.value) {
    row.online = usage ? (usage[row.id]?.online ?? 0) : null;
    if (usage) row.sessions = usage[row.id]?.sessions ?? 0;
  }
}
defineExpose({ refresh, updatePresence });

async function turnPage(delta) {
  page.value += delta;
  await nextTick();
  list.value.focus({ preventScroll: true });
  list.value.scrollIntoView({ block: "start" });
}

async function open(row, kind) {
  if (busy.value || row.role !== "member") return;
  target.value = row;
  action.value = kind;
  hours.value = 24;
  confirmation.value = "";
  message.value = error.value = "";
  await nextTick();
  dialog.value.showModal();
}

async function apply() {
  const row = target.value;
  const kind = action.value;
  if (busy.value || !row || row.role !== "member") return;
  const data = { action: kind, revision: row.revision };
  if (kind === "restrict") data.hours = hours.value;
  if (kind === "delete") {
    if (confirmation.value !== row.username) return;
    Object.assign(data, { confirmUsername: confirmation.value, posts: row.posts, resources: row.resources });
  }
  busy.value = true;
  try {
    update(await api(endpoint + "/" + row.id, data));
    if (kind === "delete") emit("deleted", row.id);
    const outcome = {
      restrict: "已限制登录 " + durations.find(([n]) => n === hours.value)[1],
      block: "已拉黑", restore: "已恢复登录", logout: "已强制下线", delete: "账号及其发布内容已永久删除",
    };
    message.value = "「" + row.username + "」" + outcome[kind] + "。";
  } catch (reason) {
    error.value = reason.message;
  } finally {
    busy.value = false;
    dialog.value.close();
  }
  await nextTick();
  const button = document.getElementById("account-row-" + row.id)?.querySelector("button");
  if (button) button.focus({ preventScroll: true });
  else search.value.focus();
}
</script>

<template>
  <div class="accounts-toolbar">
    <p>共 <strong>{{ accounts.length }}</strong> 个账号<span>普通会员 {{ members }} · 管理员 {{ accounts.length - members }}</span></p>
    <button class="button button-outline" type="button" :disabled="busy" @click="refresh">刷新列表</button>
  </div>
  <p class="presence-note">每 5 秒更新在线人数。统计近 15 秒活跃的登录，同一浏览器多个标签页只算一次。</p>
  <div class="accounts-filters">
    <AdminSearch ref="search" id="account-search" v-model="query" label="搜索账号" controls="account-list"
      placeholder="用户名或账号 ID" :announcement="filtered.length + ' 个账号符合条件'" />
    <label>账号角色
      <select v-model="role" aria-controls="account-list">
        <option value="">全部角色</option>
        <option v-for="(label, key) in roles" :key="key" :value="key">{{ label }}</option>
      </select>
    </label>
    <label>登录状态
      <select v-model="status" aria-controls="account-list">
        <option value="">全部状态</option>
        <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
      </select>
    </label>
  </div>
  <p v-if="message || error" class="form-status" :class="{ 'is-error': error }" role="status">{{ error || message }}</p>
  <div ref="list" id="account-list" tabindex="-1" :aria-busy="busy">
    <p v-if="!rows.length" class="list-message">{{ busy ? "正在读取账号…" : error ? "请刷新列表后重试。" : "没有符合条件的账号。" }}</p>
    <table v-else class="accounts-table" aria-label="站内账号">
      <thead>
        <tr><th>用户名</th><th>角色</th><th>登录状态</th><th>发布内容</th><th>在线人数</th><th>操作</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :id="'account-row-' + row.id" :key="row.id">
          <th scope="row">{{ row.username }}<small>#{{ row.id }}{{ row.id === currentId ? ' · 当前账号' : '' }}</small></th>
          <td class="account-role">{{ roles[row.role] }}</td>
          <td class="account-access">
            <span :class="'access-' + row.status">{{ statuses[row.status] }}</span>
            <small v-if="row.restrictedUntil">至 {{ beijing.format(row.restrictedUntil * 1000) }}（北京时间）</small>
          </td>
          <td class="account-posts">帖子 {{ row.posts }} · 资料 {{ row.resources }}</td>
          <td class="account-sessions">
            <strong :class="{ 'is-live': row.online }">{{ row.online === null ? "重连中" : row.online + " 人在线" }}</strong>
            <small>有效会话 {{ row.sessions }}</small>
          </td>
          <td class="account-operations">
            <div v-if="row.role === 'member'" class="account-actions">
              <button v-if="row.status === 'active'" type="button" :disabled="busy" @click="open(row, 'restrict')">限制登录</button>
              <button v-else type="button" :disabled="busy" @click="open(row, 'restore')">{{ row.status === "blocked" ? "解除拉黑" : "解除限制" }}</button>
              <button v-if="row.status !== 'blocked'" type="button" :disabled="busy" @click="open(row, 'block')">拉黑</button>
              <button v-if="row.sessions" type="button" :disabled="busy" @click="open(row, 'logout')">强制下线</button>
              <button type="button" class="is-destructive" :disabled="busy" @click="open(row, 'delete')">删除</button>
            </div>
            <span v-else>仅可查看</span>
          </td>
        </tr>
      </tbody>
    </table>
    <div v-if="rows.length" class="accounts-paging">
      <span>共 {{ filtered.length }} 个结果</span>
      <button class="button button-outline" type="button" :disabled="page <= 1" @click="turnPage(-1)">上一页</button>
      <span>{{ page }} / {{ pages }}</span>
      <button class="button button-outline" type="button" :disabled="page >= pages" @click="turnPage(1)">下一页</button>
    </div>
  </div>

  <dialog ref="dialog" class="account-dialog" aria-labelledby="account-action-title" aria-describedby="account-warning"
    @cancel="busy && $event.preventDefault()">
    <form v-if="target" @submit.prevent="apply">
      <h2 id="account-action-title">{{ titles[action] }}</h2>
      <p class="account-target">{{ target.username }} <span>#{{ target.id }}</span></p>
      <div id="account-warning">
        <p v-if="action === 'restrict'">该会员将在所有设备上退出登录，限制到期后可以重新登录。</p>
        <p v-else-if="action === 'block'">该会员将在所有设备上退出登录。管理员解除拉黑前，此账号无法登录。已有发布内容会保留。</p>
        <p v-else-if="action === 'logout'">结束该账号的所有登录会话。会员可以立即重新登录。</p>
        <p v-else-if="action === 'restore'">解除该账号的登录限制，会员可以重新登录。</p>
        <p v-else class="is-error">将永久删除该账号、{{ target.posts }} 条帖子、{{ target.resources }} 份资料和所有相关附件，包含已隐藏及精选内容。此操作无法撤销。</p>
      </div>
      <label v-if="action === 'restrict'">限制时长
        <select v-model="hours" :disabled="busy">
          <option v-for="[number, label] in durations" :key="number" :value="number">{{ label }}</option>
        </select>
      </label>
      <label v-if="action === 'delete'">输入完整用户名确认删除
        <input v-model="confirmation" required autocomplete="off" spellcheck="false" :disabled="busy" placeholder="请输入上方用户名">
      </label>
      <div class="account-dialog-actions">
        <button class="button button-outline" type="button" :disabled="busy" @click="dialog.close()">取消</button>
        <button class="button button-primary" type="submit" :class="{ 'confirm-delete': action === 'delete' }"
          :disabled="busy || (action === 'delete' && confirmation !== target.username)">
          {{ busy ? "处理中…" : action === "delete" ? "永久删除" : "确认" + titles[action] }}
        </button>
      </div>
    </form>
  </dialog>
</template>
