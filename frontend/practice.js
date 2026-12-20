import { api } from "../api-client.js";

export function setupPractice(learning) {
  const choices = learning.querySelector(".learning-choices");
  const panel = learning.querySelector("#exercise");
  const task = panel.querySelector(".practice-task");
  const note = panel.querySelector(".answer-note");
  const visual = panel.querySelector(".practice-visual");
  const tools = panel.querySelector(".practice-tools");
  const next = panel.querySelector("[data-next-task]");
  const question = panel.querySelector("#practice-question");
  const topic = panel.querySelector(".practice-topic");
  const levels = ["", "入门", "进阶", "挑战"];
  let direction, current, revision = 0;

  function element(tag, style, text = "") {
    const node = document.createElement(tag);
    node.className = style;
    node.textContent = text;
    return node;
  }

  function button(text, style, click) {
    const control = element("button", style, text);
    control.type = "button";
    control.addEventListener("click", click);
    return control;
  }

  function message(text, state = "") {
    note.dataset.state = state;
    note.textContent = text;
    animateNavigation(note, "feedback");
  }

  function busy(value) {
    task.setAttribute("aria-busy", String(value));
    next.disabled = value;
    for (const control of task.querySelectorAll("button, input")) control.disabled = value;
  }

  function failed(error) {
    current = null;
    busy(false);
    visual.replaceChildren();
    tools.replaceChildren();
    question.textContent = "请重新载入这道题";
    next.textContent = "重新载入 ↻";
    message(error.message, "retry");
  }

  async function submit(answer, control) {
    if (!current || next.disabled) return;
    const ticket = revision;
    busy(true);
    try {
      const result = await api("/api/training/practice", {action:"answer", topic:direction, token:current.token, answer});
      if (revision !== ticket) return;
      busy(false);
      if (result.correct) {
        for (const item of task.querySelectorAll("button, input")) item.disabled = true;
        if (control) control.dataset.correct = "";
        next.textContent = result.level > current.level ? "进入" + levels[result.level] + " →" : "再练一道 →";
        const streak = result.streak > 1 ? "连对 " + result.streak + " 题！" : "答对了！";
        message(streak + result.feedback, "correct");
      } else {
        message(result.feedback, "retry");
        if (control?.matches("input")) control.select();
      }
    } catch (error) {
      if (revision === ticket) failed(error);
    }
  }

  function maze(q) {
    const board = element("div", "maze");
    board.style.setProperty("--columns", q.width);
    const path = [q.start];
    const count = element("span", "steps");
    function draw() {
      [...board.children].forEach((cell, i) => {
        cell.classList.toggle("on-route", path.includes(i));
        cell.classList.toggle("cursor", i === path.at(-1));
      });
      count.textContent = (path.length - 1) + " 步";
    }
    function walk(i) {
      if (next.disabled) return;
      const old = path.indexOf(i);
      if (old !== -1) {
        path.splice(old+1);
      } else {
        const last = path.at(-1);
        if (Math.abs(i % q.width - last % q.width) +
            Math.abs(Math.floor(i/q.width) - Math.floor(last/q.width)) !== 1) {
          message("一次只能走一格。请点蓝点旁边的空格。");
          return;
        }
        path.push(i);
      }
      draw();
      if (i === q.end) submit(path, board.children[i]);
    }
    for (let i = 0; i < q.width*q.height; i++) {
      const wall = q.walls.includes(i);
      const cell = wall ? element("span", "wall") : button("", "", () => walk(i));
      const label = i === q.start ? "起点" : i === q.end ? "终点" : wall ? "障碍" : "空格";
      cell.setAttribute("aria-label", `第${Math.floor(i/q.width)+1}行第${i%q.width+1}列，${label}`);
      if (i === q.start || i === q.end) cell.className = i === q.start ? "start" : "end";
      board.append(cell);
    }
    visual.append(board);
    tools.append(count, button("退一步", "text-action", () => walk(path.at(-2) ?? q.start)),
      button("重走", "text-action", () => walk(q.start)));
    draw();
    note.textContent = "点击相邻空格移动，灰色格子不能走。";
  }

  function arithmetic(q) {
    visual.append(element("strong", "number-tile", q.a), element("span", "math-and", "和"),
      element("strong", "number-tile", q.b));
    numberForm(q.operation === "gcd" ? "最大公约数" : q.times > 1 ? "秒数" : "最小公倍数");
    note.textContent = q.operation === "gcd" ? "想一想，哪个数能同时整除它们？"
      : q.times > 1 ? "数字的单位是秒。起始时刻不计入次数。" : "找能被这两个数同时整除的最小正整数。";
  }

  function numberForm(label) {
    const form = element("form", "number-answer");
    const input = element("input", "");
    input.inputMode = "numeric";
    input.required = true;
    input.pattern = "[0-9]{1,5}";
    input.maxLength = 5;
    input.placeholder = "输入" + label;
    input.setAttribute("aria-label", label);
    form.append(input, element("button", "check-answer", "验证"));
    form.addEventListener("submit", event => {
      event.preventDefault();
      submit(Number(input.value), input);
    });
    tools.append(form);
  }

  function binary(q) {
    const row = element("div", "binary-row");
    const trace = element("span", "steps");
    const picks = [];
    const instructions = "按行从左到右读数，偶数取左中点。找到目标或区间为空时验证。";
    row.style.setProperty("--columns", q.numbers.length === 9 ? 3 : q.numbers.length === 12 ? 4 : 5);
    function redraw() {
      if (note.dataset.state === "retry") {
        note.dataset.state = "";
        note.textContent = instructions;
      }
      [...row.children].forEach((cell,i) => {
        const step = picks.indexOf(q.numbers[i]);
        cell.setAttribute("aria-pressed", String(step !== -1));
        if (step !== -1) cell.dataset.step = step + 1;
        else delete cell.dataset.step;
      });
      trace.textContent = picks.length ? picks.join(" → ") : "目标 " + q.target;
    }
    for (const number of q.numbers) {
      const cell = button(number, "", () => {
        const old = picks.indexOf(number);
        if (old === -1) picks.push(number);
        else picks.splice(old);
        redraw();
      });
      row.append(cell);
    }
    redraw();
    visual.append(row);
    const check = button("验证顺序", "check-order", () => {
      if (!picks.length) return message("先选择第一轮检查的中点。");
      submit(picks, check);
    });
    tools.append(trace, button("撤回", "text-action", () => { picks.pop(); redraw(); }), check);
    note.textContent = instructions;
  }

  function robot(q) {
    const row = element("div", "tray-row");
    row.style.setProperty("--columns", q.slots.length === 4 ? 4 : 3);
    q.slots.forEach((slot, index) => {
      const i = index + 1;
      const taken = q.taken.includes(i);
      const tray = button("", taken ? "taken" : "", () => submit(i, tray));
      const distance = slot.back ? slot.out + "+" + slot.back : slot.out;
      tray.append(element("small", "", i + " 号"),
        element("strong", "", taken ? "占用" : slot.capacity + " kg"),
        element("span", "", taken ? "—" : distance + " m"));
      row.append(tray);
    });
    visual.append(row);
    const stop = button("停止抓取", "stop-robot", () => submit(0, stop));
    tools.append(stop);
    note.textContent = "托盘标有承重和路程。并列选编号小的，无合适空位就停止。";
  }

  // Each submission carries only the chosen positions or a single number.
  function multi(q) {
    const selected = new Set();
    const board = element("div", "pick-board " + q.kind);
    const count = element("span", "steps");
    const isLight = q.kind === "lights";
    count.setAttribute("role", "status");
    const isPack = q.kind === "pack";
    const size = isLight ? 9 : isPack ? q.items.length : q.sessions.length;
    const help = isLight ? "点击会切换这盏灯和上下左右的灯，再点可撤销。"
      : isPack ? "每件限选一次，点选后查看总重量和分数。" : "结束时可直接参加下一场，再点可取消选择。";

    function draw() {
      const lit = new Set(q.lit);
      let weight = 0, score = 0;
      for (const i of selected) {
        if (isLight) {
          for (let j = 0; j < 9; j++) {
            if (Math.abs(i % 3 - j % 3) + Math.abs(Math.floor(i/3) - Math.floor(j/3)) <= 1) {
              if (lit.has(j)) lit.delete(j);
              else lit.add(j);
            }
          }
        } else if (isPack) {
          weight += q.items[i][0];
          score += q.items[i][1];
        }
      }
      [...board.children].forEach((cell, i) => {
        cell.setAttribute("aria-pressed", String(selected.has(i)));
        if (isLight) {
          cell.classList.toggle("lit", lit.has(i));
          cell.setAttribute("aria-label", `第${Math.floor(i/3)+1}行第${i%3+1}列，${lit.has(i) ? "亮" : "灭"}`);
        }
      });
      count.textContent = isLight ? `已按 ${selected.size} / ${q.moves}` : isPack
        ? `${weight}/${q.limit} kg · ${score} 分` : `已选 ${selected.size} 场`;
      count.classList.toggle("is-error", isPack && weight > q.limit);
      note.textContent = help;
      note.dataset.state = "";
    }

    for (let i = 0; i < size; i++) {
      const cell = button("", "", () => {
        if (selected.has(i)) selected.delete(i);
        else if (isLight && selected.size >= q.moves) return message("次数已用完。再按一次带勾的灯，先撤销一步。");
        else selected.add(i);
        draw();
      });
      if (isLight) {
        cell.innerHTML = '<svg viewBox="0 0 28 28" aria-hidden="true"><path d="M10 20c0-4-4-4-4-10a8 8 0 0 1 16 0c0 6-4 6-4 10Z"/><path d="M11 23h6m-4 3h2M14 19v-6l-3-3m3 3 3-3"/></svg>';
      } else if (isPack) {
        const [kg, points] = q.items[i];
        cell.append(element("small", "", String.fromCharCode(65+i) + " · " + kg + " kg"), element("b", "", points + " 分"));
      } else {
        const [start, end] = q.sessions[i];
        const line = element("span", "slot-line");
        const bar = element("span", "slot-period");
        bar.style.gridColumn = (start-7) + " / " + (end-7);
        line.append(bar);
        cell.append(element("span", "", start + "–" + end + " 时"), line);
      }
      board.append(cell);
    }
    const check = button("验证", "check-order", () => {
      if (!selected.size) return message("请先在上方做出选择。");
      submit([...selected], check);
    });
    visual.append(board);
    tools.append(count, button("重置", "text-action", () => { selected.clear(); draw(); }), check);
    draw();
  }

  function trace(q) {
    visual.append(element("pre", "code-puzzle", q.code));
    numberForm("程序输出的整数");
    note.textContent = "逐轮跟踪 x 的值，输入最后打印的整数。";
  }

  function bits(q) {
    const row = element("div", "bit-row");
    const help = q.mask ? "异或时，两位相同得 0，不同得 1。" : "点击 0 或 1，所有开启的位权相加就是这个数。";
    let value = 0;
    for (let n = q.width-1; n >= 0; n--) {
      const weight = 2 ** n;
      const digit = element("b", "", "0");
      const cell = button("", "", () => {
        value ^= weight;
        const on = Boolean(value & weight);
        cell.setAttribute("aria-pressed", String(on));
        digit.textContent = on ? "1" : "0";
        note.dataset.state = "";
        note.textContent = help;
      });
      cell.setAttribute("aria-pressed", "false");
      cell.setAttribute("aria-label", "位权 " + weight);
      cell.append(element("small", "", weight), digit);
      row.append(cell);
    }
    const check = button("验证", "check-order", () => submit(value, check));
    visual.append(row);
    tools.append(check);
    note.textContent = help;
  }

  function slidingWindow(q) {
    const bars = element("div", "day-bars");
    const range = element("span", "steps");
    const help = "柱顶是题数，底部是第几天。点选第一天，看高亮区间。";
    let start = null;
    q.values.forEach((n, i) => {
      const valid = i + q.span <= q.values.length;
      const cell = valid ? button("", "", () => {
        start = i;
        [...bars.children].forEach((bar, j) => {
          bar.classList.toggle("in-range", i <= j && j < i + q.span);
          if (bar.matches("button")) bar.setAttribute("aria-pressed", String(j === i));
        });
        range.textContent = `第 ${i+1}–${i+q.span} 天`;
        note.dataset.state = "";
        note.textContent = help;
      }) : element("span", "");
      const column = element("i", "");
      column.style.height = n * 7 + "px";
      if (valid) cell.setAttribute("aria-pressed", "false");
      cell.append(element("b", "", n), column, element("small", "", i+1));
      cell.setAttribute("aria-label", `第 ${i+1} 天，${n} 题`);
      bars.append(cell);
    });
    const check = button("验证", "check-order", () => {
      if (start === null) return message("先点击柱子，选出连续区间的第一天。");
      submit(start, check);
    });
    visual.append(bars);
    tools.append(range, check);
    note.textContent = help;
  }

  function vote(q) {
    const plot = element("div", "vote-map");
    for (const [x,y,type] of [...q.points, [0,0,2]]) {
      const dot = element("span", ["circle","square","star"][type], ["●","■","★"][type]);
      dot.style.gridColumn = 4 + x;
      dot.style.gridRow = 4 - y;
      dot.title = ["圆点","方块","星标"][type] + ` (${x}, ${y})`;
      dot.setAttribute("role", "img");
      dot.setAttribute("aria-label", dot.title);
      plot.append(dot);
    }
    for (const [i,label] of ["● 圆点","■ 方块"].entries()) {
      const choice = button(label, i ? "vote-square" : "vote-circle", () => submit(i, choice));
      tools.append(choice);
    }
    visual.append(plot);
    note.textContent = "每格边长相同，按直线距离比较。星标本身不投票。";
  }

  function route(q) {
    const demo = element("div", "route-puzzle");
    const line = q.commands.map(([turn, n]) => (turn === 0 ? "前进" : turn < 0 ? "左转走" : "右转走") + n);
    const instructions = element("strong", "");
    for (const step of line) instructions.append(element("span", "", step));
    demo.append(instructions);
    const board = element("div", "route-map");
    for (let i = 0; i < 25; i++) {
      const cell = button(i === q.start ? "↑" : "", "", () => submit(i, cell));
      cell.setAttribute("aria-label", `第 ${Math.floor(i/5)+1} 行第 ${i%5+1} 列` + (i === q.start ? "，起点朝上" : ""));
      if (i === q.start) cell.classList.add("origin");
      board.append(cell);
    }
    demo.append(board);
    visual.append(demo);
    note.textContent = "每次左右转 90°，再按数字前进对应的格数。";
  }

  const render = {
    featured:maze, intro:arithmetic, contest:binary, ai:robot,
    lights:multi, pack:multi, schedule:multi, trace, bits, window:slidingWindow, vote, route,
  };

  async function load(key, another = false) {
    const ticket = ++revision;
    const token = another && current ? current.token : null;
    direction = key;
    topic.value = key;
    for (const tab of choices.querySelectorAll("button")) tab.setAttribute("aria-pressed", String(tab.dataset.direction === key));
    for (const set of learning.querySelectorAll("[data-stories]")) {
      const changed = set.hidden && set.dataset.stories === key;
      set.hidden = set.dataset.stories !== key;
      if (changed) animateNavigation(set, "feedback");
    }
    busy(true);
    try {
      const q = await api("/api/training/practice", {action:token ? "next" : "open", topic:key, token});
      if (ticket !== revision) return;
      current = q;
      for (const option of topic.options) {
        if (!option.dataset.label) option.dataset.label = option.textContent;
        option.textContent = option.selected ? q.topic + " · " + levels[q.level] : option.dataset.label;
      }
      question.textContent = q.prompt;
      visual.replaceChildren();
      tools.replaceChildren();
      note.dataset.state = "";
      next.textContent = "换一道 ↻";
      render[q.kind || key](q);
      tools.append(button("提示", "text-action hint", () => message(q.hint)));
      busy(false);
      animateNavigation(task, "feedback");
    } catch (error) {
      if (ticket === revision) failed(error);
    }
  }

  topic.addEventListener("change", () => load(topic.value));
  for (const tab of choices.querySelectorAll("[data-direction]")) {
    tab.addEventListener("click", () => {
      if (direction !== tab.dataset.direction || !current) load(tab.dataset.direction);
    });
  }
  next.addEventListener("click", async () => {
    await load(direction, true);
    panel.focus({preventScroll:true});
    panel.scrollIntoView({block:"nearest"});
  });
  document.querySelector("[data-begin]").addEventListener("click", event => {
    if (isPrimaryActivation(event)) load("intro");
  });
  choices.hidden = false;
  load("featured");
}
