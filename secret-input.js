// Match only these short sequences. Never buffer text from the page or its forms.
const arrows = { ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→" };
const snake = "↑↑↓↓←→←→ba";

export function recognizer(home) {
  const codes = home ? [snake, "1024"] : [snake];
  let prefix = "", last = 0;
  function reset() { prefix = ""; }
  function key(event, now) {
    if (now - last > 1600) reset();
    last = now;
    if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat
      || event.shiftKey || event.metaKey || event.getModifierState?.("AltGraph")) return reset();
    const value = event.key.toLowerCase();
    if (event.ctrlKey || event.altKey) {
      reset();
      if (home && event.ctrlKey && event.altKey && value === "j") return "sky";
      return;
    }
    const token = arrows[event.key] || value;
    if (!/^[0124ab↑↓←→]$/.test(token)) return reset();
    prefix += token;
    while (prefix && !codes.some(code => code.startsWith(prefix))) prefix = prefix.slice(1);
    if (codes.includes(prefix)) {
      const action = prefix === snake ? "snake" : "terminal";
      reset();
      return action;
    }
  }
  return { key, reset };
}

export function listenForKeys(actions) {
  const reader = recognizer(Boolean(actions.terminal));
  document.addEventListener("keydown", event => {
    if (document.hidden || event.target.isContentEditable || document.querySelector("dialog[open], .menu-open")
      || event.target.closest?.("input, textarea, select, [role=textbox], [role=searchbox], [role=combobox], [role=slider]")) {
      return reader.reset();
    }
    const action = reader.key(event, performance.now());
    if (action) {
      event.preventDefault();
      actions[action]();
    }
  });
  for (const type of ["focusin", "compositionstart", "pointerdown", "visibilitychange"]) {
    document.addEventListener(type, reader.reset, true);
  }
  window.addEventListener("blur", reader.reset);
}

// Native buttons turn every repeated Enter keydown into another click.
export function preventEnterRepeat(event) {
  if (event.key === "Enter" && event.repeat) event.preventDefault();
}

export function triple(element, action) {
  let count = 0, started = 0;
  function reset() { count = 0; }
  element.addEventListener("keydown", preventEnterRepeat);
  element.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0) return reset();
    const now = performance.now();
    if (now - started > 1600) reset();
    if (count === 0) started = now;
    if (++count === 3) {
      reset();
      action();
    }
  });
  element.addEventListener("blur", reset);
  element.addEventListener("pointercancel", reset);
}

export function hold(element, action) {
  let timer, start, heldKey;
  function cancel() {
    clearTimeout(timer);
    start = null;
    heldKey = null;
  }
  function arm(pointer, key = null) {
    cancel();
    start = pointer;
    heldKey = key;
    timer = setTimeout(() => { cancel(); action(); }, 1100);
  }
  element.addEventListener("pointerdown", e => {
    if (e.isPrimary && e.button === 0) arm({ x: e.clientX, y: e.clientY });
    else cancel();
  });
  element.addEventListener("pointermove", e => {
    if (start && Math.hypot(start.x - e.clientX, start.y - e.clientY) > 10) cancel();
  });
  element.addEventListener("contextmenu", e => e.preventDefault());
  element.addEventListener("keydown", e => {
    if (!e.repeat && (e.key === " " || e.key === "Enter")) arm(null, e.key);
  });
  // Focusing a key can scroll it out from under a stationary mouse.
  for (const type of ["pointercancel", "pointerleave", "pointerup"]) {
    element.addEventListener(type, () => { if (start) cancel(); });
  }
  element.addEventListener("keyup", e => { if (e.key === heldKey) cancel(); });
  element.addEventListener("blur", cancel);
  window.addEventListener("pagehide", cancel);
  window.addEventListener("blur", cancel);
  document.addEventListener("visibilitychange", cancel);
}

// Only the current tab carries a short-lived handoff between two consecutive pages.
const ticket = "zybc.cube.transfer";
export function carry(step) {
  try {
    if (step) sessionStorage.setItem(ticket, JSON.stringify([step, Date.now() + 600000]));
    else sessionStorage.removeItem(ticket);
  } catch { /* The page works with storage disabled. */ }
}

export function receive(step) {
  try {
    const data = sessionStorage.getItem(ticket);
    if (!data) return false;
    sessionStorage.removeItem(ticket);
    const [target, expiry] = JSON.parse(data);
    return target === step && Date.now() < expiry;
  } catch { return false; }
}
