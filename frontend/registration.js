import { api } from "../api-client.js";
import { statusMessage } from "../community-ui.js";

export function setupVerification(form, status) {
  const { username, contact, code } = form.elements;
  const group = form.querySelector("#account-verification");
  const send = form.querySelector("#send-code");
  const hint = form.querySelector("#delivery-hint");
  const simulated = "simulated" in document.body.dataset;
  // Keep delivery metadata in this page only. Changing steps must not reset the cooldown.
  const deliveries = new Map();
  let revision = 0;
  let sending = false;
  let timer;
  let expiry;

  const recipient = () => contact.value.trim().toLowerCase();
  const account = () => username.value.trim().toLowerCase();
  const details = () => ({
    contact: contact.value.trim(), code: code.value, verificationId: deliveries.get(recipient())?.id,
  });
  function countdown() {
    clearTimeout(timer);
    const seconds = Math.ceil(((deliveries.get(recipient())?.retryAt || 0) - Date.now()) / 1000);
    send.disabled = sending || seconds > 0;
    send.textContent = sending ? "发送中…" : seconds > 0 ? seconds + " 秒后重发" : "发送验证码";
    if (seconds > 0 && !group.hidden) timer = setTimeout(countdown, 1000);
  }

  function showDelivery() {
    clearTimeout(expiry);
    const last = deliveries.get(recipient());
    if (!last) {
      hint.textContent = simulated ? "本机模拟收信，可使用 demo@example.test。" : "验证码 5 分钟内有效，请勿转发。";
      return;
    }
    const remaining = last.expiresAt - Date.now();
    if (remaining <= 0) {
      hint.textContent = "验证码已过期，请重新获取。";
      return;
    }
    if (last.account !== account()) {
      hint.textContent = "用户名已改变。请改回原用户名，或为当前用户名重新获取验证码。";
      return;
    }
    const label = document.createElement("strong");
    label.textContent = last.demoCode || last.batch || "最新邮件";
    hint.replaceChildren(last.demoCode ? "模拟邮件 " : last.batch ? "请核对邮件批次 " : "请使用",
      label, "，验证码 5 分钟内有效。重发成功后旧码失效。");
    expiry = setTimeout(showDelivery, remaining);
  }

  function ready() {
    const last = deliveries.get(recipient());
    if (last && last.account !== account()) {
      showDelivery();
      statusMessage(status, "当前用户名与发信时不同，无法使用之前的验证码。", true);
      return false;
    }
    return !sending;
  }

  function resetCode() {
    revision++;
    code.value = "";
    showDelivery();
    statusMessage(status, "");
    countdown();
  }

  contact.addEventListener("input", resetCode);
  code.addEventListener("input", () => statusMessage(status, ""));
  send.addEventListener("click", async () => {
    if (sending || !contact.reportValidity()) return;
    const key = recipient();
    const owner = account();
    clearTimeout(expiry);
    statusMessage(status, "");
    const request = revision;
    sending = true;
    countdown();
    hint.textContent = simulated ? "正在模拟投递…" : "正在发送…";
    try {
      const result = await api("/api/register", {
        action: "send-code", username: username.value, contact: contact.value.trim(),
      });
      deliveries.set(key, {
        account: owner, id: result.verificationId, batch: result.batch,
        retryAt: Date.now() + result.retryAfter * 1000,
        expiresAt: Date.now() + (result.expiresIn ?? 300) * 1000,
        demoCode: simulated ? result.demoCode : undefined,
      });
      if (request !== revision) return;
      code.value = "";
      code.focus();
    } catch (error) {
      if (request !== revision) return;
      statusMessage(status, error.message, true);
    } finally {
      sending = false;
      showDelivery();
      countdown();
    }
  });

  function show(active) {
    group.hidden = group.disabled = !active;
    contact.value = "";
    resetCode();
    if (active) contact.focus();
  }

  return { show, details, ready, get active() { return !group.hidden; } };
}
