import { createApp, watchEffect } from "vue";
import { api, entryPage, returnToLogin } from "../api-client.js";
import { statusMessage } from "../community-ui.js";
import CompetitionAdmin from "./CompetitionAdmin.vue";
import AccountAdmin from "./AccountAdmin.vue";
import AdminPanel from "./AdminPanel.vue";
import EntryList from "./EntryList.vue";
import PublishEditor from "./PublishEditor.vue";
import SiteContentAdmin from "./SiteContentAdmin.vue";
import { entryList } from "./entry-list.js";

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

function mountList(id, filters, loadingLabel, emptyLabel, idPrefix = "entry-") {
  const element = document.getElementById(id);
  const { state, refresh, loadMore } = entryList((before) => entryPage(filters, before));
  createApp(EntryList, { state, loadingLabel, emptyLabel, loadMore, idPrefix }).mount(element);
  watchEffect(() => element.setAttribute("aria-busy", String(state.loading)));
  return refresh;
}

async function setupMember() {
  const tabs = [...document.querySelectorAll("[data-workspace]")];
  const panels = [...document.querySelectorAll("[data-panel]")];
  const refresh = {
    forum: mountList("forum-list", { kind: "post" }, "正在读取帖子…",
      "还没有帖子，欢迎分享你的学习或项目经验。"),
    works: mountList("works-list", { kind: "post", scope: "projects" }, "正在读取会员作品…",
      "暂无会员作品。在论坛发布「项目实践」类帖子，即可在这里展示。", "work-entry-"),
    resources: mountList("resource-list", { kind: "resource" }, "正在读取资料…",
      "还没有资料，上传一份资料与协会成员分享。"),
    mine: mountList("mine-list", { kind: "all", scope: "mine" },
      "正在读取你的发布…", "你还没有发布过帖子或资料。", "mine-entry-"),
  };
  let active;

  function showWorkspace(hash = location.hash) {
    const selected = fragmentDestination(hash)?.closest("[data-panel]")?.dataset.panel || "forum";
    for (const tab of tabs) {
      if (tab.dataset.workspace === selected) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    for (const panel of panels) panel.hidden = panel.dataset.panel !== selected;
    if (active !== selected) {
      active = selected;
      refresh[selected]();
    }
  }

  function syncWorkspace(initial = false) {
    const target = fragmentDestination();
    const wasHidden = target?.closest("[data-panel][hidden]");
    showWorkspace();
    if ((wasHidden && !wasHidden.hidden) || (initial && target?.matches("[data-publish]"))) {
      target.focus({ preventScroll: true });
      target.scrollIntoView();
    }
  }

  document.querySelectorAll("[data-publish]").forEach((form) => {
    const panel = form.closest("[data-panel]").dataset.panel;
    createApp(PublishEditor, {
      form,
      kind: form.dataset.publish,
      refresh: async () => {
        await refresh[panel]();
        if (active === "mine") await refresh.mine();
      },
    }).mount(form);
  });
  document.querySelector("[data-share-project]").addEventListener("click", (event) => {
    if (event.defaultPrevented || !isPrimaryActivation(event)) return;
    const form = document.getElementById("post-form");
    if (!form.elements.title.value && !form.elements.body.value) {
      form.elements.category.value = "项目实践";
    }
  });
  for (const link of [...tabs, ...document.querySelectorAll("[data-workspace-link]")]) {
    link.addEventListener("click", (event) => {
      if (!event.defaultPrevented && isPrimaryActivation(event)) showWorkspace(link.hash);
    });
  }
  window.addEventListener("hashchange", () => {
    syncWorkspace();
    if (!location.hash) queueNavigationDestination(document.getElementById("forum"));
  });
  window.addEventListener("popstate", () => syncWorkspace());
  syncWorkspace(true);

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
  let manager;
  const name = document.querySelector("[data-current-admin]");
  const online = document.querySelector("[data-current-online]");
  watchSessionActivity((result, currentOnly) => {
    if (result) name.textContent = result.user.username;
    online.textContent = result ? result.usage[result.user.id].online + " 人在线" : "正在重连…";
    online.classList.toggle("is-live", Boolean(result));
    // A summary requested before opening the list cannot update the other rows.
    if (accounts.open && !currentOnly) manager?.updatePresence(result?.usage);
  }, () => !accounts.open);
  const moderation = createApp(AdminPanel, {
    onEntryRemoved() { if (accounts.open) manager?.refresh(); },
  }).mount("#moderation");
  accounts.addEventListener("toggle", () => {
    if (!accounts.open) return;
    manager ??= createApp(AccountAdmin, { onDeleted: moderation.removeOwner }).mount("#account-manager");
    manager.refresh();
  });
  for (const section of document.querySelectorAll(".admin-fold")) {
    const hash = "#" + section.id;
    const reveal = () => { section.open = true; };
    document.querySelector(`.admin-jumps a[href="${hash}"]`).addEventListener("click", (event) => {
      if (isPrimaryActivation(event)) reveal();
    });
    window.addEventListener("hashchange", () => { if (location.hash === hash) reveal(); });
    if (location.hash === hash) reveal();
  }
  createApp(CompetitionAdmin).mount("#competition-manager");
  createApp(SiteContentAdmin).mount("#site-management");
}
