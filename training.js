import { api } from "./api-client.js";

const status = document.querySelector("[data-training-status]");
const node = (tag, text = "") => {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
};
const date = seconds => new Date(seconds * 1000).toLocaleDateString("zh-CN", {timeZone:"Asia/Shanghai"});
const counters = {attempted:"尝试题数", solved:"通过题数", submissions:"提交次数"};

function totals(title, stats, url, action, description) {
  const card = node("article");
  const link = node("a", action + " ↗");
  link.href = url;
  const heading = node("h3", title);
  heading.append(link);
  const list = node("dl");
  for (const [key, text] of Object.entries(counters)) {
    const group = node("div");
    group.append(node("dt", text), node("dd", stats ? stats[key] : "—"));
    list.append(group);
  }
  card.append(heading, list, node("p", description));
  return card;
}

function badgeCard(badge) {
  const item = node("article");
  const icon = node("span", badge.earned ? "✦" : "◇");
  icon.setAttribute("aria-hidden","true");
  const info = node("div");
  let progress = "等待导入";
  if (badge.earned) {
    item.className = "earned";
    progress = date(badge.earned) + " 达成";
  } else if (badge.current !== null) {
    progress = badge.current + " / " + badge.goal;
  }
  info.append(node("h3", badge.title), node("p", badge.detail), node("small", progress));
  item.append(icon,info);
  return item;
}

function member(panel) {
  let request = 0;
  async function refresh() {
    const id = ++request;
    status.textContent = "正在读取进度…";
    try {
      const {practice, vjudge, badges, showAll} = await api("/api/training");
      if (request !== id) return;
      panel.querySelector(".training-sources").replaceChildren(
        totals("官网练习", practice, "index.html#exercise", "动手试试",
          "官网练习单独统计，不计入集训成就。"),
        totals("VJudge 集训", vjudge, "https://vjudge.net/", "训练题单",
          vjudge ? vjudge.handle + " · 最近导入 " + date(vjudge.updated_at) + "，仅统计已导入的集训记录。"
            : "暂未导入。请联系管理员核对你的 VJudge 账号。")
      );
      const group = badges.filter(b => b.source === "vjudge");
      const community = badges.filter(b => b.source === "community");
      panel.querySelector("[data-group-badges]").replaceChildren(...group.map(badgeCard));
      panel.querySelector("[data-community-badges]").replaceChildren(...community.map(badgeCard));
      panel.querySelector("[data-community-awards]").hidden = !community.length;
      status.textContent = showAll
        ? "已达成 " + group.filter(b => b.earned).length + " / " + group.length
        : group.length ? "已达成 " + group.length + " 项" : "暂无已达成的集训成就。";
    } catch (error) {
      if (id === request) status.textContent = error.message;
    }
  }
  function open() {
    if (location.hash === "#training") {
      panel.open = true;
      panel.scrollIntoView({block:"start"});
    }
  }
  panel.querySelector("[data-refresh-training]").addEventListener("click", refresh);
  panel.addEventListener("toggle", () => { if (panel.open) refresh(); });
  document.addEventListener("training:earned", () => { if (panel.open) refresh(); });
  window.addEventListener("hashchange", open);
  open();
}

function table(container, fields, rows) {
  const list = node("table");
  const heading = list.createTHead().insertRow();
  for (const label of fields) heading.append(node("th",label));
  const body = list.createTBody();
  for (const row of rows) {
    const line = body.insertRow();
    row.forEach((value, index) => {
      const cell = line.insertCell();
      cell.dataset.label = fields[index];
      cell.textContent = value;
    });
  }
  container.replaceChildren(rows.length ? list : node("p","暂无匹配账号。"));
}

