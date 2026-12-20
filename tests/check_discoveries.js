import assert from "node:assert/strict";
import test from "node:test";
import { createLoginGeometry } from "../login-geometry.js";
import { advance, newRound, steer } from "../snake.js";

import { carry, hold, receive, recognizer, triple } from "../secret-input.js";
import { makeRoll, stopwatchResult } from "../corner-scenes.js";

test("the camera exhausts a roll and avoids a duplicate when shuffling again", () => {
  const photos = ["one", "two", "three"];
  const draw = makeRoll(photos, () => .4);
  const first = Array.from({ length: 3 }, draw);
  const second = Array.from({ length: 3 }, draw);
  assert.deepEqual(new Set(first), new Set(photos));
  assert.deepEqual(new Set(second), new Set(photos));
  assert.notEqual(first.at(-1), second[0]);
  assert.deepEqual(photos, ["one", "two", "three"]);
  assert.equal(makeRoll([])(), undefined);
  assert.equal(makeRoll(["only"])(), "only");
});

test("the 10.24 challenge compares the same hundredths that it displays", () => {
  assert.deepEqual(stopwatchResult(10236), { time: "10.24", message: "正好 10.24 秒！" });
  assert.deepEqual(stopwatchResult(10234), { time: "10.23", message: "早了 0.01 秒" });
  assert.deepEqual(stopwatchResult(10650), { time: "10.65", message: "晚了 0.41 秒" });
});

function discoveryButton(t) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  globalThis.window = new EventTarget();
  globalThis.document = new EventTarget();
  t.after(() => { delete globalThis.window; delete globalThis.document; });
  return new EventTarget();
}

test("holding Enter triggers only the hold action and separate presses still count", t => {
  const mark = discoveryButton(t);
  const actions = [];
  triple(mark, () => actions.push("triple"));
  hold(mark, () => actions.push("hold"));
  function enter(repeat) {
    // A native button clicks on each Enter keydown unless its default is cancelled.
    const key = Object.assign(new Event("keydown", { cancelable: true }), { key: "Enter", repeat });
    if (mark.dispatchEvent(key)) mark.dispatchEvent(Object.assign(new Event("click"), { button: 0 }));
  }
  enter(false);
  enter(true);
  enter(true);
  t.mock.timers.tick(1200);
  assert.deepEqual(actions, ["hold"]);
  mark.dispatchEvent(new Event("blur"));
  for (let i = 0; i < 3; i++) {
    enter(false);
    mark.dispatchEvent(Object.assign(new Event("keyup"), { key: "Enter" }));
  }
  t.mock.timers.tick(1200);
  assert.deepEqual(actions, ["hold", "triple"]);
});

test("scrolling the pointer away cancels a pointer hold but not a keyboard hold", t => {
  const mark = discoveryButton(t);
  let shown = 0;
  hold(mark, () => shown++);
  const send = (type, props) => mark.dispatchEvent(Object.assign(new Event(type), props));
  send("pointerdown", { isPrimary: true, button: 0, clientX: 10, clientY: 5 });
  send("pointerleave");
  t.mock.timers.tick(1200);
  assert.equal(shown, 0);
  send("keydown", { key: "Enter" });
  send("pointerleave");
  send("keyup", { key: "Shift" });
  t.mock.timers.tick(1200);
  assert.equal(shown, 1);
  send("keydown", { key: " " });
  send("blur");
  t.mock.timers.tick(1200);
  assert.equal(shown, 1);
});

function enter(keys, options = {}) {
  const reader = recognizer(options.home ?? true);
  return keys.flatMap((key,i) => {
    const action = reader.key({key, ...options.events?.[i]}, i*(options.interval || 120));
    return action ? [action] : [];
  });
}

const sequence = ["ArrowUp","ArrowUp","ArrowDown","ArrowDown","ArrowLeft","ArrowRight","ArrowLeft","ArrowRight","b","a"];

test("snake waits, eats, grows and only places an apple on a free cell", () => {
  const round = newRound();
  const original = round.body.length;
  advance(round);
  assert.deepEqual(round, newRound());
  round.state = "running";
  const first = round.apple[0] - round.body[0][0];
  for (let i = 0; i < first; i++) advance(round, () => .5);
  assert.equal(round.score, 1);
  assert.equal(round.body.length, original + 1);
  assert(!round.body.some(([x,y]) => x === round.apple[0] && y === round.apple[1]));
  round.state = "paused";
  const still = structuredClone(round);
  advance(round);
  assert.deepEqual(round, still);
});

