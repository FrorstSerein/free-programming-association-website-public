// Only loaded after an intentional gesture on a corner mark.
export function openCorner(name, origin, frame) {
  const [title, label, mount] = {
    film: ["回忆相机", "INSTANT FILM", film],
    chrono: ["10.24 秒挑战", "TIME TRIAL", chrono],
    cat: ["窗边的小猫", "AFTER HOURS", cat],
  }[name];
  mount(frame(title, label, "disc-corner " + name, origin));
}

// Deal every photo once. The next roll also starts on a different photo.
export function makeRoll(photos, random = Math.random) {
  let roll = [], previous;
  return () => {
    if (!roll.length) {
      roll = [...photos];
      for (let i = roll.length - 1; i > 0; i--) {
        const j = Math.floor(random() * (i + 1));
        [roll[i], roll[j]] = [roll[j], roll[i]];
      }
      const last = roll.length - 1;
      if (last > 0 && roll[last] === previous) [roll[0], roll[last]] = [roll[last], roll[0]];
    }
    previous = roll.pop();
    return previous;
  };
}

function film({ body, ready, signal }) {
  const photos = new Map();
  for (const link of document.querySelectorAll("#activities-detail :is(.archive-media figure a, a.record-photo)")) {
    const img = link.querySelector("img");
    if (!img || link.origin !== location.origin || !link.hasAttribute("href")) continue;
    const caption = link.closest("figure")?.querySelector("figcaption") || link.closest("article")?.querySelector("h3");
    photos.set(link.href, { url: link.href, label: caption?.textContent.trim() || img.alt || "活动留影" });
  }
  const draw = makeRoll([...photos.values()]);
  body.innerHTML = `<div class="film-table">
    <figure class="instant-print">
      <div class="film-shot photo-frame"></div>
      <figcaption aria-live="polite"></figcaption>
    </figure>
    </div>
    <div class="corner-tools">
      <a target="_blank" rel="noopener" hidden>查看原图</a>
      <button type="button">再抽一张</button>
    </div>`;
  const print = body.querySelector("figure");
  const shot = body.querySelector(".film-shot");
  const label = body.querySelector("figcaption");
  const next = body.querySelector("button");
  const original = body.querySelector("a");
  async function develop() {
    const photo = draw();
    if (!photo) {
      label.textContent = "相机里还没有底片。";
      next.hidden = true;
      return;
    }
    next.disabled = true;
    original.hidden = true;
    print.classList.remove("developed");
    const image = new Image();
    image.alt = photo.label;
    image.src = photo.url;
    try {
      await image.decode();
      if (signal.aborted) return;
      shot.replaceChildren(image);
      label.textContent = photo.label;
      original.href = photo.url;
      original.hidden = false;
      await ready;
      if (!signal.aborted) print.classList.add("developed");
    } catch {
      shot.replaceChildren();
      label.textContent = "这张照片暂时无法显示。";
    } finally {
      next.disabled = false;
      next.hidden = photos.size < 2;
    }
  }
  next.onclick = develop;
  develop();
}

const target = 1024;
export function stopwatchResult(ms) {
  const value = Math.round(ms / 10);
  const delta = value - target;
  return {
    time: (value / 100).toFixed(2),
    message: delta === 0 ? "正好 10.24 秒！"
      : (delta < 0 ? "早了 " : "晚了 ") + (Math.abs(delta) / 100).toFixed(2) + " 秒",
  };
}

