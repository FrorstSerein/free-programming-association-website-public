<script setup>
import { computed, ref } from "vue";
import { api, entryPage } from "../api-client.js";
import { entryList } from "./entry-list.js";
import EntryCard from "./EntryCard.vue";
import { feedCategories } from "./categories.js";

const props = defineProps({ workspace: { type: String, required: true } });
const page = props.workspace;
const featuredCover = "assets/featured-coding-desk.webp";
const feeds = {
  forum: { kind: "post" },
  works: { kind: "post", scope: "projects" },
  resources: { kind: "resource" },
  mine: { kind: "all", scope: "mine" },
};
const empty = {
  forum: "还没有帖子，欢迎分享你的学习或项目经验。",
  works: "暂无会员作品。在论坛发布「项目实践」类帖子，即可在这里展示。",
  resources: "还没有资料，上传一份资料与协会成员分享。",
  mine: "你还没有发布过帖子或资料。",
};
const categories = feedCategories[page];
const allLabel = page === "mine" ? "帖子与资料" : "全部";
const prefix = { works: "work-", mine: "mine-" }[page] || "";
const query = ref("");
const category = ref("");
const oldest = ref(false);
const reader = ref(null);
const selected = ref(null);
const date = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", dateStyle: "medium" });
const currentYear = date.format(Date.now()).split("年")[0] + "年";
const filtered = computed(() => Boolean(query.value || category.value));

const { state, refresh, loadMore } = entryList(before => {
  const options = { ...feeds[page] };
  if (query.value) options.q = query.value;
  if (category.value) options.category = category.value;
  if (oldest.value) options.order = "oldest";
  return entryPage(options, before);
});
const featured = entryList(() => api("/api/entries?kind=post&scope=featured&limit=3"));
const picks = featured.state;

function choose(value) {
  if (category.value === value) return;
  category.value = value;
  refresh();
}
function search(value) {
  if (value.trim() === query.value) return;
  query.value = value.trim();
  refresh();
}
function activate(reset = false) {
  if (reset) {
    query.value = "";
    category.value = "";
    oldest.value = false;
  }
  return Promise.all([refresh(), featured.refresh()]);
}
function openEntry(entry) {
  selected.value = entry;
  reader.value.showModal();
  reader.value.scrollTop = 0;
}
defineExpose({ activate, search, query, category });
</script>

<template>
  <div class="member-columns">
    <div class="member-list">
      <div class="feed-controls">
        <div v-if="categories.length" class="feed-categories" role="group" aria-label="按分类查看">
          <button v-for="name in ['', ...categories]" :key="name" type="button"
            :aria-pressed="category === name" @click="choose(name)">{{ name || allLabel }}</button>
        </div>
        <strong v-else>项目作品</strong>
        <button class="feed-order" type="button" :aria-label="oldest ? '最早发布' : '最新发布'"
          :title="oldest ? '切换为最新发布' : '切换为最早发布'" @click="oldest = !oldest; refresh()">
          <span>{{ oldest ? "最早发布" : "最新发布" }}</span>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="oldest ? 'M6 15l6-6 6 6' : 'M6 9l6 6 6-6'"/></svg>
        </button>
      </div>
      <div class="entry-list" :aria-busy="state.loading">
        <p v-if="state.error" role="status" class="list-message is-error">
          {{ state.error }} <button type="button" class="text-link" @click="state.next ? loadMore() : refresh()">重试</button>
        </p>
        <p v-else-if="!state.entries.length" class="list-message" role="status">
          {{ state.loading ? "正在读取…" : filtered ? "暂时没有匹配的内容。" : empty[page] }}
        </p>
        <article v-for="item in state.entries" :key="item.id" :id="prefix + 'entry-' + item.id"
          class="member-post" :class="{ 'with-image': item.images?.length }" :data-category="item.category">
          <div class="post-author">
            <span class="post-avatar" aria-hidden="true">{{ Array.from(item.author).at(-1).toUpperCase() }}</span>
            <strong>{{ item.author }}</strong>
            <time :datetime="new Date(item.created_at*1000).toISOString()" :title="date.format(item.created_at * 1000)">
              {{ date.format(item.created_at * 1000).replace(currentYear, "") }}
            </time>
            <span class="post-tag">{{ item.category }}</span>
            <span v-if="item.hidden" class="post-hidden">已隐藏</span>
            <span v-else-if="item.featured" class="post-star"><span aria-hidden="true">★</span> 官网精选</span>
          </div>
          <h3><button type="button" aria-haspopup="dialog" @click="openEntry(item)">{{ item.title }}</button></h3>
          <p v-if="item.body" class="post-summary">{{ item.body }}</p>
          <a v-if="item.kind === 'resource' && item.attachment" class="resource-download"
            :href="item.attachment.url" :download="item.attachment.name">下载 {{ item.attachment.name }}</a>
          <div v-if="item.images?.length" class="post-image photo-frame">
            <img :src="item.images[0].url" alt="" loading="lazy" decoding="async">
            <small v-if="item.images.length > 1">{{ item.images.length }} 张</small>
          </div>
        </article>
        <button v-if="state.next && !state.error" type="button" class="button button-outline entry-more"
          :disabled="state.loading" @click="loadMore">{{ state.loading ? "正在读取…" : "加载更多" }}</button>
      </div>
    </div>
    <aside class="featured-shelf" aria-label="官网精选">
      <div class="shelf-heading"><h2>官网精选</h2><a href="featured.html">查看全部</a></div>
      <p v-if="picks.error" role="status" class="list-message">{{ picks.error }}
        <button type="button" class="text-link" @click="featured.refresh()">重试</button>
      </p>
      <p v-else-if="!picks.entries.length" class="list-message">{{ picks.loading ? "正在读取…" : "暂无精选内容" }}</p>
      <button v-for="(item, index) in picks.entries" :key="item.id" type="button"
        :class="index ? 'shelf-item' : 'shelf-lead photo-frame'" aria-haspopup="dialog" @click="openEntry(item)">
        <template v-if="index === 0">
          <img :src="featuredCover" alt="" decoding="async">
          <span><small>{{ item.category }}</small>{{ item.title }}</span>
        </template>
        <template v-else>
          <i aria-hidden="true">0{{ index + 1 }}</i>
          <span>{{ item.title }}<small>{{ item.category }}</small></span>
        </template>
      </button>
    </aside>
    <dialog ref="reader" class="member-reader" :aria-label="selected?.title || '阅读内容'"
      @click.self="reader.close()" @close="selected = null">
      <div class="reader-content">
        <button class="member-close" type="button" aria-label="关闭详情" @click="reader.close()">×</button>
        <EntryCard v-if="selected" :entry="selected" :id-prefix="page + '-detail-'" />
      </div>
    </dialog>
  </div>
</template>
