import { guideEvents, typewriter } from "./guide-events.js";

const icons = {
  close: "M6 6l12 12M18 6 6 18",
  rotate: "M20 11a8 8 0 0 0-14-4L4 9m0-5v5h5m-5 4a8 8 0 0 0 14 4l2-2m0 5v-5h-5",
  next: "m9 6 6 6-6 6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  send: "M12 20V4m-7 7 7-7 7 7",
  join: "M3 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M13 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M19 7v6m-3-3h6",
  cup: "M6 3h12v5a6 6 0 0 1-12 0zM6 5H2v2q0 5 6 5M18 5h4v2q0 5-6 5M12 14v6M7 21h10",
  code: "m7 7-5 5 5 5M17 7l5 5-5 5M14 3l-4 18",
  book: "M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14",
  calendar: "M3 5h18v16H3zM7 3v4M17 3v4M3 10h18M7 14h3M14 14h3M7 17h3",
  people: "M15 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2M18 5a4 4 0 0 1 0 7",
};

function icon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
}

const topics = [
  ["怎样加入自由编程协会？", "join"],
  ["最近有哪些比赛可以报名？", "cup"],
  ["用 Python 写一个二分查找", "code"],
  ["能体验哪些编程项目？", "code"],
  ["协会平时有什么活动？", "calendar"],
  ["在哪里看会员的作品？", "people"],
  ["零基础从哪里开始练习？", "book"],
  ["协会有哪些荣誉？", "cup"],
  ["用爬楼梯的例子讲讲动态规划", "code"],
];

const guide = document.createElement("div");
guide.className = "xy-guide";
const portrait = '<img src="assets/xiaoyou.webp" width="576" height="864" alt="" decoding="async" fetchpriority="low">';
guide.innerHTML = `
  <div class="xy-dock">
    <button type="button" id="xy-launch" class="xy-launch" aria-label="问问小由" aria-haspopup="dialog" aria-controls="xy-panel" aria-expanded="false">
      <span class="xy-sculpt">
        <span class="xy-orb"></span>
        <span class="xy-avatar">${portrait}</span>
        <span class="xy-tag">问问小由</span>
      </span>
    </button>
    <button type="button" class="xy-fold" aria-controls="xy-launch">${icon("next")}<span>小由</span></button>
  </div>
  <dialog id="xy-panel" class="xy-panel" aria-label="小由，协会助手">
    <div class="xy-banner">
      <div class="xy-brand" tabindex="-1" autofocus><img src="assets/association-logo-144.png" width="25" height="25" alt="">自由编程协会</div>
      <div class="xy-greeting">你好，<br>我是<em>小由</em><span aria-hidden="true">✦</span></div>
      <div class="xy-figure">${portrait}</div>
      <span class="xy-face" aria-hidden="true"><img width="1344" height="896" alt="" decoding="async"></span>
      <button type="button" class="xy-dismiss" aria-label="关闭小由对话">${icon("close")}</button>
    </div>
    <div class="xy-start">
      <div class="xy-topline">
        <strong>想了解什么？</strong>
        <button type="button" class="xy-switch">${icon("rotate")} 换一换</button>
      </div>
      <div class="xy-questions"></div>
    </div>
    <div class="xy-log" role="log" aria-label="对话记录" aria-live="polite" tabindex="0" hidden></div>
    <button type="button" class="xy-again" hidden>${icon("rotate")} 重新提问</button>
    <button type="button" class="xy-again xy-stop" hidden>${icon("close")} 停止生成</button>
    <form class="xy-compose">
      <textarea rows="1" maxlength="2000" enterkeyhint="send" aria-label="向小由提问" autocomplete="off" placeholder="问问协会，或粘贴一段代码…" spellcheck="false"></textarea>
      <button type="submit" aria-label="发送" disabled>${icon("send")}</button>
    </form>
    <p class="xy-note"><span>小由 · 协会与编程问答</span>
      <button type="button" class="xy-privacy" aria-pressed="false" hidden>仅离线</button>
    </p>
  </dialog>`;
