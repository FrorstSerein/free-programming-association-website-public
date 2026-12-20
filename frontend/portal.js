import { createApp } from "vue";
import { api, returnToLogin } from "../api-client.js";
import { statusMessage } from "../community-ui.js";
import CompetitionAdmin from "./CompetitionAdmin.vue";
import AccountAdmin from "./AccountAdmin.vue";
import AdminPanel from "./AdminPanel.vue";
import MemberFeed from "./MemberFeed.vue";
import PublishEditor from "./PublishEditor.vue";
import SiteContentAdmin from "./SiteContentAdmin.vue";

function setupLogout() {
  const button = document.querySelector("[data-logout]");
  const status = document.querySelector("[data-session-status]");
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await api("/api/logout", {});
      location.replace("login.html");
    } catch (error) {
      statusMessage(status, error.message, true);
      button.disabled = false;
    }
  });
}

async function setupMember() {
  const tabs = [...document.querySelectorAll("[data-workspace]")];
  const panels = [...document.querySelectorAll("[data-panel]")];
  const search = document.querySelector(".member-search input");
  const compose = document.querySelector("[data-compose]");
  const published = document.querySelector("[data-published]");
  const feeds = new Map();
  const labels = {
    forum: ["搜索帖子", "发帖子"], works: ["搜索作品", "分享作品"],
    resources: ["搜索资料", "上传资料"], mine: ["搜索我的发布", "发帖子"],
  };
  let active;
  let searchTimer;

  function select(page, reset = false) {
    if (page === active && !reset) return;
    clearTimeout(searchTimer);
    published.hidden = true;
    for (const tab of tabs) {
      if (tab.dataset.workspace === page) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    for (const panel of panels) panel.hidden = panel.dataset.panel !== page;
    active = page;
    if (!feeds.has(page)) {
      const list = document.querySelector(`[data-panel="${page}"] > div`);
      feeds.set(page, createApp(MemberFeed, { workspace: page }).mount(list));
    }
    const feed = feeds.get(page);
    const loaded = feed.activate(reset);
    search.value = feed.query;
    search.placeholder = labels[page][0];
    search.setAttribute("aria-label", search.placeholder);
    compose.querySelector("span").textContent = labels[page][1];
    return loaded;
  }

  function openEditor(kind) {
    const form = document.getElementById(kind + "-form");
    const dialog = form.closest("dialog");
    if (dialog.open) return;
    published.hidden = true;
    const { title, body, category } = form.elements;
    // A default from a previous tab is not a draft. Keep manual choices and attachments.
    if ((!category.value || category.value === form.dataset.prefill) &&
        !title.value && !body.value && !form.querySelector("[data-selected-attachment]")) {
      category.value = active === "works" ? "项目实践" : feeds.get(active).category;
      form.dataset.prefill = category.value;
    }
    dialog.showModal();
    (category.value ? title : category).focus();
  }

  for (const form of document.querySelectorAll("[data-publish]")) {
    const kind = form.dataset.publish;
    const dialog = form.closest("dialog");
    createApp(PublishEditor, {
      form, kind,
      onPublished(result, category) {
        dialog.close();
        const stay = active === "mine" || (active === "works" && category === "项目实践");
        const page = kind === "resource" ? "resources" : stay ? active : "forum";
        select(page, true);
        history.replaceState(null, "", "#" + page);
        statusMessage(published, kind === "post" ? "帖子已发布。" : "资料已分享。");
        if (result.achievementPending) showTrainingAwards();
      },
    }).mount(form);
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener("close", () => {
      if (location.hash === "#" + form.id) history.replaceState(null, "", "#" + active);
    });
  }

  function syncWorkspace() {
    const target = fragmentDestination();
    const kind = target?.dataset.publish;
    const panel = target?.closest("[data-panel]");
    if (!panel && !kind && active) return;
    const page = panel?.dataset.panel || (kind === "resource" ? "resources" : "forum");
    const loaded = select(page);
    // On a direct link, the feed may still be empty when the browser first scrolls.
    if (panel && loaded) {
      const start = window.scrollY;
      loaded.then(() => {
        if (fragmentDestination() === target && window.scrollY === start) {
          target.scrollIntoView({ behavior: "instant" });
        }
      });
    }
    if (kind) {
      document.getElementById(page).scrollIntoView({ behavior: "instant" });
      openEditor(kind);
    }
  }

  compose.addEventListener("click", () => openEditor(active === "resources" ? "resource" : "post"));
  search.addEventListener("input", event => {
    clearTimeout(searchTimer);
    if (!event.isComposing) searchTimer = setTimeout(() => feeds.get(active).search(search.value), 220);
  });
  for (const link of [...tabs, ...document.querySelectorAll("[data-workspace-link]")]) {
    link.addEventListener("click", event => {
      if (!event.defaultPrevented && isPrimaryActivation(event)) select(link.hash.slice(1));
    });
  }
  window.addEventListener("hashchange", syncWorkspace);
  syncWorkspace();

  try {
    const { user } = await api("/api/session");
    if (!user) {
      returnToLogin();
      return;
    }
    const welcome = document.querySelector("[data-member-welcome]");
    welcome.textContent = "你好，" + user.username;
    welcome.hidden = false;
    document.querySelector("[data-admin-link]").hidden = user.role !== "admin";
  } catch (error) {
    statusMessage(document.querySelector("[data-session-status]"), error.message, true);
  }
}

setupLogout();
if (document.body.dataset.page === "member") setupMember();
if (document.body.dataset.page === "admin") {
  const accounts = document.getElementById("account-admin");
  const sections = [...document.querySelectorAll("[data-admin-section]")];
  const links = document.querySelectorAll(".admin-jumps a");
  const name = document.querySelector("[data-current-admin]");
  const online = document.querySelector("[data-current-online]");
  let active, manager, moderation;
  let siteMounted = false, contestsMounted = false;

  // Mount each editor once so switching sections preserves drafts and selected files.
  function activate() {
    const target = fragmentDestination();
    if (active && target?.id === "main") return;
    const next = target?.closest("[data-admin-section]") || sections[0];
    if (next === active) return;
    if (active) {
      for (const dialog of active.querySelectorAll("dialog[open]")) dialog.close();
      active.hidden = true;
    }
    active = next;
    active.hidden = false;
    // The browser cannot scroll to an anchor while its section is still hidden.
    if (target === active || !location.hash) window.scrollTo({ top: 0, behavior: "instant" });
    for (const link of links) {
      if (link.hash === "#" + active.id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    switch (active.id) {
      case "account-admin":
        manager ??= createApp(AccountAdmin, {
          onDeleted: id => moderation?.removeOwner(id),
        }).mount("#account-manager");
        manager.refresh();
        break;
      case "moderation-title":
        moderation ??= createApp(AdminPanel, {
          onEntryRemoved: () => { if (!accounts.hidden) manager.refresh(); },
        }).mount("#moderation");
        moderation.refresh();
        break;
      case "site-management-title":
        if (!siteMounted) createApp(SiteContentAdmin).mount("#site-management");
        siteMounted = true;
        break;
      case "competition-admin":
        if (!contestsMounted) createApp(CompetitionAdmin).mount("#competition-manager");
        contestsMounted = true;
        break;
      case "training-admin":
        active.dispatchEvent(new Event("admin:activate"));
        break;
    }
    animateNavigation(active, "arrival");
  }
  window.addEventListener("hashchange", activate);
  activate();
  watchSessionActivity((result) => {
    if (result) name.textContent = result.user.username;
    online.textContent = result ? result.usage[result.user.id].online + " 人在线" : "正在重连…";
    online.classList.toggle("is-live", Boolean(result));
    if (!accounts.hidden) manager?.updatePresence(Boolean(result));
  }, () => true);
}
