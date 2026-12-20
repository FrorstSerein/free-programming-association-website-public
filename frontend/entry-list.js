import { reactive } from "vue";

export function entryList(fetchEntries) {
  const state = reactive({ entries: [], next: null, loading: true, error: "" });
  let revision = 0;

  async function fetchPage(append) {
    const request = ++revision;
    state.loading = true;
    state.error = "";
    if (!append) {
      state.next = null;
      state.entries = [];
    }
    try {
      const { entries, next } = await fetchEntries(append ? state.next : null);
      if (revision !== request) return;
      state.entries = append ? state.entries.concat(entries) : entries;
      state.next = next ?? null;
    } catch (error) {
      if (revision === request) state.error = error.message;
    } finally {
      if (revision === request) state.loading = false;
    }
  }

  return {
    state,
    refresh: () => fetchPage(false),
    loadMore: () => {
      if (state.next && !state.loading) return fetchPage(true);
    },
  };
}
