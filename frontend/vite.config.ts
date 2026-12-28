import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";

// Builds frontend/dist/app.js + app.css with stable names; Django serves them via
// STATICFILES_DIRS (see backend/config/settings.py), so templates use {% static "app.js" %}.
export default defineConfig({
  plugins: [tailwindcss()],
  base: "/static/",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    manifest: false,
    sourcemap: true,
    rolldownOptions: {
      input: { app: "src/main.ts" },
      // htmx ships an eval() for hx-on/js: expressions; we keep allowEval off at runtime.
      onLog(level, log, handler) {
        if (log.code === "EVAL" && log.id?.includes("htmx.org")) return;
        handler(level, log);
      },
      output: {
        entryFileNames: "app.js",
        assetFileNames: (asset) =>
          asset.names.some((n) => n.endsWith(".css")) ? "app.css" : "assets/[name]-[hash][extname]",
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.ts"],
    setupFiles: ["src/test-setup.ts"],
    restoreMocks: true,
  },
});