test("snake buffers turns, rejects reversals, and distinguishes a free tail from a collision", () => {
  const round = newRound();
  round.state = "running";
  steer(round,"left");
  steer(round,"up");
  steer(round,"down");
  steer(round,"left");
  assert.deepEqual(round.turns, ["up","left"]);
  advance(round);
  advance(round);
  assert.deepEqual(round.body[0], [8,6]);
  for (let i=0; i<9; i++) advance(round);
  assert.equal(round.state,"over");
  const loop = { ...newRound(), state: "running", body: [[0,0],[0,1],[1,1],[1,0]] };
  advance(loop);
  assert.equal(loop.state, "running");
  loop.body.push([2,1],[2,0],[3,0]);
  advance(loop);
  assert.equal(loop.state,"over");
});

test("the last apple completes the game without looping for a new location", () => {
  const round = newRound();
  round.state = "running";
  round.direction = "left";
  round.apple = [0,0];
  round.body = Array.from({length: round.columns*round.rows-1}, (_,i) => {
    const y = Math.floor((i+1)/round.columns);
    const x = (i+1)%round.columns;
    return [y%2 ? round.columns-1-x : x, y];
  });
  advance(round, () => assert.fail("Full board must not respawn"));
  assert.equal(round.state,"won");
  assert.equal(round.apple,null);
});

test("the three home shortcuts only fire on complete input", () => {
  assert.deepEqual(enter([...sequence, ..."1024"]), ["snake","terminal"]);
  assert.deepEqual(enter(["j"],{events:[{ctrlKey:true,altKey:true}]}), ["sky"]);
  assert.deepEqual(enter([...sequence.slice(0,-1),"c"]), []);
  assert.deepEqual(enter([..."1024"],{interval:1850}), []);
  assert.deepEqual(enter(["j"],{events:[{ctrlKey:true}]}), []);
  assert.deepEqual(enter([..."1024",...sequence],{home:false}), ["snake"]);
});

test("interrupted keys, IME and editable contexts never complete a sequence", () => {
  for (const guard of ["ctrlKey","altKey","metaKey","shiftKey","repeat","isComposing","defaultPrevented"]) {
    assert.deepEqual(enter([..."1024"],{events:[{}, {}, {[guard]:true}]}), []);
  }
  const reader = recognizer(true);
  reader.key({key:"1"},0);
  reader.key({key:"0"},10);
  reader.reset();
  assert.equal(reader.key({key:"2"},20),undefined);
  assert.equal(reader.key({key:"4"},30),undefined);
});

test("the cube has a single-use, time-limited handoff, independent of old progress", () => {
  const data = new Map();
  globalThis.sessionStorage = {
    setItem: (name, value) => data.set(name, value),
    getItem: name => data.get(name) ?? null,
    removeItem: name => data.delete(name),
  };
  data.set("zybc.trail.v1.guest","cube,relay,tree");
  assert.equal(receive("home"),false);
  carry("home");
  assert.equal(receive("home"),true);
  assert.equal(receive("home"),false);
  carry("robot");
  assert.equal(receive("home"),false);
  assert.equal(receive("robot"),false);
  data.set("zybc.cube.transfer",JSON.stringify(["robot",Date.now()-1]));
  assert.equal(receive("robot"),false);
  carry("robot");
  assert.equal(receive("robot"),true);
  assert.equal(receive("robot"),false);
  delete globalThis.sessionStorage;
  assert.doesNotThrow(() => carry("home"));
  assert.equal(receive("home"),false);
});

test("login and the robot finale have reproducible three-dimensional particles", () => {
  const { groups, edges } = createLoginGeometry();
  assert.equal(edges.length, 12);
  const points = groups.flatMap(g => g.points);
  assert.ok(points.length > 1000);
  for (const p of points) {
    for (const field of ["treeX", "treeY", "treeZ", "cubeX", "cubeY", "cubeZ", "scatterX", "scatterY"]) {
      assert.ok(Number.isFinite(p[field]));
    }
  }
  assert.deepEqual(createLoginGeometry().groups[0].points[0], groups[0].points[0]);
});