function chrono({ body, signal }) {
  const marks = Array.from({ length: 60 }, (_, i) =>
    `<path transform="rotate(${i * 6} 120 120)" d="M120 13v${i % 5 ? 4 : 10}" stroke="${i % 5 ? "#497491" : "#f5c57f"}"/>`);
  body.innerHTML = `<div class="clock-face">
    <svg viewBox="0 0 240 240" aria-hidden="true">
      <circle cx="120" cy="120" r="114" stroke="#527191" stroke-opacity=".45" />
      ${marks.join("")}
      <circle cx="120" cy="120" r="89" stroke="#406186" stroke-width="2"/>
      <circle class="clock-arc" cx="120" cy="120" r="89" stroke="currentColor"
        stroke-width="3" stroke-linecap="round" transform="rotate(-90 120 120)" pathLength="1" stroke-dasharray="1"/>
    </svg>
    <div class="clock-readout">
      <small>TARGET &nbsp; 10.24 s</small><b>0.00</b><span>秒</span>
    </div>
    </div>
    <p role="status">在 10.24 秒按停。计时 3 秒后，数字会隐藏。</p>
    <div class="corner-tools"><button type="button">开始计时</button></div>`;
  const clock = body.querySelector(".clock-readout b");
  const arc = body.querySelector(".clock-arc");
  const message = body.querySelector("p");
  const button = body.querySelector("button");
  let start = null, raf;
  function display(value, progress) {
    clock.textContent = value;
    arc.style.strokeDashoffset = 1 - Math.min(1, progress);
  }
  function tick() {
    const ms = performance.now() - start;
    if (ms >= 3000) {
      display("?.??", 0);
      message.textContent = "凭感觉，按下停止。";
      return;
    }
    display((ms / 1000).toFixed(2), ms / (target * 10));
    raf = requestAnimationFrame(tick);
  }
  function stop() {
    cancelAnimationFrame(raf);
    start = null;
    button.textContent = "再试一次";
  }
  button.onclick = () => {
    if (start === null) {
      start = performance.now();
      message.textContent = "目标 10.24 秒";
      button.textContent = "停止计时";
      tick();
    } else {
      const result = stopwatchResult(performance.now() - start);
      stop();
      display(result.time, 1);
      message.textContent = result.message;
    }
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && start !== null) {
      stop();
      display("0.00", 0);
      message.textContent = "计时已中断，可以重新开始。";
    }
  }, { signal });
  signal.addEventListener("abort", () => cancelAnimationFrame(raf), { once: true });
  display("0.00", 0);
}

function skyline() {
  // The scene is drawn once. Only the cat and the little lights move.
  const shapes = [];
  for (let i = 0; i < 36; i++) {
    const x = i * 83 % 514, y = 16 + i * 61 % 112;
    shapes.push(`<circle cx="${x}" cy="${y}" r="${i % 4 ? .9 : 1.5}" fill="#e3eaff"/>`);
  }
  for (let i = 0; i < 16; i++) {
    const x = i * 34, y = 127 + (i * 53 % 67);
    shapes.push(`<path d="M${x} 246V${y}h35V246" fill="${i % 2 ? "#3b4780" : "#323c72"}"/>`);
    for (let j = 0; j < 12; j++) {
      if ((i * 19 + j * 9) % 13 < 6) continue;
      shapes.push(`<rect x="${x + 5 + j%3 * 9}" y="${y + 7 + Math.floor(j/3) * 11}"
        width="5" height="6" rx="1" fill="${j%3 ? "#ffbe96" : "#99bee4"}"/>`);
    }
  }
  return shapes.join("");
}

