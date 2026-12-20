import { reconstruct } from "./reconstruct.js";
import { preventEnterRepeat } from "./secret-input.js";

const noMotion = matchMedia("(prefers-reduced-motion: reduce)");
let greeting;

function button(label, handler, parent) {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.addEventListener("click", handler);
  parent.append(element);
  return element;
}

async function sky(origin) {
  const { body, signal } = frame("星海", "ZYBC   /   2019.04.01", "disc-sky", origin);
  body.innerHTML = '<button type="button" aria-label="切换星图" class="sky-surface"><canvas aria-hidden="true"></canvas></button>' +
    '<div class="sky-caption">自由探索，编程筑梦</div>';
  const { nightSky } = await import("./night-sky.js");
  if (!signal.aborted) nightSky(body.querySelector("canvas"), signal);
}

function frame(title, caption, kind, origin) {
  greeting?.();
  const dialog = document.createElement("dialog");
  dialog.className = "discovery " + kind;
  dialog.setAttribute("aria-label", title);
  dialog.innerHTML = `<header><div class="disc-light"></div><strong>${title}</strong><small>${caption}</small>
    <button type="button" aria-label="关闭" class="disc-close" autofocus>×</button></header>
    <div class="disc-main"></div>`;
  document.body.append(dialog);
  const close = () => dialog.close();
  // The trigger key can still be down when autofocus moves to the close button.
  const closeButton = dialog.querySelector(".disc-close");
  closeButton.addEventListener("keydown", preventEnterRepeat);
  closeButton.onclick = close;
  dialog.addEventListener("click", e => {
    if (e.target === dialog && !dialog.matches(":hover")) close();
  });
  const lifecycle = new AbortController();
  const { signal } = lifecycle;
  window.addEventListener("pagehide", close, { signal });
  dialog.addEventListener("close", () => {
    lifecycle.abort();
    dialog.remove();
    if (origin?.matches("button") && origin.isConnected) origin.focus({ preventScroll: true });
  }, { once: true });
  dialog.showModal();
  // Measure after the caller has populated the dialog, before its first paint.
  const ready = Promise.resolve().then(() => reconstruct(dialog, kind.split(" ").at(-1), signal))
    .catch(error => console.warn("无法播放转场", error));
  return { dialog, body: dialog.querySelector(".disc-main"), close, signal, ready };
}

const logotype = [
  "███████ ██   ██ ██████   ██████",
  "   ███   ██ ██  ██   ██ ██     ",
  "  ███     ███   ██████  ██     ",
  " ███      ███   ██   ██ ██     ",
  "███████   ███   ██████   ██████",
].join("\n");

// One writer for startup, commands and replies. Clearing also invalidates pending rows.
function terminalOutput(screen, ready, signal) {
  let tail = ready;
  let generation = 0;
  let waiting = 0;
  let stop;
  function clear() {
    generation++;
    stop?.();
    waiting = 0;
    tail = ready;
    screen.replaceChildren();
  }
  signal.addEventListener("abort", clear, { once: true });

  function enqueue(action) {
    const own = generation;
    waiting++;
    tail = tail.then(async () => {
      if (own !== generation || signal.aborted) return;
      waiting--;
      await action();
    }).catch(error => console.warn("终端输出中断", error));
  }

  function line(value, type = "", href = "") {
    enqueue(() => new Promise(resolve => {
      const row = document.createElement("div");
      row.className = type;
      row.setAttribute("aria-busy", "true");
      const target = href ? row.appendChild(document.createElement("a")) : row;
      const output = target.appendChild(document.createTextNode(""));
      target.classList.add("disc-writing");
      screen.append(row);
      if (screen.childElementCount > 75) screen.firstElementChild.remove();

      const chars = Array.from(value);
      const pace = type === "disc-ascii" ? 2.6 : type === "disc-boot" ? 7 : type === "disc-entered" ? 9 : 20;
      let next = 0, due = performance.now(), frame;
      stop = () => { cancelAnimationFrame(frame); stop = null; resolve(); };
      function step(now) {
        const begin = next;
        const rate = pace / (waiting > 5 ? 2 : 1);
        while (next < chars.length && due <= now) {
          const char = chars[next++];
          due += rate * (/[。！？\n]/.test(char) ? 4 : char.charCodeAt(0) < 128 ? .7 : 1);
        }
        if (next > begin) {
          output.appendData(chars.slice(begin, next).join(""));
          screen.scrollTop = screen.scrollHeight;
        }
        if (next < chars.length) {
          frame = requestAnimationFrame(step);
        } else {
          target.classList.remove("disc-writing");
          if (href) target.href = href;
          row.setAttribute("aria-busy", "false");
          stop();
        }
      }
      frame = requestAnimationFrame(step);
    }));
  }
  return { line, clear, enqueue };
}

