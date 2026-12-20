import { api } from "./api-client.js";

const endpoint = "/api/training/award";
const motion = matchMedia("(prefers-reduced-motion: reduce)");
let pending = false;
let active = false;

function available() {
  return !document.hidden && document.hasFocus() && !document.querySelector("dialog[open], .menu-open");
}

// Sample the actual Chinese glyphs so the moving dots form the award itself.
function particles(canvas, title) {
  const scale = Math.min(2, devicePixelRatio || 1);
  const w = 400, h = 120;
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.scale(scale, scale);
  const mask = document.createElement("canvas");
  mask.width = w;
  mask.height = h;
  const ink = mask.getContext("2d");
  if (!ink) return null;
  ink.textAlign = "center";
  ink.textBaseline = "middle";
  ink.font = "600 17px 'Microsoft YaHei UI', sans-serif";
  ink.fillText("已达成成就：", 200, 27);
  ink.font = "bold 32px 'Microsoft YaHei UI', sans-serif";
  ink.fillText("“" + title + "”", 200, 62);
  const alpha = ink.getImageData(0, 0, w, h).data;
  const dots = [];
  for (let y = 9; y < 84; y++) {
    for (let x = 24; x < w-24; x++) {
      if (alpha[4 * (w*y + x) + 3] < 84) continue;
      const angle = Math.random()*Math.PI*2;
      dots.push({x,y,angle, spread: 35 + Math.random()*174, delay: Math.random()*.24,
        color: y < 42 ? "#b5eaff" : Math.random() < .3 ? "#fff6cc" : "#ffda74"});
    }
  }
  return t => {
    ctx.clearRect(0,0,w,h);
    ctx.globalCompositeOperation = "lighter";
    for (const dot of dots) {
      const r = Math.pow(1 - Math.max(0, Math.min(1, (t-dot.delay)/.76)), 2.6);
      const theta = dot.angle + 2.5*r;
      const size = 1 + r*.85;
      ctx.globalAlpha = 1 - r*.7;
      ctx.fillStyle = dot.color;
      ctx.fillRect(dot.x + r*dot.spread*Math.cos(theta), dot.y + r*dot.spread*.4*Math.sin(theta), size, size);
    }
  };
}

// Keep the outer streams alive after the lettering settles. Only this small layer
// is redrawn, and it shares the lifetime and focus checks of the notification.
function stardust(canvas) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  const scale = Math.min(1.5, devicePixelRatio || 1);
  const w = 600, h = 168;
  canvas.width = w * scale;
  canvas.height = h * scale;
  ctx.scale(scale, scale);
  const palette = ["#66caff", "#c0f6ff", "#ffcb63", "#ffecbd"];
  const lights = palette.map(color => {
    const sprite = document.createElement("canvas");
    sprite.width = sprite.height = 40;
    const pen = sprite.getContext("2d");
    const glow = pen.createRadialGradient(20,20,0,20,20,20);
    glow.addColorStop(0, "#fff");
    glow.addColorStop(.12, color);
    glow.addColorStop(.34, color + "69");
    glow.addColorStop(1, color + "00");
    pen.fillStyle = glow;
    pen.fillRect(0,0,40,40);
    return sprite;
  });
  const tau = Math.PI*2;
  const dots = Array.from({length: 425}, (_, i) => ({
    side: i%2 ? 1 : -1, band: i%5, offset: Math.random(), phase: Math.random()*tau,
    speed: .04 + Math.random()*.115, spread: (Math.random()+Math.random()-1)*24,
    size: i%16 ? 2.4 + Math.random()*5 : 10 + Math.random()*9,
    color: i%4,
  }));
  ctx.globalCompositeOperation = "lighter";
  let last = -100;
  return elapsed => {
    if (elapsed-last < 30) return;
    last = elapsed;
    const t = elapsed / 1000;
    ctx.clearRect(0,0,w,h);
    for (const dot of dots) {
      const u = (dot.offset + t*dot.speed) % 1;
      const x = w/2 + dot.side * (1-u)*w/2;
      const wave = Math.sin((1-u)*5.4 + t*1.3 + dot.side*.71);
      const y = h/2 + (dot.band < 2 ? 1 : -1)*(u*49 + 18*wave)
        + dot.spread + 3*Math.sin(dot.phase+t*2);
      // Preserve a quiet area around the title and the smaller explanation.
      const quiet = Math.min(1, Math.abs(x-w/2)/175);
      const twinkle = .64 + .36*Math.sin(dot.phase + 4*t);
      ctx.globalAlpha = twinkle * Math.min(1, 6*u, 5*(1-u)) * (.16+.84*quiet*quiet);
      const size = dot.size * (.65 + .55*twinkle);
      ctx.drawImage(lights[dot.color], x-size/2, y-size/2, size, size);
    }
  };
}

