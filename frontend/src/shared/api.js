import { reactive } from "vue";
import { browserSessionReady, browserSessionHeaders } from "./browser-session";
export { browserMediaUrl, browserSessionHeaders } from "./browser-session";
export const session = reactive({ user: null, ready: false });
export const notice = reactive({ text: "", error: false });
let timer;
export function notify(text, error = false) {
  clearTimeout(timer);
  Object.assign(notice, { text, error });
  timer = setTimeout(() => {
    notice.text = "";
  }, 5500);
}
export async function api(path, options = {}) {
  await browserSessionReady;
  const { body, ...rest } = options;
  const response = await fetch(`/api${path}`, {
    credentials: "include",
    ...rest,
    headers: {
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...rest.headers,
      ...browserSessionHeaders(),
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) {
      session.user = null;
      window.dispatchEvent(new CustomEvent("session-expired"));
    }
    const error = new Error(data.error || "服务暂时不可用，请重试");
    error.status = response.status;
    throw error;
  }
  return data;
}
export async function restoreSession() {
  const data = await api("/auth/me");
  session.user = data.user;
  session.ready = true;
}
export const money = (cents) => `¥${(Number(cents || 0) / 100).toFixed(2)}`;
export const post = (path, body = {}) => api(path, { method: "POST", body });
export async function act(fn, message = "操作成功") {
  try {
    const result = await fn();
    if (message) notify(message);
    return result;
  } catch (error) {
    notify(error.message, true);
    return null;
  }
}
