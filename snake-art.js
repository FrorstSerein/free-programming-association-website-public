const svg = content => `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">${content}</svg>`;
export const icons = {
  snake: svg(`<path fill="#4fb863" d="M1 17h4v-4h10V6h7v10h-3v4H4v-1H1Z"/>
    <path fill="#afea62" d="M2 16h4v-3h8v-3h-3V5h2V3h8v2h2v6h-2v2h-3v3H6v2H2Z"/>
    <path fill="#f8ffb1" d="M13 5h7v2h-7zM7 13h6v1H7z"/><path fill="#082b2a" d="M18 7h2v3h-2z"/>
    <path fill="#f7e785" d="M5 18h12v1H5z"/><path fill="#fc7166" d="M21 12h3v1h-3z"/>`),
  apple: svg(`<path fill="#754436" d="M11 3h2v7h-2z"/><path fill="#95e15c" d="M14 4h2V2h5v3h-2v2h-5z"/>
    <path fill="#c03547" d="M3 10h2V8h14v2h2v7h-2v3h-2v2h-3v-1h-4v1H7v-2H5v-3H3z"/>
    <path fill="#ff6552" d="M3 10h2V8h5v1h4V8h5v2h1v5h-2v3h-2v1H8v-1H5v-3H3z"/><path fill="#ffd2a1" d="M6 11h2v-1h2v2H8v2H6z"/>`),
  crown: svg(`<path fill="#e69433" d="M2 6h3v2h2v2h2V7h2V4h2v3h2v3h2V8h2V6h3v7h-2v4H4v-4H2zm2 12h16v2H4z"/>
    <path fill="#ffde69" d="M2 6h3v2h2v2h2V7h2V4h2v3h2v3h2V8h2V6h3v4h-2v3h-2v2H6v-2H4v-3H2z"/>
    <path fill="#fff8bb" d="M5 18h11v1H5zM11 6h2v3h-2z"/><path fill="#fc6b44" d="M11 11h2v3h-2z"/>`),
  arrow: svg('<path d="M11 3h2v2h2v2h2v2h2v2h2v2h-4v-2h-2V9h-1v12h-4V9H9v2H7v2H3v-2h2V9h2V7h2V5h2z"/>'),
  play: svg('<path d="M5 3v18l16-9Z"/>'),
  pause: svg('<path d="M5 4h5v16H5zm9 0h5v16h-5z"/>'),
  close: svg('<path d="M6 6l12 12M18 6 6 18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>'),
};

