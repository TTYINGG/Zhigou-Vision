import { reactive } from "vue";
import { requestJson } from "./request-json.js";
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
let authEpoch = 0;
export function getSessionContext() { return authEpoch; }
export function setSessionUser(user) {
  authEpoch++;
  session.user = user;
}
function staleSession() {
  return Object.assign(new Error("登录状态已变化"), { code: "STALE_SESSION" });
}
export async function api(path, options = {}) {
  const mutation = options.method && options.method.toUpperCase() !== "GET";
  if (mutation && /^\/auth\/(login|logout|password|account|register)(?:$|\/)/.test(path)) authEpoch++;
  const epoch = authEpoch;
  await browserSessionReady;
  if (epoch !== authEpoch) throw staleSession();
  const { body, ...rest } = options;
  const jsonBody = body !== undefined && body !== null &&
    (Array.isArray(body) || Object.getPrototypeOf(body) === Object.prototype);
  const headers = new Headers(rest.headers);
  if (jsonBody) headers.set("Content-Type", "application/json");
  for (const [name, value] of Object.entries(browserSessionHeaders())) headers.set(name, value);
  try {
    const data = await requestJson(`/api${path}`, {
      credentials: "include", ...rest, headers,
      ...(body !== undefined ? { body: jsonBody ? JSON.stringify(body) : body } : {}),
    });
    if (epoch !== authEpoch) throw staleSession();
    return data;
  } catch (error) {
    if (epoch !== authEpoch) throw staleSession();
    if (error.status === 401 && !path.startsWith("/auth/")) {
      setSessionUser(null);
      window.dispatchEvent(new CustomEvent("session-expired"));
    }
    throw error;
  }
}
export async function restoreSession() {
  const data = await api("/auth/me");
  setSessionUser(data.user);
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
    if (error.code !== "STALE_SESSION") notify(error.message, true);
    return null;
  }
}
