import assert from "node:assert/strict";
import test from "node:test";
import { entryPage } from "../api-client.js";
import { entryList } from "../frontend/entry-list.js";

test("a failed page can be retried without losing posts or advancing the cursor", async (t) => {
  const paths = [];
  t.mock.method(globalThis, "fetch", async (path) => {
    paths.push(path);
    if (paths.length === 1) return Response.json({ entries: [{ id: 8 }], next: 8 });
    if (paths.length === 2) return Response.json({ error: "读取失败" }, { status: 503 });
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
  assert.deepEqual(paths, [first, first + "&before=8", first + "&before=8"]);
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
