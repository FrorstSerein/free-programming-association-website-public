const blockNames = {
  blue_cube: "蓝色方块",
  green_cube: "绿色方块"
};

const grabBlueCube = {
  status: "plan",
  actions: [
    { skill: "pick", object_id: "blue_cube" },
    { skill: "place", target_id: "right_tray" }
  ]
};

const clearTrayExample = {
  instruction: "把蓝色方块放进右侧托盘。",
  slots: { slot_a: "blue_cube", slot_b: null, right_tray: null },
  reply: grabBlueCube
};

const examples = {
  clear: clearTrayExample,
  occupied: {
    ...clearTrayExample,
    slots: { ...clearTrayExample.slots, right_tray: "green_cube" }
  },
  slipped: { ...clearTrayExample, graspFails: true },
  ambiguous: {
    instruction: "把那个方块放进右侧托盘。",
    slots: { slot_a: "blue_cube", slot_b: "green_cube", right_tray: null },
    reply: { status: "clarify", question: "要搬蓝色方块，还是绿色方块？" }
  }
};

function validatePlan(reply, scene) {
  if (reply.status !== "plan" || !Array.isArray(reply.actions) || reply.actions.length !== 2) {
    return { error: "需要一组先抓取、后放置的技能计划。" };
  }

  const [pick, place] = reply.actions;
  if (pick?.skill !== "pick" || place?.skill !== "place" || place.target_id !== "right_tray") {
    return { error: "计划包含当前原型无法执行的技能或目标。" };
  }

  const from = ["slot_a", "slot_b"].find((slot) => scene[slot] && scene[slot] === pick.object_id);
  if (!from) return { error: "两个取料位都没有找到计划指定的方块。" };
  if (scene.gripper || scene.gripper_closed) return { error: "夹爪需要张开且为空，请重新检查状态。" };

  const occupant = scene[place.target_id];
  if (occupant) {
    return { error: `右侧托盘已有${blockNames[occupant]}，本次抓放在抓取前停止。` };
  }

  return { from, to: place.target_id, object: pick.object_id };
}

