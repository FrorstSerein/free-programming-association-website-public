import { reactive, ref, watch, onScopeDispose } from "vue";
import { api } from "../api-client.js";
import { matchesSearch, searchTerms } from "./admin-search.js";

// During a rolling upgrade an old preview can return the legacy full list.
function legacyPage(data, params) {
  const terms = searchTerms(params.get("q"));
  const view = params.get("view");
  const items = data.accounts || data.entries;
  let matches;
  if (data.accounts) {
    data.amount = items.length;
    data.members = items.filter(r => r.role === "member").length;
    data.onlineCount = items.filter(r => r.online > 0).length;
    matches = items.filter(r => (!params.get("role") || params.get("role") === r.role)
      && (!params.get("status") || params.get("status") === r.status)
      && (params.get("online") !== "1" || r.online)
      && matchesSearch(terms, [r.username, "#" + r.id]));
  } else {
    const results = items.filter(r => matchesSearch(terms, [r.title, r.body, r.author, r.category,
      r.kind === "post" ? "帖子" : "资料", r.attachment?.name, ...(r.images || []).map(i => i.name)]));
    const groups = { all: results, post: results.filter(r => r.kind === "post"),
      resource: results.filter(r => r.kind === "resource"), hidden: results.filter(r => r.hidden),
      featured: results.filter(r => r.featured && !r.hidden) };
    data.counts = Object.fromEntries(Object.entries(groups).map(([key,rows]) => [key, rows.length]));
    matches = groups[view];
  }
  data.total = matches.length;
  data.pages = Math.max(1, Math.ceil(matches.length / 10));
  data.page = Math.min(Number(params.get("page")), data.pages);
  data[data.accounts ? "accounts" : "entries"] = matches.slice((data.page - 1) * 10, data.page * 10);
}

// The latest filter change wins even when an older request finishes during debounce.
export function adminPage(path, filters) {
  const state = reactive({ entries: [], accounts: [], counts: {}, amount: 0, members: 0, onlineCount: 0,
    page: 1, pages: 1, total: 0, loading: false, error: "", disconnected: false });
  const page = ref(1);
  let revision = 0;
  let inFlight = false;
  let timer;

  async function refresh(background = false) {
    if (background === true && (inFlight || state.loading)) return;
    clearTimeout(timer);
    inFlight = true;
    const request = ++revision;
    if (background !== true) state.loading = true;
    const params = new URLSearchParams({ ...filters(), page: String(page.value) });
    try {
      const result = await api(path + "?" + params);
      if (revision !== request) return;
      if (result.page == null) legacyPage(result, params);
      page.value = result.page;
      Object.assign(state, result, { error: "", disconnected: false });
    } catch (error) {
      if (revision === request) {
        state.error = error.message;
        state.disconnected = true;
        page.value = state.page;
      }
    } finally {
      if (revision === request) {
        state.loading = false;
        inFlight = false;
      }
    }
  }

  watch(filters, (current, previous) => {
    clearTimeout(timer);
    revision++;
    page.value = 1;
    state.loading = true;
    state.entries = [];
    state.accounts = [];
    state.total = 0;
    state.pages = 1;
    state.page = 1;
    timer = setTimeout(refresh, current.q === previous.q ? 0 : 220);
  }, { flush: "sync" });
  onScopeDispose(() => {
    clearTimeout(timer);
    revision++;
  });
  return { state, refresh, turn: (delta) => {
    if (state.loading) return;
    page.value = Math.max(1, Math.min(state.pages, state.page + delta));
    return refresh();
  } };
}