document.body.append(guide);

const find = (selector) => guide.querySelector(selector);
const launch = find(".xy-launch");
const fold = find(".xy-fold");
const panel = find(".xy-panel");
const suggestions = find(".xy-questions");
const log = find(".xy-log");
const input = find("textarea");
const submit = find("[type=submit]");
const again = find(".xy-again");
const stop = find(".xy-stop");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
let activeRequest;
const faces = find(".xy-face img");
let offset = 0;
let pending = false;
const conversation = [];
const privacy = find(".xy-privacy");
let offlineOnly = false;
privacy.addEventListener("click", () => {
  if (pending) return;
  offlineOnly = !offlineOnly;
  conversation.length = 0;
  privacy.setAttribute("aria-pressed", String(offlineOnly));
  privacy.textContent = offlineOnly ? "恢复在线" : "仅离线";
  if (offlineOnly) find(".xy-note span").textContent = "本次对话只使用本地资料";
  else loadStatus();
});

const dockKey = "xiaoyou.folded";
function setFolded(folded) {
  guide.classList.toggle("xy-folded", folded);
  launch.inert = folded;
  fold.setAttribute("aria-expanded", String(!folded));
  fold.title = folded ? "展开小由" : "将小由收至右侧";
  fold.setAttribute("aria-label", fold.title);
}
// Leave the reading and practice column clear until the visitor chooses a position.
const compactDock = matchMedia(document.body.matches(".home-page, .honors-page") ? "(max-width: 1579px)" : "(max-width: 980px)");
let dockPreference = null;
try { dockPreference = localStorage.getItem(dockKey); } catch { /* Private browsing. */ }
setFolded(dockPreference === null ? compactDock.matches : dockPreference === "1");
compactDock.addEventListener("change", () => {
  if (dockPreference === null) setFolded(compactDock.matches);
});
fold.addEventListener("click", () => {
  setFolded(!launch.inert);
  dockPreference = launch.inert ? "1" : "0";
  try { localStorage.setItem(dockKey, dockPreference); } catch { /* Still works on this page. */ }
  if (!launch.inert) launch.focus({ preventScroll: true });
});

const tilt = matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
launch.addEventListener("pointermove", event => {
  if (!tilt.matches || event.pointerType === "touch") return;
  const rect = launch.getBoundingClientRect();
  launch.style.setProperty("--xy-tilt-x", (0.5 - (event.clientY - rect.top) / rect.height) * 18 + "deg");
  launch.style.setProperty("--xy-tilt-y", ((event.clientX - rect.left) / rect.width - 0.5) * 24 + "deg");
});
launch.addEventListener("pointerleave", () => {
  launch.style.removeProperty("--xy-tilt-x");
  launch.style.removeProperty("--xy-tilt-y");
});

function renderSuggestions() {
  suggestions.replaceChildren();
  for (const [question, glyph] of topics.slice(offset, offset + 3)) {
    const button = document.createElement("button");
    button.type = "button";
    button.innerHTML = `${icon(glyph)}<span>${question}</span>${icon("next")}`;
    button.addEventListener("click", () => ask(question));
    suggestions.append(button);
  }
}

function chatting(active) {
  panel.classList.toggle("xy-chatting", active);
  find(".xy-start").hidden = active;
  log.hidden = again.hidden = !active;
}

function bubble(kind, text) {
  const node = document.createElement("div");
  node.className = "xy-" + kind;
  node.textContent = text;
  log.append(node);
  log.scrollTop = log.scrollHeight;
  return node;
}

function syncInput() {
  submit.disabled = pending || !input.value.trim();
  again.hidden = log.hidden || pending;
  stop.hidden = !pending;
  if (faces.naturalWidth && (input.value.trim() || pending)) panel.dataset.face = "thinking";
  else if (faces.naturalWidth && log.childElementCount) panel.dataset.face = "smile";
  else delete panel.dataset.face;
}

