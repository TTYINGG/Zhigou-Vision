import { claimTabSession } from "./tab-session";

// This selector is not a credential. Authentication stays in HttpOnly cookies.
function newSelector() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), value =>
    value.toString(16).padStart(2, "0")).join("");
}
export const keepsSessionOnReload = Boolean(navigator.locks);
let selector, release, leaving = false;
export const browserSessionReady = claimTabSession(sessionStorage, navigator.locks, newSelector)
  .then(claim => {
    selector = claim.selector;
    release = claim.release;
    if (leaving) release();
  });
window.addEventListener("pagehide", () => { leaving = true; release?.(); });
window.addEventListener("pageshow", event => { if (event.persisted) window.location.reload(); });

export function browserSessionHeaders() {
  if (!selector) throw new Error("标签页会话尚未就绪");
  return { "X-Browser-Session": selector };
}

export function browserMediaUrl(path) {
  if (!selector) throw new Error("标签页会话尚未就绪");
  const url = new URL(path, window.location.origin);
  if (url.origin !== window.location.origin) throw new Error("设备画面必须来自本站");
  url.searchParams.set("browser_session", selector);
  return url.pathname + url.search;
}
