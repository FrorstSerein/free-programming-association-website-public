export function returnToLogin() {
  const page = location.pathname.slice(1) || "member.html";
  location.replace("/login.html?next=" + encodeURIComponent(page) + location.hash);
}

// Keep files as Blob parts. Reusing the same body on retry also preserves
// the digest saved with the request ID. The server still accepts old JSON clients.
async function postBody(data) {
  const files = [];
  const metadata = JSON.stringify(data, (_, value) => {
    if (!(value instanceof Blob)) return value;
    files.push(value);
    return value.size;
  });
  if (!files.length) return { headers: { "Content-Type": "application/json" }, body: metadata };
  if (typeof document !== "undefined" && !document.body.hasAttribute("data-binary-uploads")) {
    // An older preview may be serving these files until its next restart.
    const encoded = await Promise.all(files.map(file => new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",", 2)[1]);
      reader.onerror = () => reject(new Error("读取文件失败，请重新选择。"));
      reader.readAsDataURL(file);
    })));
    let index = 0;
    return { headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data, (_, field) => field instanceof Blob ? encoded[index++] : field) };
  }
  const header = new TextEncoder().encode(metadata);
  if (header.length > 65536) throw new Error("附件信息过长，请减少文件数量或缩短路径。");
  const prefix = new DataView(new ArrayBuffer(4));
  prefix.setUint32(0, header.length);
  return {
    headers: { "Content-Type": "application/octet-stream" },
    body: new Blob([prefix, header, ...files]),
  };
}

export async function api(path, data) {
  const reading = data === undefined;
  const options = reading ? {} : { method: "POST", ...await postBody(data) };
  // One key per user action, reused only for its automatic retry. Never replay
  // logins, verification messages or administrative account changes.
  const protectedWrite = !reading && (path === "/api/entries" || path === "/api/admin/site-content" ||
    path === "/api/admin/competitions" || (path === "/api/training/practice" && data.action === "answer"));
  if (protectedWrite) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    options.headers["Idempotency-Key"] = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
  }
  const attempts = reading || protectedWrite ? 2 : 1;
  for (let attempt = 1; attempt <= attempts; attempt++) {
    if (attempt > 1) await new Promise(resolve => setTimeout(resolve, 300 + Math.random() * 250));
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), reading ? 12000 : 36000);
    let response;
    let value;
    try {
      response = await fetch(path, { ...options, signal: controller.signal });
      if (attempt < attempts && [502, 503, 504].includes(response.status)) {
        await response.body?.cancel();
        continue;
      }
      value = await response.json();
    } catch {
      if (attempt < attempts && (!response || response.ok)) continue;
      if (response?.status === 401) returnToLogin();
      if (!reading && (!response || response.ok || response.status >= 500)) {
        throw new Error("未能确认提交结果，请先刷新核对，避免重复提交。");
      }
      throw new Error(controller.signal.aborted ? "请求超时，请稍后重试。" : "无法连接服务，请检查网络后重试。");
    } finally {
      clearTimeout(timeout);
    }
    if (!response.ok) {
      if (response.status === 401 && document.body.dataset.page !== "login") returnToLogin();
      throw new Error(value?.error || "请求未完成，请重试。");
    }
    if (value === null) throw new Error("服务响应无效，请稍后重试。");
    return value;
  }
}

// Member feeds and featured posts share the same cursor contract.
export function entryPage(filters, before) {
  const query = new URLSearchParams({ ...filters, limit: "20" });
  if (before != null) query.set("before", before);
  return api("/api/entries?" + query);
}
