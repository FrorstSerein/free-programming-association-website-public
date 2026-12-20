// Build in memory so a running preview never sees an empty site-build directory.
import { build as vite } from "vite";
import { build as esbuild } from "esbuild";
import { readFile, writeFile, rename, rm, mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

process.chdir(fileURLToPath(new URL("../", import.meta.url)));
const check = process.argv.includes("--check");

async function bundle(entry, options) {
  const result = await esbuild({ entryPoints: [entry], bundle: true, minify: true,
    write: false, ...options });
  if (result.outputFiles.length !== 1) throw new Error("意外的构建输出 " + entry);
  return result.outputFiles[0].contents;
}

const [portal, community, home, styles] = await Promise.all([
  vite({ build: { write: false }, logLevel: "warn" }),
  bundle("community.js", { format: "esm", target: "es2020" }),
  bundle("frontend/home.js", { format: "esm", target: "es2020" }),
  bundle("frontend/styles/index.css", { external: ["assets/*"] }),
]);
if (portal.output.length !== 1 || portal.output[0].fileName !== "portal.js") {
  throw new Error("请检查会员页构建输出清单。");
}
const files = { "site-build/portal.js": Buffer.from(portal.output[0].code),
  "site-build/community.js": community, "home.js": home, "styles.css": styles };
if (!check) await mkdir("site-build", { recursive: true });
for (const [file, content] of Object.entries(files)) {
  const previous = await readFile(file).catch(error => {
    if (error.code !== "ENOENT") throw error;
  });
  if (previous?.equals(content)) continue;
  if (check) {
    console.error("构建产物需要更新，请执行 npm run build 后重新检查", file);
    process.exitCode = 1;
    continue;
  }
  const tmp = file + "." + process.pid + ".tmp";
  try {
    await writeFile(tmp, content, { flag: "wx" });
    await rename(tmp, file);
  } finally {
    await rm(tmp, { force: true });
  }
  console.log("已更新", file);
}
if (!process.exitCode) console.log("4 项前端产物与源码一致。");