function present(award) {
  return new Promise(resolve => {
    const box = document.createElement("div");
    box.className = "award-pop";
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    const copy = document.createElement("div");
    const label = document.createElement("span");
    label.textContent = "已达成成就：";
    const title = document.createElement("strong");
    title.textContent = "“" + award.title + "”";
    const detail = document.createElement("small");
    detail.textContent = award.detail;
    copy.append(label, title, detail);
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    const sky = document.createElement("canvas");
    sky.className = "award-sky";
    sky.setAttribute("aria-hidden", "true");
    box.append(sky, copy, canvas);
    const shimmer = motion.matches ? null : stardust(sky);
    const draw = motion.matches ? null : particles(canvas, award.title);
    if (draw) copy.style.opacity = "0";
    document.body.append(box);
    let acknowledged = false, frame, receipt;
    const start = performance.now();
    const events = new AbortController();
    const options = {signal:events.signal};
    function finish() {
      events.abort();
      cancelAnimationFrame(frame);
      box.remove();
      resolve(receipt);
    }
    function paint(now) {
      if (!available()) return finish();
      const elapsed = now-start;
      if (!motion.matches) shimmer?.(elapsed);
      const time = draw && !motion.matches ? elapsed / 940 : 2;
      if (time < 1.18) draw(Math.min(time, 1));
      const opacity = Math.min(1, Math.max(0, (time-.93)*4));
      canvas.style.opacity = String(1-opacity);
      copy.style.opacity = String(opacity);
      if (opacity === 1 && !acknowledged) {
        acknowledged = true;
        receipt = send("shown", award.lease).catch(() => null);
        document.dispatchEvent(new Event("training:earned"));
      }
      if (!motion.matches && elapsed > 3490) box.style.opacity = String(Math.max(0,(3880-elapsed)/390));
      if (elapsed >= 3880) finish();
      else frame = requestAnimationFrame(paint);
    }
    window.addEventListener("blur", finish, options);
    window.addEventListener("pagehide", finish, options);
    document.addEventListener("visibilitychange", () => { if (document.hidden) finish(); }, options);
    frame = requestAnimationFrame(paint);
  });
}

async function send(action, lease) {
  const response = await fetch(endpoint, {
    method:"POST", headers:{"Content-Type":"application/json"},
    body: JSON.stringify({action, lease}), keepalive:true,
  });
  if (!response.ok) throw new Error("成就提示未确认");
  return response.json();
}

async function play() {
  if (active || !pending || !available()) return;
  active = true;
  pending = false;
  let award;
  try {
    award = await api(endpoint, {action:"claim"});
    if (!award.lease) return;
    const result = available() ? await present(award) : undefined;
    if (result === undefined) {
      // No visible title yet. A different focused tab may take over.
      await send("release", award.lease);
      pending = true;
    } else if (result?.pending) pending = true;
  } catch {
    // A missing acknowledgement expires. Heartbeats retry without consuming the award.
  } finally {
    active = false;
    if (pending && available()) setTimeout(play, 350);
  }
}

export function checkAwards() {
  pending = true;
  play();
}

window.addEventListener("focus", play);
window.addEventListener("pageshow", play);
document.addEventListener("visibilitychange", play);
document.addEventListener("close", play, true);
