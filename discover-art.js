import { createLoginGeometry, loginMix as mix, loginUnit as clamp } from "./login-geometry.js";
import { reconstruct } from "./reconstruct.js";

const tau = Math.PI * 2;
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
function ease(t) {
  t = clamp(t);
  return t * t * (3 - 2 * t);
}

// Each effect owns its resize handling and has a finite rendering lifetime.
function animate(canvas, signal, duration, draw) {
  const ctx = canvas.getContext("2d");
  let raf, started, last, w, h;
  function paint(time) {
    const seconds = reduced.matches ? duration : Math.min(duration, (time - started) / 1000);
    if (time - last >= 1000 / 45 || seconds >= duration || !last) {
      last = time;
      ctx.clearRect(0, 0, w, h);
      ctx.save();
      draw(ctx, w, h, seconds);
      ctx.restore();
    }
    if (seconds < duration) raf = requestAnimationFrame(paint);
  }
  function resize() {
    w = canvas.clientWidth;
    h = canvas.clientHeight;
    const scale = Math.min(1.65, devicePixelRatio || 1, Math.sqrt(1600000 / Math.max(1, w*h)));
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    last = 0;
    cancelAnimationFrame(raf);
    paint(performance.now());
  }
  function replay() {
    started = performance.now();
    resize();
  }
  replay();
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  signal.addEventListener("abort", () => { cancelAnimationFrame(raf); observer.disconnect(); });
  return replay;
}

function dust(ctx, w, h, time, gold) {
  ctx.fillStyle = gold ? "#ffe7a1" : "#92cef7";
  for (let i = 1; i < 180; i++) {
    const x = (i * .618034) % 1 * w, y = (i*i * .38871) % 1 * h;
    ctx.globalAlpha = .35 + .23 * Math.sin(i + time * 1.6);
    ctx.fillRect(x, y, i % 16 === 0 ? 2 : 1, i % 16 === 0 ? 2 : 1);
  }
  ctx.globalAlpha = 1;
}

function treeFrame(ctx, w, h, time, groups, festive, start) {
  const settle = ease((time - .78) / 1.85);
  const spin = .49 + time * .33;
  const c = Math.cos(spin), s = Math.sin(spin);
  const scale = Math.min(w / 650, h / 510);
  const cx = mix(start[0], w * .5, ease(time / .75));
  const cy = mix(start[1], h * .48, ease(time / .75));
  const size = mix(.08, .72, ease(time / .72));
  const root = h / 2 + 190 * scale;
  ctx.save();
  ctx.translate(w/2, root);
  ctx.scale(scale, scale * .146);
  ctx.lineWidth = 2;
  for (let i = 0; i < 6; i++) {
    ctx.strokeStyle = i % 2 ? "#57bcf6" : "#768aff";
    ctx.globalAlpha = settle * (.46 - i * .06);
    ctx.beginPath();
    ctx.arc(0, 0, 25 + i * 40, i*.67 + time * .11, i*.67 + time * .11 + 5.45);
    ctx.stroke();
  }
  ctx.restore();
  ctx.globalCompositeOperation = scale < .46 ? "source-over" : "lighter";
  for (const group of groups) {
    ctx.fillStyle = group.color;
    ctx.globalAlpha = Math.min(1, group.opacity * 1.5);
    const radius = Math.max(.78, scale * group.size * 1.17);
    for (const p of group.points) {
      const k = ease((time - 1.03 - p.delay) / 1.49);
      const burst = ease((time - .72) / .68) * (1 - k);
      const x = p.cubeX*c - p.cubeZ*s, z = p.cubeZ*c + p.cubeX*s;
      const cubeScale = size * scale * 720 / (720 - z);
      const sway = .045 * Math.sin(time * 1.7) * p.treeZ;
      const targetScale = scale * 820 / (820 - p.treeZ * .64);
      const px = mix(cx + x * cubeScale, w/2 + (p.treeX + sway) * targetScale, k);
      const py = mix(cy - (p.cubeY * .945 + z * .325) * cubeScale, root - p.treeY * targetScale, k);
      ctx.fillRect(px + burst * p.scatterX * scale, py + burst * (220 - p.scatterY) * scale, radius, radius);
    }
  }
  ctx.globalCompositeOperation = "source-over";
  ctx.globalAlpha = 1;
  if (!festive) return;
  ctx.fillStyle = "#ffe99e";
  ctx.shadowColor = "#ffcb66";
  ctx.shadowBlur = 5;
  for (let i = 0; i < groups.length; i++) {
    const points = groups[i].points;
    const p = points[(i*39 + 7) % points.length];
    if (!p || p.treeY < 145) continue;
    ctx.beginPath();
    ctx.arc(w/2 + p.treeX * scale, root - p.treeY * scale, 1.2 + .6 * Math.cos(time*3+i), 0, tau);
    ctx.fill();
  }
}