function sequence(seed) {
  return () => {
    seed = (Math.imul(seed,1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

// Draw the scenery once per size, at the same pixel pitch as the sprites.
export function drawForest(canvas, signal) {
  const ctx = canvas.getContext("2d");
  function paint() {
    const random = sequence(74);
    const scale = Math.max(2, Math.round(canvas.clientHeight/305));
    const w = canvas.width = Math.ceil(canvas.clientWidth/scale);
    const h = canvas.height = Math.ceil(canvas.clientHeight/scale);
    if (!w || !h) return;
    const sky = ctx.createLinearGradient(0,0,0,h);
    for (const [stop, color] of [[0,"#06131c"],[.28,"#133041"],[.51,"#216059"],[.8,"#0c2f34"],[1,"#030f18"]]) {
      sky.addColorStop(stop,color);
    }
    ctx.fillStyle = sky;
    ctx.fillRect(0,0,w,h);
    function glow(x,y,r,color) {
      const light = ctx.createRadialGradient(x,y,0,x,y,r);
      light.addColorStop(0,color);
      light.addColorStop(1,"transparent");
      ctx.fillStyle = light;
      ctx.fillRect(x-r,y-r,r*2,r*2);
    }
    for (let i=0;i<w*.48;i++) {
      const x = Math.floor(random()*w), y = Math.floor(random()*h*.54);
      ctx.fillStyle = i%8 ? "#86c4c35e" : "#daffd9";
      ctx.fillRect(x,y,1,1);
      if (i%21 === 0) {
        ctx.fillStyle = "#a9f4cc8f";
        ctx.fillRect(x-1,y,3,1); ctx.fillRect(x,y-1,1,3);
      }
    }
    const mx = Math.round(w*.119), my = Math.round(h*.18);
    glow(mx,my,42,"#87e3c64d");
    ctx.fillStyle = "#fff6ba";
    for (let y=-9; y<=9; y++) {
      for (let x=-9; x<=9; x++) {
        if (x*x+y*y<=81 && (x-4)**2+(y+4)**2>73) ctx.fillRect(mx+x,my+y,1,1);
      }
    }
    for (let i=0; i<16; i++) {
      const x = Math.floor(random()*w), y = Math.floor((.22+random()*.28)*h);
      ctx.fillStyle = "#669d9a18";
      for (let dx=-22; dx<=22; dx+=2) {
        const high = Math.round(4*Math.cos(dx*.07) + 1.2*Math.sin(dx*.5));
        ctx.fillRect(x+dx, y-high, 2, high+1);
      }
    }
    for (const [layer,color] of ["#195052","#123e42","#0c3036","#08212a","#05161e"].entries()) {
      ctx.fillStyle = color;
      for (let x=0;x<w;x++) {
        const edge = Math.abs(2*x/w-1);
        const ground = Math.floor(h*(.62+layer*.107-.10*edge+.043*Math.sin(x*.056+layer*2.9)));
        ctx.fillRect(x,ground,1,h-ground);
        const tree = Math.floor((.12+layer*.05)*h*(.3+.7*random())*(.62+edge*.5));
        if (x%(4+layer*3) !== 0) continue;
        ctx.fillRect(x-1,ground-tree,2,tree+4);
        for (let y=0;y<tree*.93;y++) {
          const width = Math.floor((tree*.033+y*.17)*(.44+.49*((y%9)/9)+random()*.25));
          ctx.fillRect(x-width,ground-tree+y,2*width+1,1);
        }
      }
    }
    for (let i=0;i<w*.19;i++) {
      const x = Math.floor(random()*w), y = Math.floor((.54+random()*.46)*h);
      glow(x,y,5,"#e0fd6366");
      ctx.fillStyle = i%3 ? "#f3ffa2" : "#a5fdd8";
      ctx.fillRect(x,y,1,1);
    }
  }
  paint();
  const resize = new ResizeObserver(paint);
  resize.observe(canvas);
  signal.addEventListener("abort", () => resize.disconnect(), {once:true});
}

const apple = [
  "        t   ll  ",
  "        tt lll  ",
  "         tlll   ",
  "    rrr  t      ",
  "   rhhhrrrrrr   ",
  "  rhwwhhhrhhhr  ",
  " rhwwhhhhhhhhrd ",
  " rhwhhhhhhhhrrd ",
  " rhhhhhhhhhrrrd ",
  " rhhhhhhhhrrrrd ",
  " rhhhhhhhrrrrrd ",
  "  rhhhhrrrrrrd  ",
  "  drrrrrrrrrdd  ",
  "   drrrddrrdd   ",
  "    ddd  ddd    ",
];
const colors = {t:"#c48a53",l:"#a6eb4a",r:"#f63741",h:"#ff674c",w:"#ffeaba",d:"#af2538"};

export function drawBoard(canvas, {columns,rows,body,apple: fruit,direction}) {
  const ctx = canvas.getContext("2d");
  const random = sequence(180);
  const unit = 16;
  const rect = (x,y,w,h,color) => {
    ctx.fillStyle = color;
    ctx.fillRect(x,y,w,h);
  };
  for (let y=0; y<rows; y++) {
    for (let x=0; x<columns; x++) {
      rect(x*unit,y*unit,unit,unit,(x+y)%2 ? "#163e39" : "#19463e");
      if (random() < .15) {
        const a=x*unit+Math.floor(3+random()*9), b=y*unit+Math.floor(4+random()*7);
        rect(a,b,1,2,"#42815d77"); rect(a-1,b-1,1,1,"#42815d77");
        rect(a+2,b-1,1,2,"#458e6577"); rect(a+3,b-2,1,1,"#458e6577");
      }
    }
  }

  if (fruit) {
    const [fx,fy]=fruit.map(v=>v*unit);
    const glow = ctx.createRadialGradient(fx+8,fy+8,2,fx+8,fy+8,21);
    glow.addColorStop(0,"#ffab5b66"); glow.addColorStop(1,"#ffab5b00");
    rect(fx-13,fy-13,42,42,glow);
    rect(fx+3,fy+14,10,2,"#0e2426");
    apple.forEach((row,y) => [...row].forEach((char,x) => {
      if (colors[char]) rect(fx+x,fy+y,1,1,colors[char]);
    }));
    rect(fx-3,fy+4,3,1,"#ffe9a2"); rect(fx-2,fy+3,1,3,"#ffe9a2");
    rect(fx+17,fy+11,1,1,"#ffe9a2");
  }
  // Overlapping rounded pixel segments keep the body connected around corners.
  const path = body.map(([x,y]) => [x*unit+8,y*unit+8]);
  function segment(x,y,r,color) {
    rect(x-r,y-r+2,2*r,2*r-4,color);
    rect(x-r+2,y-r,2*r-4,2*r,color);
  }
  for (const [r,dy,color] of [[8,2,"#0c2826"],[7,1,"#458838"],[7,-1,"#8acb3f"],[6,-2,"#b0e845"]]) {
    path.forEach(([x,y],i) => {
      const radius = i===path.length-1 ? r-2 : r;
      segment(x,y+dy,radius,color);
      if (i) segment((x+path[i-1][0])/2, (y+path[i-1][1])/2+dy,r-1,color);
    });
  }
  path.forEach(([x,y],i) => {
    if (!i) return;
    rect(x-3,y-6,5,1,"#deff87");
    rect(x-1,y-1,3,3,"#92cf42");
    rect(x+2,y-3,2,2,"#92cf42");
  });
  ctx.save();
  ctx.translate(...path[0]);
  ctx.rotate({right:0,down:1,left:2,up:-1}[direction]*Math.PI/2);
  rect(7,-1,5,2,"#fd766b"); rect(12,-2,2,1,"#fd766b"); rect(12,1,2,1,"#fd766b");
  segment(0,1,9,"#448937");
  segment(0,-1,9,"#beee46");
  rect(-5,-9,10,2,"#eaff8d");
  for (const y of [-7,1]) {
    segment(2,y+3,3,"#fffee1");
    rect(2,y+1,3,4,"#132d27"); rect(3,y+1,1,1,"#fff");
    rect(7,y+2,1,2,"#578f32");
  }
  ctx.restore();
}
