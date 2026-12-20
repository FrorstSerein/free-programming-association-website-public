import { loginCircle as tau, loginEase, loginUnit, loginMix as mix } from "./login-geometry.js";

// A small contour for each scene, in a shared 100 by 100 space.
const outlines = {
  film: "M12 30H32L39 20H61L68 30H88V80H12ZM68 54A18 18 0 1 1 32 54A18 18 0 1 1 68 54",
  chrono: "M39 9H61M50 9V22M76 31L84 23M84 55A34 34 0 1 1 16 55A34 34 0 1 1 84 55M50 55L64 38",
  cat: "M15 52L14 15L38 31Q50 28 62 31L86 15L85 52C104 98-4 98 15 52M29 53Q35 58 41 53M59 53Q65 58 71 53M47 62L50 65L53 62",
  "disc-terminal": "M15 24L43 50 15 76M51 76H87",
  "disc-sky": "M6 62C17 25 89 19 95 40C97 61 18 90 12 57C10 35 83 18 80 45C76 65 23 72 30 50C37 34 69 35 60 50L49 52",
  "disc-origin": "M10 17H90V70H10ZM22 28H78V58H22ZM50 71V84M28 84H72",
  "disc-credits": "M18 10H82V90H18ZM30 10V90M70 10V90M30 29H70M30 50H70M30 71H70",
  stars: "M50 6L63 36 96 40 71 62 78 94 50 77 22 94 29 62 4 40 37 36Z",
  tree: "M50 4L24 38H35L15 61H29L8 81H92L71 61H85L65 38H76ZM50 82V96",
  occasion: "M8 40H92V85H8ZM5 40V26H95V40M50 85V26C8 28 23 -5 50 26C77 -5 92 28 50 26",
  rain: "M12 20V62M26 37V90M41 5V70M57 31V94M73 10V58M88 22V77",
  snake: "M5 69H18V35Q18 18 35 18Q49 18 49 35V63Q49 80 63 80Q77 80 77 63V43M65 31Q65 17 77 17Q90 17 90 31Q90 44 77 44Q65 44 65 31",
  cube: "M50 5L90 27V73L50 95 10 73V27ZM10 27L50 50 90 27M50 50V95",
  avatar: "M50 4Q54 46 96 50Q54 54 50 96Q46 54 4 50Q46 46 50 4",
};
const ice = ["#4257fc", "#3a92ff", "#55ddff", "#d2faff"];
const gold = ["#e77b42", "#ffbf49", "#ffe384", "#fff8d5"];
const mint = ["#129877", "#35ed99", "#a7ed6a", "#f1ffb3"];
const ease = t => loginEase(loginUnit(t));
const playing = new WeakMap();

function cloud(shape, count, size) {
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", outlines[shape]);
  const length = path.getTotalLength();
  const contour = Array.from({length: 260}, (_, i) => path.getPointAtLength(length*i/260));
  return Array.from({length: count}, (_, i) => {
    const p = contour[i % contour.length];
    const angle = Math.random()*tau;
    const depth = Math.random()*2-1;
    const r = (.34+Math.random()*1.38)*size*Math.sqrt(1-depth*depth);
    const spread = (i%4 ? .025 : .14) * size;
    return {
      x: (p.x-50)*size/100 + (Math.random()-.5)*spread,
      y: (p.y-50)*size/100 + (Math.random()-.5)*spread,
      sx: Math.cos(angle)*r, sy: Math.sin(angle)*r*.78, z: depth,
      delay: Math.random()*.135, width: (1.5+depth*.66)*(i%8 ? .82 : 1.55),
    };
  });
}

