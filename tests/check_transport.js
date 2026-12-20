import test from "node:test";
import assert from "node:assert/strict";
import { api } from "../api-client.js";
import { guideEvents, typewriter } from "../guide-events.js";

const wire = events => {
  const bytes = new TextEncoder().encode(events.map(([kind, data]) =>
    "event: " + kind + "\r\ndata: " + JSON.stringify(data) + "\r\n\r\n").join(""));
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i < bytes.length) controller.enqueue(bytes.slice(i, ++i));
      else controller.close();
    },
  });
};

test("one-byte UTF-8 fragments preserve Chinese, emoji and fenced code", async () => {
  const text = "你好🌱\n" + String.fromCharCode(96).repeat(3) + "python\nprint('ok')";
  const input = [["start", {source:"model"}], ["delta", {text}], ["done", {}]];
  const results = [];
  for await (const {kind, data} of guideEvents(wire(input))) results.push([kind, data]);
  assert.deepEqual(results, input);
});

test("an incomplete stream cannot become conversation history", async () => {
  await assert.rejects(async () => {
    for await (const _ of guideEvents(wire([["start", {}], ["delta", {text: "不完整"}]]))) { /* drain */ }
  }, /ended early/);
});

test("typing stops immediately and reduced motion draws a complete chunk", async () => {
  const seen = [];
  const controller = new AbortController();
  const writer = typewriter(value => { seen.push(value); controller.abort(); }, controller.signal, () => false);
  writer.append("你好🌱");
  assert.equal(await writer.done(), "你");
  assert.deepEqual(seen, ["你"]);
  const fast = typewriter(value => seen.push(value), new AbortController().signal, () => true);
  fast.append("一次显示");
  assert.equal(await fast.done(), "一次显示");
  assert.deepEqual(seen, ["你", "一次显示"]);
});

test("read retries on 503, publication retries with same id, login never replays", async t => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const calls = [];
  globalThis.fetch = async (path, options) => {
    calls.push([path, options]);
    if (path === "/api/login" || calls.length === 3) throw new TypeError("network");
    return Response.json({ok: true}, {status: calls.length === 1 ? 503 : 200});
  };
  assert.deepEqual(await api("/api/session"), {ok:true});
  assert.equal(calls.length, 2);
  const payload = {kind:"post", title:"本地测试"};
  await api("/api/entries", payload);
  const id = calls[2][1].headers["Idempotency-Key"];
  assert.match(id, /^[a-f0-9]{32}$/);
  assert.equal(calls[3][1].headers["Idempotency-Key"], id);
  await api("/api/entries", payload);
  assert.notEqual(calls[4][1].headers["Idempotency-Key"], id);
  await assert.rejects(api("/api/login", {}));
  assert.equal(calls.length, 6);
});

test("binary uploads preserve UTF-8 metadata and original file bytes across retries", async t => {
  const requests = [];
  t.mock.method(globalThis, "fetch", async (_, options) => {
    requests.push(options);
    return Response.json({}, {status: requests.length === 1 ? 502 : 201});
  });
  const data = new File([new Uint8Array([0, 255, 13])], "样例.txt");
  await api("/api/entries", { attachment: { name: data.name, data } });
  const [first, second] = requests;
  assert.equal(first.headers["Content-Type"], "application/octet-stream");
  assert.equal(first.body, second.body);
  const bytes = await first.body.arrayBuffer();
  const offset = 4 + new DataView(bytes).getUint32(0);
  const fields = JSON.parse(new TextDecoder().decode(bytes.slice(4, offset)));
  assert.deepEqual(fields.attachment, { name: data.name, data: 3 });
  assert.deepEqual([...new Uint8Array(bytes, offset)], [0, 255, 13]);
});
