// This module and its two raster layers exist only while the hidden sky is open.
const turn = Math.PI * 2;
const colors = ["#7081ef", "#8773ce", "#447aff", "#5fd7ff", "#abc8ff", "#fff5d8", "#ffe0ad"];

function randomSource() {
  let seed = 20190401;
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

function glow(g, x, y, r, color) {
  const light = g.createRadialGradient(x, y, 0, x, y, r);
  light.addColorStop(0, color);
  light.addColorStop(1, color.slice(0, 7) + "00");
  g.fillStyle = light;
  g.fillRect(x-r, y-r, 2*r, 2*r);
}

function star(g, x, y, r) {
  g.fillRect(x-r, y-.4, r*2, .8);
  g.fillRect(x-.4, y-r, .8, r*2);
  g.fillRect(x-1, y-1, 2, 2);
}

// A tilted galactic disk with four arms. Each star also has a position in the code glyph.
function particles(count) {
  const random = randomSource();
  const glyph = [
    [[-.55,-.25],[-.84,0]], [[-.84,0],[-.55,.25]],
    [[.55,-.25],[.84,0]], [[.84,0],[.55,.25]],
    [[.16,-.39],[0,0]], [[0,0],[-.16,.39]],
  ];
  const groups = colors.map(() => []);
  for (let i=0; i<count; i++) {
    const r = .017 + random() ** 1.45;
    const width = (random()+random()+random()-1.5);
    const angle = (i%4) * turn/4 + Math.log(r) * 1.83 + width * (.49 + r*.22);
    const [a,b] = glyph[i % glyph.length];
    const k = random();
    const fuzz = i % 12 === 0 ? .25 : .033;
    const tone = r < .185 ? (random() < .4 ? 6 : 5) : Math.floor(random() * 5.35);
    groups[tone].push({
      x: Math.cos(angle)*r, z: Math.sin(angle)*r,
      y: (random()+random()-1) * (.044 + (i%13 === 0 ? .16 : 0)),
      gx: a[0] + k*(b[0]-a[0]) + width*fuzz,
      gy: a[1] + k*(b[1]-a[1]) + (random()-.5)*fuzz*1.8,
      size: random() < .045 ? 1.9 : .5 + random()*.74,
    });
  }
  return groups;
}

function landscape(g, w, h, random) {
  for (let layer=0; layer<4; layer++) {
    const ridge = .705 + .049 * layer;
    const gradient = g.createLinearGradient(0,h * (ridge-.12),0,h);
    gradient.addColorStop(0, ["#5572ac", "#29457d", "#142852", "#06102c"][layer]);
    gradient.addColorStop(1,"#020516");
    g.fillStyle = gradient;
    g.beginPath();
    g.moveTo(0,h);
    for (let x=0; x<=w+2; x+=2) {
      const t = x/w;
      const y = ridge + .076*Math.sin(t*Math.PI) + .041*Math.sin(t*15+layer*8)
        + .013*Math.cos(t*39+layer*7) + .005*Math.sin(t*181+layer*12) + random()*.008;
      g.lineTo(x,h*y);
    }
    g.lineTo(w,h);
    g.fill();
  }
  // Observatory dome, slit and low buildings on the ridge.
  g.save();
  g.translate(.755*w, .806*h);
  const scale = Math.min(w/860,h/590);
  g.scale(scale,scale);
  g.fillStyle = "#070f27";
  g.beginPath();
  g.moveTo(-220,120); g.lineTo(-72,12); g.lineTo(18,-6); g.lineTo(105,16);
  g.lineTo(260,145); g.lineTo(260,256); g.lineTo(-220,256); g.fill();
  g.fillRect(-34,-26,68,45);
  g.fillRect(-62,-11,33,25);
  g.fillRect(31,-12,25,25);
  g.beginPath(); g.arc(0,-28,32,Math.PI,turn); g.fill();
  g.strokeStyle = "#82c3ef"; g.lineWidth = 1.3; g.stroke();
  g.strokeStyle = "#162d51"; g.lineWidth = 4;
  g.beginPath(); g.moveTo(-16,-55); g.lineTo(-5,-26); g.stroke();
  g.fillStyle = "#f6d597";
  for (let i=-4;i<=4;i++) {
    g.fillRect(i*11,-6,4,4); glow(g, i*11+2,-4,8,"#ffb04e40"); g.fillStyle = "#f6d597";
  }
  g.fillRect(44,-40,1,28);
  glow(g,44,-40,8,"#ff8462c0");
  g.restore();
}

export function nightSky(canvas, signal) {
  const ctx = canvas.getContext("2d");
  const layer = document.createElement("canvas");
  const bg = layer.getContext("2d");
  const groups = particles(innerWidth < 640 ? 6700 : 12300);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let w, h, size, frame, last = 0, time = 0;
  let aimX=0, aimY=0, x=0, y=0, shape=0, target=0;
  const sparks = [];

  function resize() {
    w = canvas.clientWidth;
    h = canvas.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(devicePixelRatio, 1.65, Math.sqrt(2000000/(w*h)));
    canvas.width = layer.width = Math.round(w*ratio);
    canvas.height = layer.height = Math.round(h*ratio);
    size = Math.min(w*.46,h*.61);
    ctx.setTransform(ratio,0,0,ratio,0,0);
    bg.setTransform(ratio,0,0,ratio,0,0);
    const random = randomSource();
    const gradient = bg.createLinearGradient(0,0,0,h);
    for (const [t,color] of [[0,"#020518"],[.38,"#081439"],[.59,"#192753"],[.72,"#64558d"],[.81,"#ffb794"]]) {
      gradient.addColorStop(t,color);
    }
    bg.fillStyle = gradient;
    bg.fillRect(0,0,w,h);
    bg.globalCompositeOperation = "lighter";
    for (let i=0;i<110;i++) {
      const px = random()*w;
      const py = h*(.59 - px/w * .38 + (random()-.5)*.31);
      glow(bg,px,py,size*(.06+random()*.33),i%3 ? "#2156bb13" : "#9945b51c");
    }
    sparks.length = 0;
    for (let i=0;i<Math.min(3400,w*h*.0045);i++) {
      const sx = random()*w, sy = random()*h*.79;
      bg.globalAlpha = .17 + random()*.74;
      bg.fillStyle = colors[i%colors.length];
      const d = random()**4*1.33+.48;
      bg.fillRect(sx,sy,d,d);
      if (i%97 === 0) {
        glow(bg,sx,sy,11,"#408eff99");
        sparks.push([sx,sy,1+random()*3]);
      }
    }
    bg.globalAlpha = 1;
    bg.globalCompositeOperation = "source-over";
    landscape(bg,w,h,random);
    schedule();
  }
  function draw() {
    ctx.drawImage(layer,0,0,w,h);
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ctx.fillStyle = "#e4fcff";
    for (const [sx,sy,r] of sparks) {
      ctx.globalAlpha = .5+.4*Math.sin(time*1.4+sx);
      star(ctx,sx,sy,r);
    }
    const blend = shape*shape*(3-2*shape);
    ctx.translate(w*.5+x*size*.045,h*.394+y*size*.033);
    ctx.save();
    ctx.rotate(-.215+x*.068);
    ctx.scale(1,.35+y*.08);
    ctx.globalAlpha = 1 - blend*.85;
    for (const [r,color] of [[1.08,"#1148af80"],[.59,"#506aff9e"],[.27,"#ffd7bcbb"],[.094,"#fff8eaff"]]) {
      glow(ctx,0,0,size*r,color);
    }
    ctx.restore();
    const tilt = .34+y*.18;
    const cs = Math.cos(tilt), sn = Math.sin(tilt);
    const angle = time * .055 + x*.7;
    const ca = Math.cos(angle), sa = Math.sin(angle);
    for (const [index, group] of groups.entries()) {
      ctx.fillStyle = colors[index];
      ctx.globalAlpha = index >= 5 ? .74 : .55;
      for (const p of group) {
        const u = p.x*ca - p.z*sa, v=p.z*ca + p.x*sa;
        const depth = v*cs - p.y*sn;
        const scale = size / (1 - depth*.19);
        const sx = (1-blend)*u*scale + blend*p.gx*size*.7;
        const sy = (1-blend)*(v*sn + p.y*cs - u*.22)*scale + blend*p.gy*size*.7;
        ctx.fillRect(sx,sy,p.size,p.size);
      }
    }
    ctx.restore();
  }
  function schedule() {
    if (!frame && !document.hidden && !signal.aborted) frame = requestAnimationFrame(tick);
  }
  function tick(now) {
    frame = 0;
    const dt = Math.min(.05,(now-last)/1000);
    if (!last || reduced.matches || dt >= 1/32) {
      time += dt;
      last = now;
      x += (aimX-x)*.085;
      y += (aimY-y)*.085;
      shape = reduced.matches ? target : shape + Math.sign(target-shape)*Math.min(Math.abs(shape-target),dt*.74);
      draw();
    }
    if (!reduced.matches) schedule();
  }
  canvas.parentElement.addEventListener("click", () => {
    target = 1-target;
    schedule();
  }, {signal});
  canvas.addEventListener("pointermove", e => {
    if (reduced.matches) return;
    aimX = e.offsetX/w*2 - 1;
    aimY = e.offsetY/h*2 - 1;
  },{signal});
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  reduced.addEventListener("change", schedule, {signal});
  document.addEventListener("visibilitychange", schedule, {signal});
  signal.addEventListener("abort", () => {
    cancelAnimationFrame(frame);
    observer.disconnect();
  });
}
