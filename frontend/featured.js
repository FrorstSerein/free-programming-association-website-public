import { entryPage } from "../api-client.js";
import { entryContent } from "../entry-card.js";

export function setupFeatured() {
  const section = document.getElementById("member-features");
  const list = section.querySelector(".entry-list");
  const notice = list.querySelector(".list-message");
  const more = section.querySelector(".entry-more");
  let cursor;

  function showLead(entry) {
    const hero = document.querySelector(".archive-hero");
    const lead = document.createElement("a");
    lead.className = "featured-lead";
    lead.href = "#entry-" + entry.id;
    lead.textContent = "最新精选 · " + entry.title + " ↗";
    hero.querySelector(".hero-description").replaceChildren(lead);
  }

  async function load() {
    more.disabled = true;
    list.setAttribute("aria-busy", "true");
    try {
      const { entries, next } = await entryPage({ kind: "post", scope: "featured" }, cursor);
      const cards = entries.map((entry) => {
        const article = document.createElement("article");
        article.className = "entry";
        article.id = "entry-" + entry.id;
        article.tabIndex = -1;
        article.append(...entryContent(entry));
        return article;
      });
      list.append(...cards);
      if (!cursor && entries.length) showLead(entries[0]);
      notice.hidden = Boolean(list.querySelector("article"));
      notice.textContent = notice.hidden ? "" : "暂无精选内容";
      notice.classList.remove("is-error");
      cursor = next;
      more.hidden = !cursor;
      more.textContent = "加载更多";
    } catch (error) {
      notice.hidden = false;
      notice.textContent = error.message;
      notice.classList.add("is-error");
      more.hidden = false;
      more.textContent = "重试";
    } finally {
      list.setAttribute("aria-busy", "false");
      more.disabled = false;
    }
  }
  more.addEventListener("click", load);
  load();
}
