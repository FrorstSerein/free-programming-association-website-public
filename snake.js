import { reconstruct } from "./reconstruct.js";
import { drawBoard, drawForest, icons } from "./snake-art.js";

const columns = 21, rows = 15;
const directions = { up: [0,-1], down: [0,1], left: [-1,0], right: [1,0] };
const keys = { arrowup: "up", arrowdown: "down", arrowleft: "left", arrowright: "right",
  w: "up", s: "down", a: "left", d: "right" };

export function newRound() {
  return {
    columns, rows, direction: "right", turns: [], score: 0, state: "ready",
    body: [[9,7],[8,7],[7,7],[7,8],[7,9],[6,9],[5,9],[5,8],[5,7]],
    apple: [14,7],
  };
}

export function steer(round, next) {
  if (!Object.hasOwn(directions, next) || round.turns.length >= 2) return;
  // Compare against the last buffered turn so a double turn cannot reverse into the neck.
  const [dx,dy] = directions[round.turns.at(-1) || round.direction];
  const [x,y] = directions[next];
  if (dx*x + dy*y === 0) round.turns.push(next);
}

export function advance(round, random = Math.random) {
  if (round.state !== "running") return;
  const body = round.body;
  round.direction = round.turns.shift() || round.direction;
  const [dx,dy] = directions[round.direction];
  const x = body[0][0] + dx, y = body[0][1] + dy;
  const eating = x === round.apple[0] && y === round.apple[1];
  const collision = body.some(([a,b],i) => a === x && b === y && (eating || i < body.length-1));
  if (x < 0 || y < 0 || x >= columns || y >= rows || collision) {
    round.state = "over";
    return;
  }
  if (!eating) body.pop();
  body.unshift([x,y]);
  if (!eating) return;
  round.score++;
  const taken = new Set(body.map(([a,b]) => a + b*columns));
  const free = [];
  for (let i = 0; i < rows*columns; i++) {
    if (!taken.has(i)) free.push(i);
  }
  if (!free.length) {
    round.apple = null;
    round.state = "won";
    return;
  }
  const slot = free[Math.floor(random()*free.length)];
  round.apple = [slot % columns, Math.floor(slot/columns)];
}

let styles;
function loadStyle() {
  if (!styles) styles = new Promise((resolve, reject) => {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "/snake.css";
    css.onload = resolve;
    css.onerror = () => { css.remove(); styles = null; reject(new Error("无法载入游戏样式")); };
    document.head.append(css);
  });
  return styles;
}

const stepNames = {left: "向左", up: "向上", down: "向下", right: "向右"};
const statusText = {ready: "", running: "", over: "游戏结束", paused: "已暂停", won: "全部吃完了！"};
const actionText = {ready: "开始游戏", running: "暂停", paused: "继续游戏", over: "再来一局", won: "再来一局"};
const recordKey = "zybc.snake.best";

