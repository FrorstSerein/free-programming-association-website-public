const dateFormat = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai" });

function node(tag, className, content) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (content) element.textContent = content;
  return element;
}

export function entryContent(entry) {
  const meta = node("p", "entry-meta");
  const date = new Date(entry.created_at * 1000);
  const time = node("time", "", dateFormat.format(date));
  time.dateTime = date.toISOString();
  meta.append(node("span", "entry-category", entry.category), document.createTextNode(entry.author), time);
  if (entry.hidden || entry.featured) {
    meta.append(node("span", "entry-state", entry.hidden ? "已隐藏" : "官网精选"));
  }
  const children = [meta, node("h3", "", entry.title)];
  if (entry.body) children.push(node("p", "entry-body", entry.body));
  if (entry.kind === "resource" && entry.attachment) {
    const link = node("a", "entry-attachment");
    link.href = entry.attachment.url;
    link.download = entry.attachment.name;
    link.textContent = `下载 ${entry.attachment.name}`;
    children.push(link);
  }
  if (entry.kind === "post") {
    const photos = entry.images || (entry.attachment ? [entry.attachment] : []);
    const links = photos.map((photo, index) => {
      const link = node("a", "entry-attachment photo-frame");
      const suffix = photos.length > 1 ? `第 ${index + 1} 张` : "";
      link.href = photo.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.setAttribute("aria-label", `打开「${entry.title}」的${suffix}原图`);
      const image = node("img", "entry-photo");
      image.src = photo.url;
      image.alt = `「${entry.title}」${suffix}配图`;
      image.loading = "lazy";
      image.decoding = "async";
      link.append(image);
      return link;
    });
    if (links.length > 1) {
      const gallery = node("div", "entry-photos");
      gallery.append(...links);
      children.push(gallery);
    } else {
      children.push(...links);
    }
  }
  return children;
}
