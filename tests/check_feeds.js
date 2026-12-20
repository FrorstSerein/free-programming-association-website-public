import assert from "node:assert/strict";
import test from "node:test";
import { entryPage } from "../api-client.js";
import { entryList } from "../frontend/entry-list.js";
import { feedCategories, postCategories, resourceCategories } from "../frontend/categories.js";
import { effectScope, ref } from "vue";
import { adminPage } from "../frontend/admin-page.js";

test("a changed admin search cancels stale results and uses page one", async t => {
  const scope = effectScope();
  t.after(() => scope.stop());
  const query = ref("");
  const requests = [];
  t.mock.method(globalThis, "fetch", path => new Promise(resolve => requests.push({ path, resolve })));
  const list = scope.run(() => adminPage("/admin", () => ({ q: query.value })));
  const older = list.refresh();
  query.value = "例题";
  const latest = list.refresh();
  requests[1].resolve(Response.json({ entries: [{ id: 1 }], page: 1, pages: 3 }));
  await latest;
  requests[0].resolve(Response.json({ entries: [{ id: 8 }], page: 1, pages: 5 }));
  await older;
  assert.equal(list.state.entries[0].id, 1);
  const next = list.turn(1);
  assert.equal(requests[2].path, "/admin?q=" + encodeURIComponent("例题") + "&page=2");
  requests[2].resolve(Response.json({ entries: [], page: 1, pages: 1 }));
  await next;
  assert.equal(list.state.page, 1);
});

test("post and resource menus offer one shared Other option", () => {
  for (const categories of [postCategories, resourceCategories]) {
    assert.equal(categories.filter(name => name === "其他").length, 1);
    assert.ok(!categories.includes("其他资料"));
  }
});

test("Other filters posts, resources and personal publications without broadening works", () => {
  assert.deepEqual(feedCategories.forum, postCategories);
  assert.deepEqual(feedCategories.resources, resourceCategories);
  assert.deepEqual(feedCategories.mine, ["其他"]);
  assert.deepEqual(feedCategories.works, []);
});

test("a failed page can be retried without losing posts or advancing the cursor", async (t) => {
  const paths = [];
  t.mock.method(globalThis, "fetch", async (path) => {
    paths.push(path);
    if (paths.length === 1) return Response.json({ entries: [{ id: 8 }], next: 8 });
    // Fail both the initial request and its single automatic retry.
    if (paths.length <= 3) return Response.json({ error: "读取失败" }, { status: 503 });
    return Response.json({ entries: [{ id: 7 }], next: null });
  });
  const { state, refresh, loadMore } = entryList((before) => entryPage({ kind: "all", scope: "mine" }, before));
  await refresh();
  await Promise.all([loadMore(), loadMore()]);
  assert.equal(state.error, "读取失败");
  assert.equal(state.next, 8);
  assert.deepEqual(state.entries, [{ id: 8 }]);
  await loadMore();
  await loadMore();
  const first = "/api/entries?kind=all&scope=mine&limit=20";
  assert.deepEqual(paths, [first, ...Array(3).fill(first + "&before=8")]);
  assert.equal(state.error, "");
  assert.deepEqual(state.entries, [{ id: 8 }, { id: 7 }]);
});

test("an older request cannot replace refreshed results", async () => {
  const pending = [];
  const { state, refresh } = entryList(() => new Promise((resolve) => pending.push(resolve)));
  const old = refresh();
  const current = refresh();
  pending[1]({ entries: [{ id: 2 }], next: null });
  await current;
  pending[0]({ entries: [{ id: 1 }], next: 1 });
  await old;
  assert.deepEqual(state.entries, [{ id: 2 }]);
  assert.equal(state.next, null);
  assert.equal(state.loading, false);
});