function stars(ctx, w, h, time) {
  const r = Math.min(w, h) * .41;
  ctx.translate(w/2, h/2);
  ctx.strokeStyle = "#ffe9a5";
  ctx.fillStyle = "#ffdb85";
  for (let i = 0; i < 460; i++) {
    const t = ease((time - .0022*i) / 1.96);
    const a = i * 2.39996 + t * 3.9 + time * .037;
    const distance = r * t * (i%5 ? .75 + (i*17%73)/300 : .4 + (i*13%113)/83);
    const x = Math.cos(a) * distance;
    const y = Math.sin(a) * distance + (1-t)*r*.65;
    ctx.globalAlpha = .61 + .36*Math.sin(time*2.4+i);
    const size = i%11 ? 1.3 : 2.7;
    ctx.fillRect(x, y, size, size);
    if (i%28 === 0) {
      ctx.beginPath(); ctx.moveTo(x-5,y);ctx.lineTo(x+5,y);ctx.moveTo(x,y-5);ctx.lineTo(x,y+5);ctx.stroke();
    }
  }
  ctx.globalAlpha = .52;
  for (const spacing of [.59, .67, 1.05]) {
    ctx.beginPath(); ctx.arc(0,0,r * spacing,0,tau * ease(time / 2.3)); ctx.stroke();
  }
}

export function journey(canvas, tree, signal, origin) {
  const groups = tree ? createLoginGeometry().groups : null;
  const source = origin?.getBoundingClientRect();
  const rect = canvas.getBoundingClientRect();
  const start = source ? [source.left + source.width/2 - rect.x, source.top + source.height/2 - rect.y] : [rect.width/2, rect.height/2];
  const reset = animate(canvas, signal, 6, (ctx,w,h,t) => {
    dust(ctx,w,h,t,!tree);
    if (tree) treeFrame(ctx,w,h,t,groups,false,start);
    else stars(ctx,w,h,t);
  });
  return () => {
    const dialog = canvas.closest("dialog");
    dialog.classList.remove("is-playing");
    void dialog.offsetWidth;
    dialog.classList.add("is-playing");
    reset();
  };
}

function codeRain(ctx, w, h, time) {
  const pitch = h < 300 ? 13 : 18;
  const chars = "自由编程协会0101{}<>ZYBC#PythonC++2019.04.01";
  ctx.font = "bold " + (pitch-3) + "px monospace";
  for (let i=0; i < w/pitch; i++) {
    const offset = Math.sin(i * 337.17 + .71) * 4313.49;
    const head = ((offset - Math.floor(offset)) * (h+140) + time * (108 + i*73%197)) % (h+140);
    const y = Math.floor(head/pitch);
    for (let j=0;j<23;j++) {
      ctx.fillStyle = j ? (i%3 ? "#49a5ff" : "#46e5fc") : "#efffff";
      ctx.globalAlpha = (1-j/23) ** 1.6;
      ctx.fillText(chars[(i*31 + j*19 + y) % chars.length], i*pitch, (y-j)*pitch);
      if (y-j < 0) ctx.fillText(chars[(i*11 + j*23 + y) % chars.length], i*pitch, (y-j)*pitch + h+140);
    }
  }
}

export function rain(dialog, parent) {
  if (dialog.querySelector(".disc-rain")) return;
  const layer = document.createElement("div");
  layer.className = "disc-rain";
  layer.innerHTML = '<canvas aria-hidden="true"></canvas><button type="button">退出代码雨 ×</button>';
  dialog.append(layer);
  const controller = new AbortController();
  const close = layer.querySelector("button");
  const focus = document.activeElement;
  function end() {
    controller.abort();
    clearTimeout(timer);
    layer.remove();
    if (dialog.open) focus?.focus({ preventScroll:true });
  }
  close.onclick = end;
  close.focus();
  const timer = setTimeout(end, 8000);
  parent.addEventListener("abort", end, { once:true, signal:controller.signal });
  dialog.addEventListener("cancel", e => { e.preventDefault(); end(); }, {signal:controller.signal});
  animate(layer.querySelector("canvas"), controller.signal, 8, codeRain);
  reconstruct(layer, "rain", controller.signal);
}

export function festivity(canvas, day, signal) {
  const groups = ["04-01","12-25"].includes(day) ? createLoginGeometry().groups : null;
  animate(canvas,signal,8,(ctx,w,h,t) => {
    if (day === "10-24") return codeRain(ctx,w,h,t);
    dust(ctx,w,h,t,true);
    if (groups) return treeFrame(ctx,w,h,t,groups,true,[w/2,h/2]);
    if (day === "05-04") {
      ctx.translate(w*.5,h*.53);
      for(let i=0;i<5;i++) {
        ctx.rotate(tau/5);
        ctx.fillStyle = i%2 ? "#ffcc7b" : "#ff846c";
        ctx.beginPath();ctx.moveTo(0,-h*.36);ctx.lineTo(h*.087,-h*.11);
        ctx.lineTo(0,0);ctx.lineTo(-h*.09,-h*.11);ctx.fill();
        ctx.rotate(Math.sin(t)*.015);
      }
      return;
    }
    for(let i=0;i<4;i++){
      const age = (t*.55 + .22*i) % 1;
      const x = (.23 + i*.17)*w, y = (.38+.26*(i%2))*h;
      ctx.fillStyle = ["#6be4ff","#ffd980","#aabaff","#83ecff"][i];
      ctx.globalAlpha = 1-age;
      for(let j=0;j<54;j++){
        const r = (1-(1-age)**3)*h*(.28 + .13*Math.cos(j*23));
        ctx.fillRect(x+r*Math.cos(j*2.4),y+r*Math.sin(j*2.4)+age**2*22,2,2);
      }
    }
  });
}
