import { api } from "./api-client.js";
import { setupFeatured } from "./frontend/featured.js";
import { setupVerification } from "./frontend/registration.js";
import { statusMessage } from "./community-ui.js";

function setupAccount() {
  const form = document.getElementById("account-form");
  const status = document.getElementById("account-status");
  const title = document.getElementById("account-title");
  const modes = document.querySelector(".account-modes");
  const panel = document.querySelector(".login-panel-content");
  const [loginLink, registerLink] = modes.querySelectorAll("a");
  const returnPage = document.body.dataset.returnPage;
  if (returnPage) {
    for (const link of [loginLink, registerLink]) {
      const url = new URL(link.href);
      url.searchParams.set("next", returnPage.slice(1));
      url.hash = location.hash;
      link.href = url.href;
    }
  }
  const submit = form.querySelector('button[type="submit"]');
  const passwordToggles = form.querySelectorAll(".account-password-toggle");
  const { username, password, confirmPassword } = form.elements;
  const credentials = form.querySelector("#account-credentials");
  const step = document.getElementById("account-step");
  const back = form.querySelector("#edit-credentials");
  const verification = setupVerification(form, status);
  const fields = [[username, 3], [password, 8]].map(([input, minLength]) => ({
    input,
    hint: document.getElementById(`${input.id}-hint`),
    minLength,
  }));
  let registering;
  let modeRevision = 0;
  const submitLabel = () => !registering ? "登录" : verification.active ? "验证并注册" : "下一步";

  function setPasswordVisibility(toggle, visible) {
    const field = document.getElementById(toggle.getAttribute("aria-controls"));
    field.type = visible ? "text" : "password";
    toggle.textContent = visible ? "隐藏密码" : "显示密码";
  }

  function setStep(verifying) {
    for (const toggle of passwordToggles) setPasswordVisibility(toggle, false);
    credentials.hidden = credentials.disabled = verifying;
    back.hidden = !verifying;
    step.hidden = !registering;
    step.textContent = verifying ? "2 / 2" : "1 / 2";
    verification.show(verifying);
    if (!submit.disabled) submit.textContent = submitLabel();
  }

  function setSubmitting(submitting) {
    submit.disabled = submitting;
    back.disabled = submitting;
    if (verification.active) form.querySelector("#account-verification").disabled = submitting;
    for (const link of [loginLink, registerLink]) {
      if (submitting) link.setAttribute("aria-disabled", "true");
      else link.removeAttribute("aria-disabled");
    }
  }

  function setMode(nextRegistering) {
    nextRegistering = nextRegistering && !registerLink.hidden;
    if (registering === nextRegistering) return;
    const changingMode = registering !== undefined;
    if (changingMode) {
      password.value = confirmPassword.value = "";
    }
    registering = nextRegistering;
    modeRevision += 1;
    document.body.classList.toggle("is-registering", registering);
    const heading = registering
      ? ("production" in document.body.dataset ? "会员注册" : "注册演示账号")
      : "会员登录";
    title.textContent = heading;
    document.title = `${heading} · 自由编程协会`;
    const [active, inactive] = registering ? [registerLink, loginLink] : [loginLink, registerLink];
    active.setAttribute("aria-current", "page");
    inactive.removeAttribute("aria-current");
    password.autocomplete = registering ? "new-password" : "current-password";
    form.querySelector("#confirm-field").hidden = confirmPassword.disabled = !registering;
    for (const { input, hint, minLength } of fields) {
      hint.hidden = !registering;
      if (registering) {
        input.minLength = minLength;
        input.setAttribute("aria-describedby", hint.id);
      } else {
        input.removeAttribute("minlength");
        input.removeAttribute("aria-describedby");
      }
    }
    setStep(false);
    if (changingMode) animateNavigation(panel);
  }

  const syncMode = () => setMode(new URLSearchParams(location.search).get("mode") === "register");
  syncMode();
  if (!registering && new URLSearchParams(location.search).get("expired") === "1") {
    statusMessage(status, "登录已失效，请重新登录。普通会员在其他设备登录后，本设备会自动退出。", true);
  }
  window.addEventListener("popstate", syncMode);
  modes.addEventListener("click", (event) => {
    if (event.defaultPrevented || !isPrimaryActivation(event)) return;
    const link = event.target.closest("a");
    if (!link) return;
    const nextRegistering = link === registerLink;
    if (submit.disabled || registering === nextRegistering) {
      event.preventDefault();
      return;
    }
    try {
      history.pushState(null, "", link.href);
    } catch {
      return;
    }
    event.preventDefault();
    setMode(nextRegistering);
  });

  for (const toggle of passwordToggles) {
    toggle.hidden = false;
    const field = document.getElementById(toggle.getAttribute("aria-controls"));
    toggle.addEventListener("click", () => {
      setPasswordVisibility(toggle, field.type === "password");
      animateNavigation(field, "feedback");
    });
    field.addEventListener("input", () => {
      if (registering) statusMessage(status, "");
    });
  }
  back.addEventListener("click", () => {
    setStep(false);
    username.focus();
    animateNavigation(panel);
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    if (registering && !verification.active) {
      if (!/^[a-zA-Z0-9_\-\u4e00-\u9fff]{3,24}$/.test(username.value.trim())) {
        statusMessage(status, "请按提示填写用户名。", true);
        username.focus();
        return;
      }
      if (Array.from(password.value).length < password.minLength) {
        statusMessage(status, "密码至少需要 8 个字符。", true);
        password.focus();
        return;
      }
      if (password.value !== confirmPassword.value) {
        statusMessage(status, "两次输入的密码不一致，请重新确认。", true);
        confirmPassword.focus();
        return;
      }
      setStep(true);
      animateNavigation(panel);
      return;
    }
    if (registering && !verification.ready()) return;
    const submittedMode = registering;
    const submittedRevision = modeRevision;
    for (const toggle of passwordToggles) setPasswordVisibility(toggle, false);
    setSubmitting(true);
    submit.textContent = submittedMode ? "注册中…" : "登录中…";
    statusMessage(status, "");
    try {
      const { user } = await api(submittedMode ? "/api/register" : "/api/login", {
        username: username.value,
        password: password.value,
        ...(submittedMode && { confirmPassword: confirmPassword.value, ...verification.details() }),
      });
      const allowed = returnPage && (returnPage !== "/admin.html" || user.role === "admin");
      location.replace(user.pending ? "index.html#members" : allowed ? returnPage + location.hash : "member.html");
    } catch (error) {
      setSubmitting(false);
      if (modeRevision === submittedRevision) statusMessage(status, error.message, true);
      submit.textContent = submitLabel();
    }
  });
}

const communityPage = document.body.dataset.page;
if (communityPage === "login") {
  setupAccount();
  import("./login-scene.js").then(({ setupLoginScene }) => setupLoginScene());
}
if (communityPage === "featured") setupFeatured();
