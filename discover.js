import { carry, receive, listenForKeys, triple, hold } from "./secret-input.js";

const $ = selector => document.querySelector(selector);
let stage;

function loadStage() {
  if (!stage) {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "/discover.css";
    const ready = new Promise((resolve, reject) => {
      css.onload = resolve;
      css.onerror = reject;
    });
    document.head.append(css);
    stage = Promise.all([import("./discover-panels.js"), ready]).then(([module]) => module)
      .catch(error => { css.remove(); stage = null; throw error; });
  }
  return stage;
}
async function present(name, origin) {
  if ($("dialog[open]")) return;
  try {
    const module = await loadStage();
    if (!document.hidden && !$("dialog[open]")) await module.show(name, origin);
  } catch (error) {
    console.warn("无法载入页面效果", error);
  }
}

function login() {
  carry(null);
  const emblem = $(".login-emblem");
  triple(emblem, () => document.dispatchEvent(new Event("club:shape")));
  hold(emblem, () => document.dispatchEvent(new Event("club:lights")));
  document.addEventListener("club:cube", e => carry(e.detail ? "home" : null));
}

function home() {
  const signature = $("[data-signature]");
  triple(signature, () => present("terminal", signature));
  hold(signature, () => present("credits", signature));
  const dot = $(".signature-dot");
  triple(dot, () => present("sky", dot));
  listenForKeys({
    terminal: () => present("terminal"),
    sky: () => present("sky"),
    snake: () => import("./snake.js").then(({ playSnake }) => playSnake()),
  });
  console.info("%c  < ZYBC />  %c  2019.04.01   ·   2 ** 10",
    "color:#8ce5ff;background:#092443;font:bold 18px monospace", "color:#4887d9");
  if (receive("home")) placeCube();
}

function placeCube() {
  const slide = $('#hero-stage a[href="agi.html"]').closest(".gallery-slide");
  // A separate hit area keeps the original slide and its CTA on their usual routes.
  const marker = document.createElement("a");
  marker.className = "relay";
  marker.href = "agi.html#robot-lab";
  marker.setAttribute("aria-label", "蓝色立方体");
  marker.innerHTML = '<span class="relay-box">' + "<i></i>".repeat(6) + '</span><b></b><b></b><b></b>';
  slide.append(marker);
  slide.dataset.carrying = "";
  const appear = revealCube(marker);
  const watchSlide = new MutationObserver(() => {
    if (!slide.classList.contains("is-current")) return;
    watchSlide.disconnect();
    appear.observe(marker);
  });
  if (slide.classList.contains("is-current")) appear.observe(marker);
  else watchSlide.observe(slide, { attributes: true, attributeFilter: ["class"] });
  marker.addEventListener("click", event => {
    if (!event.defaultPrevented && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
        && slide.classList.contains("is-current")) carry("robot");
  });
  window.addEventListener("pagehide", () => {
    watchSlide.disconnect();
    appear.disconnect();
    delete slide.dataset.carrying;
    marker.remove();
  }, { once:true });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  slide.addEventListener("pointermove", e => {
    if (e.pointerType !== "mouse") return;
    const rect = marker.getBoundingClientRect();
    const dx = e.clientX - rect.x - rect.width / 2;
    const dy = e.clientY - rect.y - rect.height / 2;
    const power = Math.max(0, 1 - Math.hypot(dx, dy) / 176);
    marker.style.translate = (dx * power * .39) + "px " + (dy * power * .39) + "px";
  });
  slide.addEventListener("pointerleave", () => { marker.style.translate = ""; });
}

function revealCube(cube) {
  return new IntersectionObserver((entries, observer) => {
    if (!entries.some(e => e.isIntersecting && e.intersectionRatio >= .9)) return;
    observer.disconnect();
    import("./reconstruct.js").then(({ reconstruct }) => reconstruct(cube, "cube"));
  }, { threshold: .9 });
}

function robot(board) {
  if (!receive("robot") || location.hash !== "#robot-lab") return;
  board.classList.add("relay-board");
  const cube = board.querySelector('[data-robot-cube="blue_cube"]');
  const arrival = revealCube(cube);
  arrival.observe(cube);
  board.addEventListener("club:delivered", () => {
    board.classList.remove("relay-board");
    $(".xy-guide")?.classList.add("xy-carrier");
    arrival.disconnect();
    present("tree", cube);
  }, { once:true });
}

if (document.body.dataset.page === "login") login();
if (document.body.dataset.page === "home") home();
if ($("[data-robot-board]")) robot($("[data-robot-board]"));
if ($("[data-founded]")) triple($("[data-founded]"), () => present("origin", $("[data-founded]")));
if ($(".prize-key")) triple($(".prize-key"), () => present("stars", $(".prize-key")));
for (const mark of document.querySelectorAll("[data-corner]")) {
  const open = () => present(mark.dataset.corner, mark);
  triple(mark, open);
  hold(mark, open);
  mark.hidden = false;
}
