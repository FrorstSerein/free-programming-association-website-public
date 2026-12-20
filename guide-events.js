// Streaming POST with cookies: EventSource cannot send a JSON request body.
export async function* guideEvents(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let pending = "";
  let started = false;
  let length = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      pending += decoder.decode(value, { stream: !done });
      if (pending.length > 256 * 1024) throw new Error("oversized event");
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(pending))) {
        const record = pending.slice(0, boundary.index);
        pending = pending.slice(boundary.index + boundary[0].length);
        if (!record || record.startsWith(":")) continue;
        const kind = /^event: *(\w+)/m.exec(record)?.[1];
        const data = JSON.parse(/^data: *(.*)$/m.exec(record)?.[1]);
        if (!started && kind === "start") {
          started = true;
        } else if (started && kind === "delta" && typeof data.text === "string") {
          length += data.text.length;
          if (length > 32000) throw new Error("oversized answer");
        } else if (started && (kind === "interrupted" || (kind === "done" && length))) {
          yield { kind, data };
          return;
        } else {
          throw new Error("invalid response");
        }
        yield { kind, data };
      }
      if (done) throw new Error("stream ended early");
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

// Keep the animation independent of network reads. Catch up on large code blocks.
export function typewriter(draw, signal, reduced) {
  let buffer = [];
  let text = "";
  let timer = null;
  let finish;
  const complete = new Promise(resolve => { finish = resolve; });
  function tick() {
    timer = null;
    const count = reduced() ? buffer.length : Math.max(1, Math.ceil(buffer.length / 120));
    text += buffer.splice(0, count).join("");
    draw(text);
    if (buffer.length) timer = setTimeout(tick, 22);
    else if (closed) finish(text);
  }
  let closed = false;
  signal.addEventListener("abort", () => {
    clearTimeout(timer);
    buffer = [];
    finish(text);
  }, { once: true });
  return {
    append(delta) {
      if (signal.aborted || closed) return;
      buffer.push(...Array.from(delta));
      if (timer === null) timer = setTimeout(tick, 0);
    },
    done() {
      closed = true;
      if (timer === null) finish(text);
      return complete;
    },
  };
}
