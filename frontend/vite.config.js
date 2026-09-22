import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { fileURLToPath } from 'node:url';
const frontendRoot = fileURLToPath(new URL('.', import.meta.url));
const sharedModel = fileURLToPath(new URL('../wxapp/utils/store-model.js', import.meta.url));
const target = process.env.API_PROXY_TARGET || "http://127.0.0.1:8000";
const proxy = { "/api": { target }, "/static/images": { target } };
export default defineConfig({
  plugins: [vue()],
  server: { port: 5173, strictPort: true, proxy, fs: { allow: [frontendRoot, sharedModel] } },
  preview: { proxy },
});