export async function playSnake() {
  const parent = document.querySelector("dialog[open]");
  await loadStyle();
  if (document.hidden || document.querySelector(".game[open]") || parent !== document.querySelector("dialog[open]")) return;
  const game = document.querySelector("dialog.game") || document.createElement("dialog");
  game.className = "game";
  game.setAttribute("aria-label","贪吃蛇");
  game.hidden = false;
  game.innerHTML = `
    <canvas class="grove" aria-hidden="true"></canvas>
    <div class="arcade">
      <div class="snake-hud">
        <h2>${icons.snake}贪吃蛇</h2>
        <div class="snake-stats">
          <span title="得分">${icons.apple}<output aria-label="得分">00</output></span>
          <span title="最高分">${icons.crown}<b aria-label="最高分">00</b></span>
        </div>
        <button type="button" class="snake-exit" aria-label="退出游戏" title="退出游戏 (Esc)">${icons.close}</button>
      </div>
      <div class="snake-field">
        <canvas class="board" width="336" height="240" tabindex="-1" role="img" aria-label="贪吃蛇棋盘" aria-describedby="snake-tip"></canvas>
        <div class="snake-result" role="status" hidden><strong></strong><span></span></div>
      </div>
      <div class="snake-controls">
        <div class="snake-pad">${Object.entries(stepNames).map(([dir,label]) =>
          `<button type="button" data-step="${dir}" aria-label="${label}">${icons.arrow}</button>`).join("")}</div>
        <span id="snake-tip"><span>方向键或 WASD 转向　空格开始 / 暂停</span><span>滑动转向</span></span>
        <button type="button" class="snake-action"></button>
      </div>
    </div>`;
  if (!game.isConnected) document.body.append(game);
  const find = selector => game.querySelector(selector);
  const result = find(".snake-result"), action = find(".snake-action"), board = find(".board");
  const lifecycle = new AbortController();
  const {signal} = lifecycle;
  let round = newRound(), best = 0, timer, ready = false, startTouch;
  try { best = Number(localStorage.getItem(recordKey)) || 0; } catch { /* A session record still works. */ }
  const score = value => String(value).padStart(2,"0");
  function update() {
    const state = round.state;
    game.dataset.state = state;
    find("output").textContent = score(round.score);
    find(".snake-stats b").textContent = score(best);
    result.hidden = !statusText[state];
    result.querySelector("strong").textContent = statusText[state];
    result.querySelector("span").textContent = "得分 " + round.score + "　 最高分 " + best;
    action.innerHTML = (state === "running" ? icons.pause : icons.play) + actionText[state];
    drawBoard(board, round);
  }
  function schedule() {
    clearTimeout(timer);
    if (ready && round.state === "running") {
      timer = setTimeout(tick, Math.max(84, 225 - round.score*6));
    }
  }
  function tick() {
    const previous = round.score;
    advance(round);
    if (round.score > best) {
      best = round.score;
      try { localStorage.setItem(recordKey, String(best)); } catch { /* Storage can be disabled. */ }
    }
    if (previous !== round.score || round.state !== "running") update();
    else drawBoard(board, round);
    schedule();
  }
  function toggle() {
    if (round.state === "over" || round.state === "won") round = newRound();
    round.state = round.state === "running" ? "paused" : "running";
    update();
    schedule();
  }
  function pause() {
    if (round.state === "running") toggle();
  }
  function move(direction) {
    if (round.state === "ready") toggle();
    if (round.state === "running") steer(round, direction);
  }

  action.onclick = toggle;
  find(".snake-exit").onclick = () => game.close();
  for (const arrow of game.querySelectorAll("[data-step]")) {
    arrow.onclick = () => move(arrow.dataset.step);
  }
  game.addEventListener("keydown", e => {
    if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
    const key = e.key.toLowerCase();
    if (key === "escape") {
      // A nested game and its terminal can belong to the same browser close group.
      e.preventDefault();
      if (!e.repeat) game.close();
    } else if (Object.hasOwn(keys, key)) {
      e.preventDefault();
      if (!e.repeat) move(keys[key]);
    } else if (key === " " || (key === "enter" && e.target === board)) {
      e.preventDefault();
      if (!e.repeat) toggle();
    }
  }, {signal});
  board.onpointerdown = e => {
    if (!e.isPrimary || e.button !== 0) return;
    startTouch = { x: e.clientX, y: e.clientY, id: e.pointerId };
    board.setPointerCapture(e.pointerId);
  };
  board.onpointermove = e => {
    if (startTouch?.id !== e.pointerId) return;
    const dx = e.clientX-startTouch.x, dy = e.clientY-startTouch.y;
    if (Math.max(Math.abs(dx),Math.abs(dy)) < 16) return;
    move(Math.abs(dx)>Math.abs(dy) ? (dx<0 ? "left":"right") : (dy<0 ? "up":"down"));
    startTouch = null;
  };
  board.onpointercancel = () => { startTouch = null; };
  board.onpointerup = e => {
    if (startTouch?.id === e.pointerId && round.state !== "running") toggle();
    startTouch = null;
  };
  window.addEventListener("blur", pause, {signal});
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); }, {signal});
  window.addEventListener("pagehide", () => game.close(), {signal});
  game.addEventListener("close", () => {
    clearTimeout(timer);
    lifecycle.abort();
    game.remove();
  }, {once:true});
  game.showModal();
  board.focus({ preventScroll: true });
  update();
  drawForest(find(".grove"), signal);
  await reconstruct(game, "snake", signal);
  if (signal.aborted || !game.open) return;
  ready = true;
  schedule();
}