function cat({ body }) {
  body.innerHTML = `<button type="button" class="cat-window" aria-label="摸摸窗边的小猫" aria-pressed="false">
    <svg viewBox="0 0 520 308" aria-hidden="true">
      <defs>
        <linearGradient id="dusk" x2="0" y2="1">
          <stop stop-color="#0c1948"/><stop offset=".52" stop-color="#4055a4"/>
          <stop offset=".83" stop-color="#c282af"/><stop offset="1" stop-color="#ffc394"/>
        </linearGradient>
        <linearGradient id="fur" x2=".2" y2="1">
          <stop stop-color="#ffcd76"/><stop offset=".5" stop-color="#f7a655"/><stop offset="1" stop-color="#d66b38"/>
        </linearGradient>
        <radialGradient id="lamplight">
          <stop stop-color="#ffcf74" stop-opacity=".64"/><stop offset="1" stop-color="#ffca69" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="desk" x2="0" y2="1">
          <stop stop-color="#b87675"/><stop offset="1" stop-color="#754967"/>
        </linearGradient>
        <g id="bulb"><circle r="22" fill="url(#lamplight)"/><circle r="4.3" fill="#ffe6a0"/><circle r="2.7" fill="#fff8d9"/></g>
        <path id="spark" d="M0-7Q1 0 5 0Q0 0 0 7Q-1 0-5 0Q0 0 0-7" fill="#fff8e4"/>
      </defs>
      <path fill="url(#dusk)" d="M0 0H520V250H0Z"/>
      <circle cx="384" cy="77" r="81" fill="url(#lamplight)" opacity=".45"/>
      <path d="M392 51a24 24 0 1 0 17 32A23 23 0 0 1 392 51" fill="#fff3c7"/>
      <path fill="#6462a3" d="M0 129Q80 94 136 148Q191 172 293 137T520 135V217H0Z"/>
      ${skyline()}
      <g class="cat-sparkles"><use href="#spark" x="120" y="83"/><use href="#spark" x="302" y="97"/><use href="#spark" x="432" y="112"/></g>
      <path d="M0 191l23-13 22 10 36-9 27 11 30-9 37 12 82-17 87 18 54-23 17 8 52-9 53 18v60H0Z" fill="#192c55"/>
      <path d="M22 0V245M146 0V245M473 0V245" stroke="#172249" stroke-width="12"/>
      <path d="M29 0V243M153 0V243M480 0V243" stroke="#5a6191" stroke-width="3"/>
      <path d="M0 0Q91 70 187 15Q249 48 338 0M338 0Q450 57 526-6" stroke="#181a43" stroke-width="3" fill="none"/>
      <use href="#bulb" x="40" y="25"/><use href="#bulb" x="94" y="39"/><use href="#bulb" x="151" y="33"/>
      <use href="#bulb" x="201" y="22"/><use href="#bulb" x="263" y="29"/><use href="#bulb" x="312" y="14"/>
      <use href="#bulb" x="397" y="22"/><use href="#bulb" x="456" y="26"/><use href="#bulb" x="496" y="13"/>
      <path d="M0 233H520V308H0Z" fill="#34294c"/>
      <path d="M0 235H520V289H0Z" fill="url(#desk)"/>
      <path d="M0 237H520M0 289H520" stroke="#eba37b" stroke-width="3"/>
      <ellipse cx="260" cy="253" rx="226" ry="17" fill="#352449" opacity=".55"/>
      <g stroke="#312344" stroke-width="3" stroke-linejoin="round">
        <path d="M26 228h98q7 0 7 12t-7 12H26Z" fill="#5b77be"/>
        <path d="M29 232h88v16H29" fill="#ffdca7"/>
        <path d="M35 205h88v23H35q-12-11 0-23Z" fill="#cc655d"/>
        <path d="M115 209H38v15h77" fill="#f4c194"/>
        <path d="M79 165q-12-33-43-27 13 24 43 27m-4-6q-27-45 1-51 18 20-1 51m0 1q7-40 39-39-5 28-39 39" fill="#57b8ac"/>
        <path d="M48 163h56l-8 40H57Z" fill="#d8875a"/><path d="M46 161h60v10H46Z" fill="#ffbb71"/>
        <path d="M464 209q34-6 18 21l-23 8" stroke="#352447" stroke-width="12" fill="none"/>
        <path d="M464 209q34-6 18 21l-23 8" stroke="#99cace" stroke-width="6" fill="none"/>
        <path d="M410 201h58v34q0 18-16 18h-26q-16 0-16-18Z" fill="#8ecad0"/>
        <ellipse cx="439" cy="201" rx="29" ry="6" fill="#694557" stroke="#d9f1ed"/>
        <path d="M430 227h20M440 217v20" stroke="#fffcdb" stroke-width="6"/>
      </g>
      <g fill="none" stroke="#e8faff" opacity=".55" stroke-width="3" stroke-linecap="round" class="cat-steam">
        <path d="M434 186q-7-10 0-18t0-17m13 34q-5-7 0-12t0-10"/>
      </g>
      <g stroke="#402442" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round">
        <g class="cat-tail" fill="none">
          <path d="M325 230Q401 236 373 161" stroke-width="30"/>
          <path d="M325 230Q401 236 373 161" stroke="#e98a41" stroke-width="23"/>
          <path d="M374 167l-2-7" stroke="#ffebbd" stroke-width="23"/>
          <path d="M370 188l18-2m-17 17 16 4" stroke="#b85534" stroke-width="7"/>
        </g>
        <path fill="url(#fur)" d="M217 241Q196 157 289 154Q360 151 360 214Q360 248 325 249H230Z"/>
        <path fill="#ffdfab" stroke="none" d="M221 233Q289 207 332 243L245 247Z"/>
        <path d="M271 158q8 31 17 33l-2-35m13 0q4 23 13 27l1-24m9 5q0 14 11 20l1-13" stroke="none" fill="#d27136"/>
        <path d="M319 210q-13 5-13 25h-13q-22 0-19 14h52" fill="#ffce88"/>
        <path d="M174 240q-8-26 38-25l42 10v21h-80Z" fill="url(#fur)"/>
        <g class="cat-head">
          <path fill="url(#fur)" d="M166 173L163 124Q164 115 175 122L203 142Q219 138 235 142L267 121Q275 117 274 127L269 175Q295 231 218 232Q143 232 166 173Z"/>
          <path d="M174 163l-2-29 21 16m52 0 20-16-4 29" fill="#ee8e80" stroke="none"/>
          <path d="M202 144l9 14-2-15 10 21 5-21 5 14 6-14" fill="#bf5b38" stroke="none"/>
          <path d="M169 211Q173 179 216 193Q259 179 266 211Q256 230 217 230Q182 230 169 211" fill="#fff0cb" stroke="none"/>
          <g class="cat-asleep" fill="none"><path d="M184 182q8 8 16 0m33 0q8 8 16 0"/></g>
          <g class="cat-awake" stroke="none">
            <g fill="#32213a"><ellipse cx="193" cy="180" rx="7" ry="10"/><ellipse cx="241" cy="180" rx="7" ry="10"/></g>
            <g fill="white"><circle cx="195" cy="177" r="2.8"/><circle cx="243" cy="177" r="2.8"/></g>
          </g>
          <path d="M212 194h10l-5 4Z" fill="#c36260" stroke-width="2"/>
          <path d="M217 198q-7 9-12 2m12-2q7 9 12 2m-49-4-24-4m24 11-23 5m96-12 25-4m-25 11 23 5" stroke-width="2" fill="none"/>
        </g>
        <path d="M164 251q-8-13 12-16 21-1 23 15-13 9-35 1Zm68 1q-4-15 14-17 22-2 23 15-20 9-37 2Z" fill="#fff0c9"/>
        <path d="M173 251v-5m8 7v-6m61 6v-7m9 7v-6" stroke-width="2"/>
      </g>
      <g class="cat-asleep" stroke="#c1e6ff" stroke-width="3" fill="none" stroke-linecap="round">
        <path d="M276 119h9l-9 10h9m3-29h13l-13 13h13"/>
      </g>
      <path class="cat-awake cat-heart" d="M297 125C257 100 289 83 297 99C310 80 336 102 297 125" fill="#ff8596" stroke="#ffdcbe" stroke-width="2"/>
    </svg>
    <span aria-live="polite">小猫睡着了，轻轻摸一下。</span>
  </button>`;
  const windowButton = body.querySelector("button");
  windowButton.onclick = () => {
    const awake = windowButton.getAttribute("aria-pressed") !== "true";
    windowButton.setAttribute("aria-pressed", String(awake));
    windowButton.querySelector("span").textContent = awake ? "呼噜，呼噜……" : "小猫又睡着了。";
  };
}
