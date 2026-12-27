import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Model-tab charts are imported straight from ../docs/img so the README and the UI share one copy.
export default defineConfig({
  plugins: [react()],
  base: "./",
  server: { fs: { allow: [".."] } },
});