function administrator(panel) {
  const endpoint = "/api/admin/training";
  const find = key => panel.querySelector("[data-" + key + "]");
  const field = find("import-text"), file = find("import-file"), search = find("training-search");
  const preview = find("preview"), confirm = find("confirm"), remote = find("fetch");
  const matches = find("import-check"), bindings = find("bindings");
  const summary = find("roster-summary"), drawer = find("import-dialog");
  const retry = find("retry-roster");
  retry.addEventListener("click", refresh);
  find("open-import").addEventListener("click", () => drawer.showModal());
  find("close-import").addEventListener("click", () => drawer.close());
  drawer.addEventListener("cancel", event => { if (preview.disabled) event.preventDefault(); });
  let members = [], snapshot = null, source = "file";
  let revision = 0;
  function notify(message, error = false) {
    status.classList.toggle("is-error", error);
    status.textContent = message;
  }
  function display() {
    if (!retry.hidden) return;
    const term = search.value.trim().toLowerCase();
    const rows = members.filter(m => [m.username, m.handle || ""].some(s => s.toLowerCase().includes(term)));
    const linked = rows.filter(m => m.handle).length;
    summary.textContent = `${rows.length} 个账号 · 已关联 ${linked} 个 · 累计提交 ${rows.reduce((total, row) => total + (row.submissions || 0), 0)} 次`;
    table(find("roster"), ["官网账号","VJudge 账号", ...Object.values(counters),"最近导入"],
      rows.map(m => [m.username, m.handle || "未关联", ...Object.keys(counters).map(k => m.handle ? m[k] : "—"),
        m.updated_at ? date(m.updated_at) : "—"]));
  }
  async function refresh() {
    const request = ++revision;
    retry.hidden = true;
    summary.classList.remove("is-error");
    summary.textContent = "正在读取集训成绩…";
    try {
      const data = await api(endpoint);
      if (request !== revision) return;
      members = data.members;
      remote.hidden = !data.configured;
      find("source-info").textContent = data.configured ? "可从服务器配置的授权源读取，确认时会再次核对明细。"
        : "未配置授权导出地址。可以使用 UTF-8 CSV、制表符表格或 JSON 导入。";
      display();
    } catch (error) {
      if (request !== revision) return;
      summary.classList.add("is-error");
      summary.textContent = error.message;
      retry.hidden = false;
    }
  }
  function reset(clear = true) {
    snapshot = null;
    confirm.hidden = true;
    matches.replaceChildren();
    notify("");
    if (clear) {
      source = "file";
      bindings.replaceChildren();
      preview.textContent = "预览匹配";
    }
  }
  function busy(on) {
    for (const control of [preview,confirm,remote,field,file,find("close-import"),...bindings.querySelectorAll("input")]) control.disabled = on;
  }
  function associate(handles) {
    const options = members.filter(m => !m.handle);
    bindings.replaceChildren();
    const list = node("datalist");
    list.id = "training-members";
    for (const member of options) {
      const option = node("option");
      option.value = member.username;
      list.append(option);
    }
    bindings.append(list);
    for (const handle of handles) {
      const label = node("label",handle);
      const input = node("input");
      input.placeholder = "输入对应的官网账号";
      input.setAttribute("list", list.id);
      input.dataset.handle = handle;
      label.append(input);
      bindings.append(label);
    }
  }
  async function run(apply = false) {
    const mapping = Object.fromEntries([...bindings.querySelectorAll("input")].map(el => [el.dataset.handle, el.value.trim()]));
    if (Object.values(mapping).some(name => !name)) {
      notify("请先填完所有对应的官网账号。", true);
      return;
    }
    busy(true);
    const previous = snapshot;
    reset(false);
    notify(apply ? "正在核对并导入…" : "正在核对提交明细…");
    try {
      const data = await api(endpoint, {source, action:apply ? "import" : "preview",
        preview:previous, mapping, text:source === "file" ? field.value : undefined});
      if (data.unmatched) {
        associate(data.unmatched);
        notify("请为上方 VJudge 账号指定官网会员，再次预览。", true);
        return;
      }
      if (apply) {
        field.value = file.value = "";
        reset();
        await refresh();
      } else {
        snapshot = data.preview;
        confirm.hidden = data.added === 0;
        table(matches, ["官网账号","VJudge 账号","新增提交"],
          data.matches.map(m => [m.username,m.handle,m.added]));
      }
      notify((apply ? "已导入 " : "预计新增 ") + data.added + " 次提交，跳过 " + data.skipped + " 条重复记录。");
    } catch (error) { notify(error.message, true); }
    finally { busy(false); }
  }
  find("template").addEventListener("click", () => {
    const csv = "\uFEFF官网账号,VJudge账号,提交编号,题号,结果\r\n";
    const a = node("a");
    a.href = URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
    a.download = "集训队提交明细.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href),1000);
  });
  file.addEventListener("change", async () => {
    const selected = file.files[0];
    if (!selected) return;
    reset();
    field.value = "";
    if (selected.size > 2000000) { notify("请分批导入，每批最多 2 MB。", true); return; }
    busy(true);
    try { field.value = new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer()); }
    catch { notify("请将文件保存为 UTF-8 编码。", true); }
    finally { busy(false); }
  });
  field.addEventListener("input", () => reset());
  bindings.addEventListener("input", () => reset(false));
  search.addEventListener("input",display);
  preview.addEventListener("click", () => run());
  confirm.addEventListener("click", () => run(true));
  remote.addEventListener("click", () => {
    reset();
    source = "export";
    preview.textContent = "重新预览授权源";
    run();
  });
  panel.addEventListener("admin:activate", refresh);
  if (!panel.hidden) refresh();
}

const dashboard = document.getElementById("training");
if (dashboard) member(dashboard);
const admin = document.getElementById("training-admin");
if (admin) administrator(admin);
