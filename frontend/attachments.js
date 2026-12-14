const maxFileSize = 8 * 1024 * 1024;
const maxImageSize = 4 * 1024 * 1024;

function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve(reader.result.split(",", 2)[1]), { once: true });
    reader.addEventListener("error", () => reject(new Error("读取文件失败，请重新选择。")), { once: true });
    reader.readAsDataURL(file);
  });
}

export function individualFile(file) {
  return { name: file.name, directory: false, files: [{ path: file.name, file }] };
}

export function selectedFolders(files, fromParent) {
  const folders = new Map();
  const depth = fromParent ? 2 : 1;
  for (const file of files) {
    const path = file.webkitRelativePath;
    const parts = path.split("/");
    if (parts.length <= depth) continue;
    const name = parts.slice(0, depth).join("/");
    if (!folders.has(name)) folders.set(name, { name, directory: true, files: [] });
    folders.get(name).files.push({ path, file });
  }
  return [...folders.values()];
}

async function traverse(entry, path, files) {
  if (entry.isFile) {
    const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
    files.push({ path, file });
    return;
  }
  if (!entry.isDirectory) return;
  const reader = entry.createReader();
  while (true) {
    const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
    if (!batch.length) return;
    for (const child of batch) await traverse(child, path + "/" + child.name, files);
  }
}

export async function droppedAttachments(transfer) {
  // Browser drag data is only readable during the drop event. Capture handles before awaiting.
  const handles = [...transfer.items].filter((item) => item.kind === "file").map((item) => ({
    entry: item.webkitGetAsEntry?.(), file: item.getAsFile(),
  }));
  if (!handles.length) return [...transfer.files].map(individualFile);
  const attachments = [];
  for (const { entry, file } of handles) {
    if (!entry?.isDirectory && file) {
      attachments.push(individualFile(file));
    } else if (entry) {
      const files = [];
      await traverse(entry, entry.name, files);
      if (!files.length) continue;
      attachments.push({ name: entry.name, directory: entry.isDirectory, files });
    }
  }
  return attachments;
}

async function encodeFile({ file, path }, key = "name") {
  return { [key]: path, data: await readFile(file) };
}

export async function encodeImages(selections) {
  const files = selections.flatMap((selection) => selection.files);
  if (files.some(({ file }) => file.size === 0 || file.size > maxImageSize)) {
    throw new Error("图片需大于 0 字节，且每张不超过 4 MB。");
  }
  if (files.reduce((total, { file }) => total + file.size, 0) > maxFileSize) {
    throw new Error("同批图片总大小上限为 8 MB。");
  }
  const images = [];
  for (const file of files) images.push(await encodeFile(file));
  return images;
}

export async function encodeResource(selections) {
  if (!selections.length) throw new Error("请先选择要上传的文件或文件夹。");
  if (selections.length === 1 && !selections[0].directory) {
    const item = selections[0].files[0];
    if (item.file.size === 0 || item.file.size > maxFileSize) {
      throw new Error("文件需大于 0 字节，且不超过 8 MB。");
    }
    return encodeFile(item);
  }
  const selectedPaths = new Set();
  for (const { name, directory, files } of selections) {
    if (!directory && files[0].file.size === 0) throw new Error("单独上传的资料文件不能为空。");
    const key = name.normalize("NFC").toLowerCase();
    if (selectedPaths.has(key)) throw new Error("选择中有同名的文件或文件夹，请移除重复项。");
    selectedPaths.add(key);
  }
  const encoder = new TextEncoder();
  const files = selections.flatMap((selection) => selection.files);
  let zipSize = 22;
  for (const { file, path } of files) {
    zipSize += file.size + 76 + 2 * encoder.encode(path).length;
    if (zipSize > maxFileSize) throw new Error("资料打包后的大小上限为 8 MB。");
  }
  const items = [];
  for (const file of files) items.push(await encodeFile(file, "path"));
  return selections.length === 1 ? { files: items } : { bundle: true, items };
}