// A manual popover puts the non-interactive canvas above modal dialogs without moving focus.
export function reconstruct(target, shape, signal) {
  if (!target?.isConnected || signal?.aborted || document.hidden) return;
  playing.get(target)?.();
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  if (motion.matches || !target.animate) return;
  const small = shape === "avatar" || shape === "cube";
  const box = target.getBoundingClientRect();
  if (!box.width || !box.height || target.inert) return;
  const size = Math.min(small ? 70 : 188, Math.min(box.width, box.height) * (small ? .83 : .39));
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const topLayer = typeof canvas.showPopover === "function";
  const side = Math.round(size*4.6);
  const ratio = Math.min(devicePixelRatio, 1.5);
  canvas.width = canvas.height = Math.round(side*ratio);
  canvas.setAttribute("aria-hidden", "true");
  canvas.className = "disc-particles";
  Object.assign(canvas.style, {
    position: "fixed", margin: "0", border: "0", padding: "0", background: "transparent",
    maxWidth: "none", maxHeight: "none", width: side+"px", height: side+"px",
    pointerEvents: "none", inset: "0 auto auto 0", zIndex: "2147483647",
  });
  if (topLayer) canvas.popover = "manual";
  const palette = shape === "snake" ? mint : shape === "stars" || shape === "occasion" ? gold : ice;
  const dots = cloud(shape, small ? 340 : innerWidth < 600 ? 1100 : 1890, size);
  const duration = small ? 680 : 1150;
  ctx.setTransform(ratio, 0, 0, ratio, canvas.width/2, canvas.height/2);
  const light = ctx.createRadialGradient(0,0,0,0,0,size);
  light.addColorStop(0, palette[1]+"67");
  light.addColorStop(.52, palette[0]+"33");
  light.addColorStop(1, palette[0]+"00");
  ctx.globalCompositeOperation = "lighter";
  document.body.append(canvas);
  if (topLayer) {
    try { canvas.showPopover(); } catch { canvas.remove(); return; }
  }
  const reveal = target.animate([
    { opacity: small ? .28 : 0, offset: 0 },
    { opacity: small ? .36 : 0, offset: small ? .3 : .59 },
    { opacity: 1 },
  ], {duration, easing:"linear"});
  return new Promise(resolve => {
    const controller = new AbortController();
    const options = {once:true, signal:controller.signal};
    let raf;
    function finish() {
      cancelAnimationFrame(raf);
      controller.abort();
      canvas.remove();
      reveal.cancel();
      playing.delete(target);
      resolve();
    }
    playing.set(target, finish);
    signal?.addEventListener("abort", finish, options);
    window.addEventListener("pagehide", finish, options);
    document.addEventListener("visibilitychange", finish, options);
    motion.addEventListener("change", finish, options);
    const start = performance.now();
    function paint(now) {
      const t = loginUnit((now-start)/duration);
      if (t === 1 || !target.isConnected || target.closest("dialog:not([open])")) return finish();
      const rect = target.getBoundingClientRect();
      canvas.style.transform = `translate(${rect.x+(rect.width-side)/2}px, ${rect.y+(rect.height-side)/2}px)`;
      ctx.clearRect(-side/2,-side/2,side,side);
      const bloom = ease(t/.13)*(1-ease((t-.76)/.24));
      ctx.globalAlpha = bloom;
      ctx.fillStyle = light;
      ctx.fillRect(-size,-size,size*2,size*2);
      const spin = 1.8*(1-t);
      const cos = Math.cos(spin), sin = Math.sin(spin);
      for (const [i,p] of dots.entries()) {
        const phase = t - p.delay;
        const scatter = ease(phase/.235);
        const assemble = ease((phase-.235)/.347);
        const escape = ease((phase-.696)/.23);
        const depth = 1/(1-p.z*.32*(1-assemble));
        const scale = scatter * depth;
        const x = mix((p.sx*cos-p.sy*sin)*scale, p.x, assemble) + p.sx*escape;
        const y = mix((p.sy*cos+p.sx*sin)*scale, p.y, assemble) + p.sy*escape;
        ctx.globalAlpha = bloom * (.29+p.width*.17) * (1-escape);
        ctx.fillStyle = palette[i%4];
        ctx.fillRect(x, y, p.width*depth, p.width*depth);
      }
      raf = requestAnimationFrame(paint);
    }
    paint(start);
  });
}