function setupRobotDemo(demo) {
  const picker = demo.querySelector("[data-robot-case]");
  const command = demo.querySelector("[data-robot-command]");
  const next = demo.querySelector("[data-robot-next]");
  const reset = demo.querySelector("[data-robot-reset]");
  const status = demo.querySelector("[data-robot-status]");
  const cells = demo.querySelectorAll("[data-robot-cell]");
  const jaw = demo.querySelector("[data-robot-jaw]");
  const board = demo.querySelector("[data-robot-board]");
  const arm = demo.querySelector("[data-robot-arm]");
  const cubes = board.querySelectorAll("[data-robot-cube]");
  const phases = [...demo.querySelectorAll("[data-robot-phase]")];
  const planList = demo.querySelector("[data-robot-plan-list]");
  const planNote = demo.querySelector("[data-robot-plan-note]");
  const question = demo.querySelector("[data-robot-question]");
  const planOutput = demo.querySelector("[data-robot-plan]");
  const observation = demo.querySelector("[data-robot-observation]");
  const stepLabels = {
    check: "校验计划",
    pick: "执行抓取",
    place: "执行放置",
    moving: "放置中…",
    verify: "复查结果",
    done: "已完成",
    stopped: "已停止"
  };

  let example;
  let scene;
  let transfer;
  let step;
  let revision = 0;

  function renderScene() {
    for (const cell of cells) {
      const block = scene[cell.dataset.robotCell];
      cell.textContent = blockNames[block] || "空";
    }
    const destination = transfer?.to;
    const placed = step === "moving" || Boolean(destination && scene[destination] === transfer.object);
    const source = transfer?.from ?? "slot_a";
    const lane = placed ? destination : source;
    const positions = Object.entries(scene);
    arm.dataset.lane = lane;
    for (const cube of cubes) {
      const location = positions.find(([, object]) => object === cube.dataset.robotCube)?.[0];
      const held = location === "gripper";
      cube.hidden = !location;
      cube.dataset.lane = held ? lane : location ?? "";
      cube.toggleAttribute("data-held", held && step !== "moving");
    }
    board.toggleAttribute("data-closed", scene.gripper_closed && step !== "moving");
    board.toggleAttribute("data-placed", placed);
    board.toggleAttribute("data-motion", step !== "check");
    jaw.textContent = scene.gripper_closed ? "已闭合" : "已张开";
    observation.textContent = JSON.stringify(scene, null, 2);
  }

  function renderPlan(reply) {
    const needsClarification = reply.status === "clarify";
    planList.hidden = planNote.hidden = needsClarification;
    question.hidden = !needsClarification;
    planOutput.textContent = JSON.stringify(reply, null, 2);
    if (needsClarification) {
      question.textContent = `需要澄清。${reply.question}`;
      return;
    }
    planList.replaceChildren(...reply.actions.map((action) => {
      const isPick = action.skill === "pick";
      const id = isPick ? action.object_id : action.target_id;
      const item = document.createElement("li");
      const label = document.createElement("strong");
      const code = document.createElement("code");
      label.textContent = isPick ? `抓取${blockNames[id]}` : "放进右侧托盘";
      code.textContent = `${action.skill}(${id})`;
      item.append(label, code);
      return item;
    }));
  }

  function showStep(nextStep, message) {
    const activeStep = nextStep === "stopped" ? step : nextStep === "moving" ? "place" : nextStep;
    const activeIndex = activeStep === "done" ? phases.length :
      phases.findIndex((phase) => phase.dataset.robotPhase === activeStep);
    for (const [index, phase] of phases.entries()) {
      phase.toggleAttribute("data-complete", index < activeIndex);
      phase.setAttribute("aria-current", index === activeIndex ? "step" : "false");
    }
    step = nextStep;
    demo.dataset.robotState = step;
    renderScene();
    next.textContent = stepLabels[step];
    const hadFocus = document.activeElement === next;
    next.disabled = step === "done" || step === "stopped";
    next.setAttribute("aria-disabled", String(next.disabled || step === "moving"));
    status.textContent = message;
    if (next.disabled && hadFocus) reset.focus({ preventScroll: true });
  }

  function resetScene() {
    revision += 1;
    example = examples[picker.value];
    scene = { gripper: null, gripper_closed: false, ...example.slots };
    transfer = undefined;
    command.textContent = example.instruction;
    renderPlan(example.reply);
    showStep("check", "场景已就绪。点击「校验计划」，查看机器人能否执行。");
  }

  async function advance() {
    if (step === "check") {
      if (example.reply.status === "clarify") {
        showStep("stopped", `需要澄清。${example.reply.question} 桌面和夹爪保持原状。`);
        return;
      }
      transfer = validatePlan(example.reply, scene);
      if (transfer.error) {
        showStep("stopped", transfer.error);
        return;
      }
      showStep("pick", "校验通过。找到了目标方块，夹爪和目标托盘均为空。");
    } else if (step === "pick") {
      scene.gripper_closed = true;
      if (!example.graspFails) {
        scene.gripper = scene[transfer.from];
        scene[transfer.from] = null;
      }
      if (scene.gripper !== transfer.object) {
        showStep("stopped", `夹爪已闭合，未确认夹到${blockNames[transfer.object]}。抓取失败，停止放置并等待重新观察。`);
        return;
      }
      showStep("place", `确认夹爪已抓住${blockNames[scene.gripper]}，对应取料位已空。`);
    } else if (step === "place") {
      const current = revision;
      showStep("moving", "正在将方块移到右侧托盘。");
      // Read the actual CSS transitions, including the delayed drop. Reduced motion has none.
      const moves = board.getAnimations?.({ subtree: true }) || [];
      if (moves.length) await Promise.allSettled(moves.map((animation) => animation.finished));
      if (revision !== current || step !== "moving") return;
      scene[transfer.to] = scene.gripper;
      scene.gripper = null;
      scene.gripper_closed = false;
      showStep("verify", "夹爪已松开。重新读取托盘与夹爪，确认任务结果。");
    } else if (step === "verify") {
      const observedObject = scene[transfer.to];
      if (observedObject === transfer.object && scene.gripper === null && !scene.gripper_closed) {
        showStep("done", `复查通过。${blockNames[observedObject]}在右侧托盘，夹爪为空。`);
        board.dispatchEvent(new Event("club:delivered", { bubbles: true }));
      } else {
        showStep("stopped", "复查失败。请重新观察右侧托盘和夹爪状态。");
      }
    }
  }

  picker.addEventListener("change", resetScene);
  reset.addEventListener("click", resetScene);
  next.addEventListener("click", advance);
  picker.disabled = reset.disabled = false;
  resetScene();
}

const demo = document.querySelector("[data-robot-demo]");
if (demo) setupRobotDemo(demo);

for (const prompt of document.querySelectorAll(".agi-robot-build blockquote")) {
  const heading = prompt.previousElementSibling;
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "agi-copy-prompt";
  copy.textContent = "复制提示词";
  copy.setAttribute("aria-live", "polite");
  let resetLabel;
  copy.addEventListener("click", async () => {
    clearTimeout(resetLabel);
    const text = Array.from(prompt.children, line => line.textContent.trim()).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      copy.textContent = "已复制";
    } catch {
      window.getSelection()?.selectAllChildren(prompt);
      copy.textContent = "请手动复制";
    }
    resetLabel = setTimeout(() => { copy.textContent = "复制提示词"; }, 2500);
  });
  heading.append(copy);
}
