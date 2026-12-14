import { fileURLToPath, URL } from "node:url";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/site-build/",
  publicDir: false,
  plugins: [vue()],
  build: {
    outDir: "site-build",
    emptyOutDir: true,
    rollupOptions: {
      input: fileURLToPath(new URL("./frontend/portal.js", import.meta.url)),
      output: { entryFileNames: "portal.js" },
    },
  },
});