function renderText(node, text) {
  // Only fenced code has special formatting. Neither user nor model text becomes HTML.
  for (const [index, part] of text.split(/\x60{3}/).entries()) {
    if (index % 2 === 0) {
      node.append(document.createTextNode(part.trim()));
      continue;
    }
    const pre = document.createElement("pre");
    const code = document.createElement("code");
    code.textContent = part.replace(/^[\w#+.-]*\r?\n/, "").trimEnd();
    pre.append(code);
    node.append(pre);
  }
}

const providerNames = { qwen: "Qwen", deepseek: "DeepSeek" };
const errors = {
  daily: "今日调用额度已用完", sensitive: "检测到敏感信息，未发给模型",
  locked: "模型配置暂不可用",
  auth: "验证未通过", busy: "请求繁忙",
  timeout: "请求超时", unavailable: "服务暂不可用",
};
let statusRevision = 0;

function renderStatus(status) {
  statusRevision++;
  const note = find(".xy-note span");
  if (offlineOnly) return;
  privacy.hidden = !status.online;
  if (status.reason === "daily") {
    note.textContent = "今日额度已用完 · 北京时间零点重置";
  } else if (status.locked) {
    note.textContent = "模型配置暂不可用 · 离线模式";
  } else if (status.online) {
    const names = status.providers?.map(name => providerNames[name]).join(" / ") || "AI 问答";
    note.textContent = names + " · 发送问题和近三轮对话，请勿填隐私";
  } else {
    note.textContent = status.exhausted?.length
      ? "额度用完，暂时离线 · 重试会发送问题和近三轮对话"
      : "离线模式 · 仅使用站内资料和本地示例";
  }
}

function renderAnswer(node, result) {
  const provider = providerNames[result.route];
  const caption = document.createElement("span");
  caption.className = "xy-source";
  const labels = [];
  if (result.exhausted?.length > 1) {
    labels.push("两个模型的额度都已用完");
  } else if (result.exhausted?.length) {
    labels.push(providerNames[result.exhausted[0]] + " 额度已用完");
  }
  if (result.source === "fallback" && result.reason !== "quota") {
    labels.push(errors[result.reason] || errors.unavailable);
  }
  labels.push(result.source === "model" ? provider + " 回答" : "离线回答");
  caption.textContent = labels.join(" · ");
  node.replaceChildren(caption);
  renderText(node, result.text);
  if (result.link) {
    const link = document.createElement("a");
    link.href = result.link.href;
    link.className = "xy-link";
    link.textContent = result.link.label;
    link.insertAdjacentHTML("beforeend", icon("arrow"));
    link.addEventListener("click", () => panel.close());
    node.append(link);
  }
}

async function ask(text) {
  if (!text || pending) return;
  pending = true;
  input.value = "";
  syncInput();
  chatting(true);
  if (document.activeElement !== input) log.focus({ preventScroll: true });
  bubble("message", text);
  const reply = bubble("answer", "小由正在思考…");
  const controller = new AbortController();
  reply.setAttribute("aria-busy", "true");
  activeRequest = controller;
  again.hidden = true;
  const timeout = setTimeout(() => controller.abort("timeout"), 90000);
  let result;
  let visible = "";
  let follow = true;
  const onScroll = () => { follow = log.scrollHeight - log.scrollTop - log.clientHeight < 36; };
  log.addEventListener("scroll", onScroll);
  const content = document.createElement("div");
  content.className = "xy-stream";
  const writer = typewriter(value => {
    visible = value;
    content.replaceChildren();
    renderText(content, value);
    if (follow) log.scrollTop = log.scrollHeight;
  }, controller.signal, () => reduceMotion.matches || document.hidden);
  try {
    const response = await fetch("/api/guide/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ question: text, history: conversation, offline: offlineOnly }),
      signal: controller.signal,
    });
    if (response.status === 401) {
      reply.textContent = "登录已过期，请重新登录后提问。";
      return;
    }
    if (!response.ok) throw new Error();
    if (response.headers.get("content-type")?.includes("text/event-stream")) {
      for await (const { kind, data } of guideEvents(response.body)) {
        if (kind === "start") {
          result = data;
          if ("online" in data) renderStatus(data);
          renderAnswer(reply, { ...data, text: "", link: null });
          reply.append(content);
        } else if (kind === "delta") {
          writer.append(data.text);
        } else if (kind === "interrupted") {
          await writer.done();
          throw new Error("interrupted");
        }
      }
      clearTimeout(timeout);
      result.text = await writer.done();
      if (controller.signal.aborted) throw new Error("stopped");
    } else {
      result = await response.json();
      if ("online" in result) renderStatus(result);
    }
    renderAnswer(reply, result);
    if (result.source === "model" || offlineOnly) {
      conversation.push({ question: text, answer: Array.from(result.text).slice(0, 1200).join("") });
    }
    if (conversation.length > 3) conversation.shift();
  } catch {
    const stopped = controller.signal.reason === "stop";
    controller.abort();
    const note = stopped ? "已停止生成" : "回答中断，请重试";
    if (visible && result) {
      renderAnswer(reply, { ...result, text: visible, link: null });
      reply.querySelector(".xy-source").textContent += " · " + note;
    } else {
      reply.textContent = note;
    }
    if (!input.value) input.value = text;
  } finally {
    clearTimeout(timeout);
    activeRequest = null;
    reply.removeAttribute("aria-busy");
    log.removeEventListener("scroll", onScroll);
    pending = false;
    syncInput();
    if (follow) log.scrollTop = log.scrollHeight;
  }
}

async function loadStatus() {
  // A chat reply may have already updated the quota while this request was in flight.
  const revision = ++statusRevision;
  try {
    const response = await fetch("/api/guide/status");
    if (!response.ok) throw new Error();
    const status = await response.json();
    if (revision === statusRevision) renderStatus(status);
  } catch {
    if (revision === statusRevision) find(".xy-note span").textContent = "小由 · 暂时无法确认服务状态";
  }
}

find(".xy-switch").addEventListener("click", () => {
  offset = (offset + 3) % topics.length;
  renderSuggestions();
});
stop.addEventListener("click", () => activeRequest?.abort("stop"));
again.addEventListener("click", () => {
  conversation.length = 0;
  log.replaceChildren();
  input.value = "";
  syncInput();
  chatting(false);
  suggestions.firstElementChild.focus({ preventScroll: true });
});
find("form").addEventListener("submit", (event) => {
  event.preventDefault();
  ask(input.value.trim());
});
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    input.form.requestSubmit();
  }
});
input.addEventListener("input", syncInput);
function openGuide() {
  if (panel.open) return;
  if (!faces.hasAttribute("src")) {
    faces.addEventListener("load", syncInput, { once: true });
    faces.src = "assets/xiaoyou-poses.webp";
  }
  panel.showModal();
  loadStatus();
  launch.setAttribute("aria-expanded", "true");
  log.scrollTop = log.scrollHeight;
}
launch.addEventListener("click", event => {
  if (event.shiftKey && !document.querySelector(".red-culture-hero")) {
    guide.classList.toggle("xy-sky");
    import("./reconstruct.js").then(({ reconstruct }) => reconstruct(launch, "avatar"));
    return;
  }
  openGuide();
});
find(".xy-dismiss").addEventListener("click", () => panel.close());
panel.addEventListener("click", event => {
  if (event.target !== panel) return;
  const rect = panel.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) panel.close();
});
panel.addEventListener("close", () => {
  activeRequest?.abort("stop");
  launch.setAttribute("aria-expanded", "false");
  if (document.activeElement === document.body || panel.contains(document.activeElement)) {
    (launch.inert ? fold : launch).focus({ preventScroll: true });
  }
});
renderSuggestions();
if (location.hash === "#xiaoyou") openGuide();
