<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { api } from "../api-client.js";
import { matchesSearch, searchTerms } from "./admin-search.js";
import AdminSearch from "./AdminSearch.vue";
import AdminDrawer from "./AdminDrawer.vue";
import AttachmentPicker from "./AttachmentPicker.vue";

const endpoint = "/api/admin/site-content";
const pages = { activity: "activities.html", honor: "honors.html" };
const categories = { activity: "活动回顾", honor: "荣誉成果" };
const records = ref([]);
const memberCount = ref(null);
const picker = ref(null);
const loading = ref(true);
const ready = ref(false);
const busy = ref(false);
const countInput = ref(null);
const status = ref("");
const failed = ref(false);
const list = ref(null);
const search = ref(null);
const query = ref("");
const category = ref("");
const editor = ref(null);
const countEditor = ref(null);
const contentForm = ref(null);
const draftKind = ref("");

function showEditor(panel) {
  report("");
  if (panel === editor.value && !draftKind.value) {
    contentForm.value.elements.kind.value = category.value || "activity";
  }
  panel.open();
}

function rememberKind() {
  draftKind.value = contentForm.value.elements.kind.value;
}
const terms = computed(() => searchTerms(query.value));
const noMatches = "没有符合搜索条件的官网内容。";

function originalFilename(url) {
  if (!url || url.startsWith("/api/")) return "";
  const filename = url.split(/[?#]/, 1)[0].split("/").pop();
  try {
    return decodeURIComponent(filename);
  } catch {
    return filename;
  }
}

const sections = computed(() => {
  if (!records.value.length) return [];
  const keywords = terms.value;
  const result = Object.entries(categories).map(([kind, title]) => ({ kind, title, rows: [] }));
  for (const record of records.value) {
    const section = result.find(({ kind }) => kind === record.kind);
    if (!section) continue;
    const photos = record.gallery ?? record.images;
    const fields = [record.title, section.title, record.record_date];
    if (!keywords.length || matchesSearch(keywords, fields)) {
      section.rows.push({ record, photos, photoMatch: false });
      continue;
    }
    const matchingPhotos = photos.filter((photo) => matchesSearch(keywords, [
      ...fields, photo.caption, photo.name, photo.alt, originalFilename(photo.url),
    ]));
    if (matchingPhotos.length) section.rows.push({ record, photos: matchingPhotos, photoMatch: true });
  }
  return result.filter(section => (!category.value || category.value === section.kind)
    && (!keywords.length || section.rows.length));
});

const announcement = computed(() => {
  if (!terms.value.length || !records.value.length) return "";
  const count = sections.value.reduce((total, section) => total + section.rows.length, 0);
  return count ? `${count} 项官网内容符合搜索。` : noMatches;
});

watch([terms, category], ([keywords, selected]) => {
  if ((!keywords.length && !selected) || !list.value) return;
  for (const details of list.value.querySelectorAll(".site-content-section, [data-photo-match]")) {
    details.open = true;
  }
}, { flush: "post" });

function report(message, isError = false) {
  failed.value = isError;
  status.value = message;
}

async function load() {
  loading.value = true;
  report("");
  try {
    const state = await api(endpoint);
    records.value = state.records;
    memberCount.value = state.member_count;
    ready.value = true;
  } catch (error) {
    report(error.message, true);
  } finally {
    loading.value = false;
  }
}

async function mutate(action) {
  if (busy.value) return false;
  busy.value = true;
  report("");
  try {
    await action();
    return true;
  } catch (error) {
    report(error.message, true);
    return false;
  } finally {
    busy.value = false;
  }
}

async function publish(event) {
  const form = event.currentTarget;
  const fields = new FormData(form);
  const kind = fields.get("kind");
  const title = fields.get("title").trim();
  const body = fields.get("body");
  const date = fields.get("date") || null;
  await mutate(async () => {
    const attachments = await picker.value.prepare();
    const { record } = await api(endpoint, { kind, title, body, date, attachments });
    records.value.unshift(record);
    category.value = kind;
    query.value = "";
    form.reset();
    draftKind.value = "";
    picker.value.clear();
    editor.value.close();
    report("已发布到" + categories[kind] + "。");
  });
}

function photoName(photo) {
  return photo.caption || photo.name || photo.alt || originalFilename(photo.url);
}

async function remove(event, record, photo = null) {
  const name = photo ? photoName(photo) : record.title;
  const description = photo ? `「${record.title}」中的「${name}」` : `文章「${name}」`;
  const button = event.currentTarget;
  if (!window.confirm(`确定删除${description}？删除后无法恢复。`)) {
    button.focus();
    return;
  }
  const row = button.closest(photo ? "[data-site-photo]" : "[data-site-record]");
  const articleAction = photo && !record.gallery
    ? row.closest("[data-site-record]").querySelector(":scope > .site-content-row > button")
    : null;
  const actions = photo ? ":scope > button" : ":scope > .site-content-row > button";
  const neighbors = [
    row.nextElementSibling?.querySelector(actions),
    row.previousElementSibling?.querySelector(actions),
    articleAction,
    row.closest("details").querySelector("summary"),
  ];
  const value = !photo ? { action: "delete" }
    : record.gallery ? { action: "delete-photo", url: photo.url }
      : { action: "delete-image", image_id: photo.id };
  const success = await mutate(async () => {
    const result = await api(endpoint + "/" + record.id, value);
    if (result.record) records.value = records.value.map((item) => item.id === record.id ? result.record : item);
    else records.value = records.value.filter((item) => item.id !== record.id);
    report(`已删除${description}。`);
  });
  await nextTick();
  if (document.activeElement !== document.body && document.activeElement !== button) return;
  const candidates = success ? neighbors : [button, ...neighbors];
  const target = candidates.find((control) => control?.isConnected && control.getClientRects().length);
  if (target) target.focus();
  else search.value.focus();
}

async function saveCount() {
  await mutate(async () => {
    const data = await api("/api/admin/member-count", { count: countInput.value.valueAsNumber });
    memberCount.value = data.member_count;
    countEditor.value.close();
    report("现有会员人数已更新。");
  });
}

onMounted(load);
</script>

<template>
  <div :aria-busy="loading || busy">
    <p class="form-status" :class="{ 'is-error': failed }" role="status" v-show="status">{{ status }}</p>
    <p v-if="loading" class="list-message">正在读取官网内容…</p>
    <button v-else-if="!ready" type="button" class="button button-outline" @click="load">重试</button>
    <div v-else class="admin-surface">
      <div class="admin-tools">
        <AdminSearch id="site-content-search" ref="search" v-model="query" label="搜索官网内容"
          controls="site-content-list" placeholder="搜索标题、日期或照片" :announcement="announcement" />
        <button class="button button-outline" type="button" :disabled="busy" aria-haspopup="dialog" @click="showEditor(countEditor)">
          协会人数{{ memberCount === null ? "" : " · " + memberCount }}
        </button>
        <button class="button button-primary" type="button" :disabled="busy" aria-haspopup="dialog" @click="showEditor(editor)">发布内容</button>
      </div>
      <div class="site-kind-filter" role="group" aria-label="按官网栏目筛选">
        <button v-for="(title, key) in { '': '全部', ...categories }" :key="key" type="button"
          :aria-pressed="category === key" aria-controls="site-content-list" @click="category = key">{{ title }}</button>
      </div>
      <AdminDrawer ref="editor" title="发布官网内容" :busy="busy">
        <form ref="contentForm" class="editor-form" id="site-content-form" method="post"
          @input="rememberKind" @change="rememberKind" @submit.prevent="publish">
          <label for="site-content-kind">栏目</label>
          <select id="site-content-kind" name="kind">
            <option value="activity">活动回顾</option>
            <option value="honor">荣誉成果</option>
          </select>
          <label for="site-content-title">标题</label>
          <input id="site-content-title" name="title" type="text" maxlength="80" required>
          <label for="site-content-date">日期（可选）</label>
          <input id="site-content-date" name="date" type="date">
          <label for="site-content-body">正文</label>
          <textarea id="site-content-body" name="body" rows="5" maxlength="4000" required></textarea>
          <AttachmentPicker ref="picker" input-id="site-content-image" :busy="busy" />
          <p v-if="failed" class="form-status is-error" role="alert">{{ status }}</p>
          <button class="button button-primary" type="submit" :disabled="busy">{{ busy ? "发布中…" : "发布内容" }}</button>
        </form>
      </AdminDrawer>
      <AdminDrawer ref="countEditor" title="协会人数" :busy="busy">
        <form class="editor-form" id="member-count-form" method="post" @submit.prevent="saveCount">
          <p class="field-note">此数字展示在官网，与注册账号数量分开维护。</p>
          <label for="member-count">现有会员人数</label>
          <input id="member-count" ref="countInput" type="number" min="0" max="9007199254740991" step="1"
            :value="memberCount ?? ''" placeholder="100 余名（文化墙资料）" required>
          <p v-if="failed" class="form-status is-error" role="alert">{{ status }}</p>
          <button class="button button-primary" type="submit" :disabled="busy">保存人数</button>
        </form>
      </AdminDrawer>
      <div>
        <div id="site-content-list" ref="list" class="site-content-sections">
          <p v-if="!records.length" class="list-message">目前没有官网内容。</p>
          <p v-else-if="!sections.length" class="list-message">{{ noMatches }}</p>
          <details v-for="section in sections" :key="section.kind" class="site-content-section" :data-site-section="section.kind" open>
            <summary>{{ section.title }} <span class="field-note">{{ section.rows.length }} 项</span></summary>
            <p v-if="!section.rows.length" class="list-message">此栏目暂无内容。</p>
            <ul v-else class="site-content-list">
              <li v-for="{ record, photos, photoMatch } in section.rows" :key="record.id" :data-site-record="record.id">
                <details v-if="record.gallery" class="site-content-gallery" data-site-gallery
                  :data-photo-match="photoMatch ? '' : undefined" :open="photoMatch">
                  <summary>{{ record.title }} <span class="field-note">{{ photos.length }} 张原图</span></summary>
                  <a class="text-link gallery-destination" :href="pages[record.kind] + '#' + record.anchor">查看官网图集</a>
                  <p v-if="!photos.length" class="list-message">此图集暂无原图。</p>
                  <ul v-else class="site-content-list site-content-photos">
                    <li v-for="photo in photos" :key="photo.url" class="site-content-row" :data-site-photo="photo.url">
                      <div class="site-content-preview">
                        <span class="photo-frame">
                          <img :src="photo.url" width="56" height="44" alt="" loading="lazy" decoding="async">
                        </span>
                        <div>
                          <p>{{ photoName(photo) }}</p>
                          <a class="text-link" :href="photo.url" target="_blank" rel="noopener" :aria-label="'查看原图 ' + photoName(photo)">查看原图</a>
                        </div>
                      </div>
                      <button class="button button-outline button-danger" type="button" :disabled="busy"
                        :aria-label="'删除原图 ' + photoName(photo)" @click="remove($event, record, photo)">删除</button>
                    </li>
                  </ul>
                </details>
                <template v-else>
                  <div class="site-content-row">
                    <div>
                      <p v-if="record.record_date" class="activity-meta">{{ record.record_date }}</p>
                      <a class="text-link" :href="pages[record.kind] + '#' + record.anchor">{{ record.title }}</a>
                    </div>
                    <button v-if="!photoMatch" class="button button-outline button-danger" type="button" :disabled="busy"
                      :aria-label="'删除文章 ' + record.title" @click="remove($event, record)">删除文章</button>
                  </div>
                  <ul v-if="photos.length" class="site-content-list site-content-photos">
                    <li v-for="photo in photos" :key="photo.id" class="site-content-row" :data-site-photo="photo.url">
                      <div class="site-content-preview">
                        <span class="photo-frame">
                          <img :src="photo.url" width="56" height="44" alt="" loading="lazy" decoding="async">
                        </span>
                        <div>
                          <p>{{ photoName(photo) }}</p>
                          <a class="text-link" :href="photo.url" target="_blank" rel="noopener" :aria-label="'查看配图 ' + photoName(photo)">查看原图</a>
                        </div>
                      </div>
                      <button class="button button-outline button-danger" type="button" :disabled="busy"
                        :aria-label="'删除配图 ' + photoName(photo)" @click="remove($event, record, photo)">删除</button>
                    </li>
                  </ul>
                </template>
              </li>
            </ul>
          </details>
        </div>
      </div>
    </div>
  </div>
</template>
