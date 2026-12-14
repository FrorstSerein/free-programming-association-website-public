export function returnToLogin() {
  const page = location.pathname.slice(1) || "member.html";
  location.replace("/login.html?next=" + encodeURIComponent(page) + location.hash);
}

export async function api(path, data) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("无法连接服务，请检查网络后重试。");
  }
  const value = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && document.body.dataset.page !== "login") {
      returnToLogin();
    }
    throw new Error(value?.error || "请求未完成，请重试。");
  }
  if (value === null) throw new Error("服务响应无效，请稍后重试。");
  return value;
}

// Member feeds and featured posts share the same cursor contract.
export function entryPage(filters, before) {
  const query = new URLSearchParams({ ...filters, limit: "20" });
  if (before != null) query.set("before", before);
  return api("/api/entries?" + query);
}