const intro = [
  "自由编程协会成立于 2019 年 4 月 1 日，隶属示例高校计算机学院。",
  "成员通过晚自习、算法周赛和假期集训练习解题，在技术分享和项目展示中交流经验。",
  "协会累计培养约 300 名成员，在学科竞赛中获得国家级奖项 14 项、省级奖项 140 项。",
].join("\n");

function terminal(origin) {
  const { body, dialog, close, signal, ready } = frame("终端", "ZYBC  /  LOCAL", "disc-terminal", origin);

  body.innerHTML = `<div class="disc-screen" tabindex="0" role="log" aria-label="终端记录" aria-live="polite"></div>
    <form autocomplete="off"><label for="disc-cmd">zybc<span> ~ </span>❯</label>
      <input id="disc-cmd" aria-label="输入预设指令" maxlength="48" spellcheck="false" autocapitalize="off" enterkeyhint="go">
      <button type="submit" aria-label="执行指令">↵</button></form>
    <div class="disc-keys" aria-label="预设指令"></div>`;
  const screen = body.querySelector(".disc-screen");
  const input = body.querySelector("input");
  const keys = body.querySelector(".disc-keys");
  const history = [];
  let cursor = 0;
  const { line, clear, enqueue } = terminalOutput(screen, ready, signal);

  const entries = {
    help: () => line("about   协会简介    history  时间线\nlogo    字符画      clear    清屏\nexit    离开终端"),
    about: () => line(intro),
    history: () => line("2019.04.01    自由编程协会成立\n2024          五周年合影\n今天          你发现了这个终端。"),
    logo: () => line(logotype, "disc-ascii"),
    matrix: () => enqueue(async () => {
      const { rain } = await import("./discover-art.js");
      if (!signal.aborted) rain(dialog, signal);
    }),
    lost: () => line("打开贪吃蛇 →", "disc-play", "/404.html#0x194"),
    snake: () => enqueue(startGame),
  };
  async function startGame() {
    const { playSnake } = await import("./snake.js");
    if (!signal.aborted) await playSnake();
  }
  screen.addEventListener("click", e => {
    if (!e.target.closest(".disc-play a[href]") || e.ctrlKey || e.shiftKey || e.metaKey || e.altKey) return;
    e.preventDefault();
    startGame();
  });
  function run(raw) {
    const cmd = raw.trim().toLowerCase();
    input.value = "";
    if (!cmd) return;
    history.push(cmd);
    if (history.length > 35) history.shift();
    cursor = history.length;
    greeting?.();
    if (cmd === "clear") return clear();
    if (cmd === "exit") return close();
    line("❯ " + cmd, "disc-entered");
    const date = cmd.slice(0, 2) + "-" + cmd.slice(2);
    const moods = { sleep: "xy-sleep", night: "xy-night", birthday: "xy-birthday", dizzy: "xy-dizzy", sky: "xy-sky" };
    if (Object.hasOwn(occasions, date)) enqueue(() => celebrate(date, dialog, signal));
    else if (Object.hasOwn(moods, cmd) || cmd === "orbit") {
      enqueue(() => {
        dialog.addEventListener("close", () => {
          if (cmd === "orbit") return show("sky");
          const guide = document.querySelector(".xy-guide");
          if (!guide) return;
          guide.classList.toggle(moods[cmd]);
          reconstruct(guide.querySelector(".xy-launch"), "avatar");
        }, { once: true });
        close();
      });
    } else if (Object.hasOwn(entries, cmd)) entries[cmd]();
    else line("没有这条指令。输入 help 查看可用指令。");
  }
  body.querySelector("form").onsubmit = e => { e.preventDefault(); run(input.value); };
  input.onkeydown = e => {
    if (e.isComposing || !["ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    cursor = Math.max(0, Math.min(history.length, cursor + (e.key === "ArrowUp" ? -1 : 1)));
    input.value = history[cursor] || "";
  };
  for (const name of ["help", "about", "history", "logo", "clear", "exit"]) button(name, () => run(name), keys);
  entries.logo();
  line("$ ./start_association", "disc-entered");
  line("[ OK ]  Loading creativity…\n[ OK ]  Compiling dreams…\n[ OK ]  Connecting programmers…\n[ OK ]  Initializing freedom…", "disc-boot");
  line("Hello, World!   /   自由探索，编程筑梦。", "disc-hello");
  line("输入 help 查看指令，或点选下方按键。");
  if (matchMedia("(pointer:fine)").matches) input.focus();
}

function originStory(origin) {
  const { body } = frame("回到 2019", "ZYBC  /  ARCHIVE 01", "disc-origin", origin);

  body.innerHTML = `<div class="disc-machine">
      <div class="disc-crt">
        <small>ZYBC BIOS 1.0 <span>04 · 01 · 2019</span></small>
        <div class="disc-bootline">MEMORY CHECK … OK<br>LOADING MAIN.CPP<span>_</span></div>
        <pre><span>#include</span> &lt;iostream&gt;

<span>int</span> main() {
  std::cout &lt;&lt; "Hello, World!";
  <span>return</span> 0;
}</pre>
        <p>2019 年，协会的故事从这里开始。<br><b>下一行，等你来写。</b></p>
      </div>
      <div class="disc-vents"><span>ZYBC &nbsp; // &nbsp; 01</span><i></i></div>
    </div>
    <div class="disc-memory">
      <figure><img src="/assets/association-group.webp" alt="协会五周年合影"><figcaption>05 &nbsp; / &nbsp; 五周年合影</figcaption></figure>
      <figure><img src="/assets/gallery-computer-lab.webp" alt="协会机房训练"><figcaption>LAB &nbsp; / &nbsp; 机房训练</figcaption></figure>
    </div>`;
}

function credits(origin) {
  const { body, signal, ready } = frame("幕后名单", "ZYBC  /  CREDITS", "disc-credits", origin);

  body.innerHTML = `<div class="disc-credit-bg"></div><div class="disc-reel" tabindex="0" aria-label="制作人员名单">
    <div class="disc-film">
    <img width="72" height="72" alt="" src="/assets/association-logo-144.png">
    <h2>自由编程协会</h2><small>FREE PROGRAMMING ASSOCIATION<br>EST. 2019</small>
    <h3>特别鸣谢</h3><p>历届协会成员<br>历届协会负责人<br>指导老师<br>网站开发与维护人员</p>
    <p class="disc-thanks"></p>
    <h3>致每一位探索者</h3>
    <p>感谢每一位为协会贡献代码的人。<br>感谢此刻，读到这里的你。</p>
    <small>&lt;!-- The story continues... --&gt;</small>
    </div></div><div class="disc-controls"></div>`;
  body.querySelector(".disc-thanks").textContent =
    document.querySelector(".member-acknowledgement")?.textContent || "";
  const reel = body.querySelector(".disc-reel");
  const controls = body.querySelector(".disc-controls");
  if (noMotion.matches) return;
  let playing = false, last = 0, position = 0, raf;
  const toggle = button("暂停滚动", () => play(!playing), controls);
  function tick(time) {
    if (last) position += Math.min(66, time - last) * .042;
    reel.scrollTop = position;
    last = time;
    if (reel.scrollTop + reel.clientHeight >= reel.scrollHeight - 1) play(false);
    else raf = requestAnimationFrame(tick);
  }
  function play(on) {
    playing = on;
    cancelAnimationFrame(raf);
    toggle.textContent = on ? "暂停滚动" : "继续滚动";
    if (!on) return;
    if (reel.scrollTop + reel.clientHeight >= reel.scrollHeight - 1) reel.scrollTop = 0;
    position = reel.scrollTop;
    last = 0;
    raf = requestAnimationFrame(tick);
  }
  signal.addEventListener("abort", () => cancelAnimationFrame(raf));
  for (const event of ["pointerdown", "wheel", "keydown"]) reel.addEventListener(event, () => play(false));
  ready.then(() => { if (!signal.aborted) play(true); });
}

async function scene(name, origin) {
  const tree = name === "tree";
  const { body, dialog, signal } = frame(tree ? "生生不息" : "星光成炬",
    tree ? "ZYBC  /  2019.04.01" : "ZYBC  /  HONORS", "disc-vision " + name, origin);
  body.innerHTML = `<canvas aria-hidden="true"></canvas>
    <div class="disc-vision-copy"><small>${tree ? "04 · 01 · 2019" : "荣誉成果"}</small>
    <h2>${tree ? "Hello, World!" : "每一颗星，都有来处"}</h2>
    <p>${tree ? "自由探索，编程筑梦。" : "献给每一个认真写下答案的人。"}</p></div>
    <div class="disc-controls"></div>`;
  if (!tree) {
    const medal = document.createElement("img");
    medal.src = "/assets/association-logo-144.png";
    medal.alt = "自由编程协会";
    medal.className = "disc-medal";
    body.prepend(medal);
  }
  const { journey } = await import("./discover-art.js");
  if (signal.aborted) return;

  const replay = journey(body.querySelector("canvas"), tree, signal, origin);
  button("重播", replay, body.querySelector(".disc-controls"));
  dialog.classList.add("is-playing");
}

const occasions = {
  "01-01": ["新年快乐", "愿新一年的每一次尝试，都有回响。"],
  "04-01": ["协会生日", "一起写下新一年的代码。"],
  "05-04": ["五四青年节", "把好奇写进代码，把想法变成作品。"],
  "10-24": ["程序员节", "第 1024 次编译，成功。"],
  "12-25": ["冬日之树", "有一棵树，今晚点亮了所有分支。"],
  "12-31": ["岁末回望", "这一年，和大家一起写过的故事。"],
};

function celebrate(day, container, signal) {
  greeting?.();
  const banner = document.createElement("aside");
  banner.className = "disc-occasion";
  banner.dataset.day = day;
  const [title, sub] = occasions[day];
  const year = new Date(Date.now() + 8 * 3600000).getUTCFullYear();
  banner.innerHTML = `<canvas aria-hidden="true"></canvas><div><small>${day.replace("-"," / ")}　ZYBC</small>
    <h3>${day === "04-01" ? "协会成立 " + (year - 2019) + " 周年" : title}</h3>
    <p>${sub}</p></div>`;
  if (day === "12-31") {
    banner.querySelector("p").innerHTML = '<a href="/activities.html">回看活动 ↗</a>　<a href="/honors.html">年度荣誉 ↗</a>';
  }
  const lifecycle = new AbortController();
  function end() {
    lifecycle.abort();
    clearTimeout(timer);
    banner.remove();
    greeting = null;
  }
  greeting = end;
  button("×", end, banner).setAttribute("aria-label", "关闭节日动画");
  container.append(banner);
  reconstruct(banner, "occasion", lifecycle.signal);
  const timer = setTimeout(end, 8000);
  signal.addEventListener("abort", end, { once: true, signal: lifecycle.signal });
  container.addEventListener("cancel", e => { e.preventDefault(); end(); }, { signal: lifecycle.signal });
  import("./discover-art.js").then(({ festivity }) => {
    if (!lifecycle.signal.aborted && !signal?.aborted) festivity(banner.querySelector("canvas"), day, lifecycle.signal);
  });
}

export function show(name, origin) {
  if (origin?.hasAttribute("data-corner")) {
    return import("./corner-scenes.js").then(({ openCorner }) => {
      if (origin.isConnected && !document.hidden && !document.querySelector("dialog[open]")) {
        openCorner(name, origin, frame);
      }
    });
  }
  if (name === "tree" || name === "stars") return scene(name, origin);
  if (name === "sky") return sky(origin);
  return { origin: originStory, credits, terminal }[name](origin);
}
