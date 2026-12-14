import { api } from "../api-client.js";
import { statusMessage } from "../community-ui.js";

export function setupVerification(form, status) {
  const { username, contact, code } = form.elements;
  const group = form.querySelector("#account-verification");
  const send = form.querySelector("#send-code");
  const hint = form.querySelector("#delivery-hint");
  const simulated = "simulated" in document.body.dataset;
  const cooldowns = new Map();
  let revision = 0;
  let sending = false;
  let timer;

  const recipient = () => contact.value.trim().toLowerCase();
  const details = () => ({ contact: contact.value.trim(), code: code.value });
  function countdown() {
    clearTimeout(timer);
    const seconds = Math.ceil(((cooldowns.get(recipient()) || 0) - Date.now()) / 1000);
    send.disabled = sending || seconds > 0;
    send.textContent = sending ? "发送中…" : seconds > 0 ? seconds + " 秒后重发" : "发送验证码";
    if (seconds > 0 && !group.hidden) timer = setTimeout(countdown, 1000);
  }

  function resetCode() {
    revision++;
    code.value = "";
    hint.textContent = simulated ? "本机模拟收信，可使用 demo@example.test。" : "验证码 5 分钟内有效，请勿转发。";
    statusMessage(status, "");
    countdown();
  }

  contact.addEventListener("input", resetCode);
  code.addEventListener("input", () => statusMessage(status, ""));
  send.addEventListener("click", async () => {
    if (sending || !contact.reportValidity()) return;
    const key = recipient();
    resetCode();
    const request = revision;
    sending = true;
    countdown();
    hint.textContent = simulated ? "正在模拟投递…" : "正在发送…";
    try {
      const result = await api("/api/register", {
        action: "send-code", username: username.value, contact: contact.value.trim(),
      });
      cooldowns.set(key, Date.now() + result.retryAfter * 1000);
      if (request !== revision) return;
      if (simulated && result.demoCode) {
        const digits = document.createElement("strong");
        digits.textContent = result.demoCode;
        hint.replaceChildren("模拟邮件 ", digits, " · 5 分钟内有效");
      } else {
        hint.textContent = "验证码已发送，请在 5 分钟内查收并填写。";
      }
      code.focus();
    } catch (error) {
      if (request !== revision) return;
      hint.textContent = "";
      statusMessage(status, error.message, true);
    } finally {
      sending = false;
      countdown();
    }
  });

  function show(active) {
    group.hidden = group.disabled = !active;
    contact.value = "";
    resetCode();
    if (active) contact.focus();
  }

  return { show, details, get active() { return !group.hidden; }, get sending() { return sending; } };
}
