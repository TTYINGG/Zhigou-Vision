export async function requestJson(url, options = {}) {
  const { timeoutMs = 12000, signal, ...rest } = options;
  const controller = new AbortController();
  let timedOut = false;
  const abort = () => controller.abort(signal.reason);
  if (signal?.aborted) abort();
  else signal?.addEventListener("abort", abort, { once: true });
  const timer = setTimeout(() => { timedOut = true; controller.abort(); }, timeoutMs);
  try {
    const response = await fetch(url, { ...rest, signal: controller.signal });
    if (response.status === 204) return null;
    let data;
    try { data = await response.json(); }
    catch (cause) {
      if (controller.signal.aborted) throw cause;
      throw Object.assign(new Error("服务器返回了无效数据，请重试"), { code: "INVALID_RESPONSE", status: response.status, cause });
    }
    if (!response.ok) throw Object.assign(new Error(data?.error || "服务暂时不可用，请重试"), {
      code: data?.error_code || "HTTP_ERROR", status: response.status, data,
    });
    return data;
  } catch (error) {
    if (timedOut) throw Object.assign(new Error("请求超时，请重试"), { code: "TIMEOUT", cause: error });
    throw error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  }
}
