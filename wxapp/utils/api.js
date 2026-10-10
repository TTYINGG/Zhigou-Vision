const STORAGE_KEY = "apiBaseUrl";
const AUTH_TOKEN_KEY = "smartCartUserToken";
const AUTH_SCOPE_KEY = "smartCartUserScope";
const SESSION_ID_KEY = "smartCartSessionId";
let sessionRevision = 0;
const sessionListeners = new Set();

function invalidateSession() {
  sessionRevision += 1;
  wx.removeStorageSync("smartCartOrderCache");
  const app = typeof getApp === "function" ? getApp() : null;
  if (app && app.globalData) { app.globalData.user = null; app.globalData.loggedIn = false; }
  sessionListeners.forEach((listener) => listener());
}
function subscribeSession(listener) { sessionListeners.add(listener); return () => sessionListeners.delete(listener); }
function getSessionContext() {
  const token = getAuthToken();
  return `${getBaseUrl()}|${token ? wx.getStorageSync(SESSION_ID_KEY) : "guest"}|${sessionRevision}`;
}
function isSessionCurrent(context) { return context === getSessionContext(); }
function sessionChangedError() { return createApiError("登录状态或服务器已改变", { code: "SESSION_CHANGED" }); }
function isSessionChanged(error) { return Boolean(error && error.code === "SESSION_CHANGED"); }
function optionalResult(error) { if (isSessionChanged(error)) throw error; return null; }


function createApiError(message, extras = {}) {
  const error = new Error(message || "Request failed");
  if (extras.code) error.code = extras.code;
  if (typeof extras.statusCode === "number") error.statusCode = extras.statusCode;
  if (extras.data !== undefined) error.data = extras.data;
  return error;
}

function normalizeBaseUrl(value) {
  const normalized = String(value || "").trim().replace(/\/+$/, "");
  if (!normalized) return "";
  const match = normalized.match(/^(https?):\/\/([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::(\d+))?$/i);
  if (!match || match[2].includes("..")) throw new Error("Enter a complete http or https server URL");
  const protocol = match[1].toLowerCase();
  const host = match[2].toLowerCase();
  const portNumber = match[3] ? Number(match[3]) : null;
  if (portNumber !== null && (!Number.isInteger(portNumber) || portNumber < 1 || portNumber > 65535)) {
    throw new Error("Server port must be between 1 and 65535");
  }
  const defaultPort = protocol === "http" ? 80 : 443;
  const port = portNumber !== null && portNumber !== defaultPort ? `:${portNumber}` : "";
  return `${protocol}://${host}${port}`;
}

function getBaseUrl() {
  try {
    return normalizeBaseUrl(wx.getStorageSync(STORAGE_KEY));
  } catch (error) {
    return "";
  }
}

function setBaseUrl(value) {
  const normalized = normalizeBaseUrl(value);
  if (!normalized) throw new Error("Server URL cannot be empty");
  const changed = normalized !== getBaseUrl();
  if (changed) {
    wx.removeStorageSync(AUTH_TOKEN_KEY);
    wx.removeStorageSync(AUTH_SCOPE_KEY);
    wx.removeStorageSync(SESSION_ID_KEY);
  }
  wx.setStorageSync(STORAGE_KEY, normalized);
  if (changed) invalidateSession();
  const app = getApp();
  if (app && app.globalData) app.globalData.apiBaseUrl = normalized;
  return normalized;
}

function getAuthToken() {
  try {
    const token = wx.getStorageSync(AUTH_TOKEN_KEY);
    if (token && wx.getStorageSync(AUTH_SCOPE_KEY) !== getBaseUrl()) {
      // Legacy tokens have no trustworthy server binding: require a fresh login.
      wx.removeStorageSync(AUTH_TOKEN_KEY);
      wx.removeStorageSync(AUTH_SCOPE_KEY);
      wx.removeStorageSync(SESSION_ID_KEY);
      invalidateSession();
      return "";
    }
    return typeof token === "string" ? token.trim() : "";
  } catch (error) {
    return "";
  }
}

function setAuthToken(token) {
  const normalized = String(token || "").trim();
  if (!normalized) throw new Error("用户登录令牌不能为空");
  const changed = normalized !== getAuthToken();
  wx.setStorageSync(AUTH_TOKEN_KEY, normalized);
  wx.setStorageSync(AUTH_SCOPE_KEY, getBaseUrl());
  if (changed) {
    wx.setStorageSync(SESSION_ID_KEY, `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`);
    invalidateSession();
  }
  return normalized;
}

function clearAuthToken() {
  wx.removeStorageSync(AUTH_TOKEN_KEY);
  wx.removeStorageSync(AUTH_SCOPE_KEY);
  wx.removeStorageSync(SESSION_ID_KEY);
  invalidateSession();
}

function getAuthHeaders() {
  const token = getAuthToken();
  return token ? { "X-User-Token": token } : {};
}

function buildHeaders(defaults, custom) {
  const headers = Object.assign({}, defaults);
  Object.keys(custom || {}).forEach((key) => {
    if (key.toLowerCase() !== "x-user-token") headers[key] = custom[key];
  });
  return Object.assign(headers, getAuthHeaders());
}

function isAuthError(error) {
  return Boolean(
    error && error.code !== "INVALID_CREDENTIALS" && (error.code === "AUTH_REQUIRED" || error.statusCode === 401)
  );
}

const USER_ERROR_FALLBACKS = {
  service: "系统出现异常，请稍后重试",
  network: "网络连接异常，请检查网络后重试",
  device: "智能购物设备响应异常，请检查设备连接",
  video: "暂时无法获取实时画面，请稍后重试",
  voice: "智能查询暂时不可用，请稍后重试",
  cart: "购物车服务暂时不可用，请稍后重试",
  order: "订单服务暂时不可用，请稍后重试",
  payment: "支付服务暂时不可用，请稍后重试",
  member: "会员服务暂时不可用，请稍后重试",
  points: "积分服务暂时不可用，请稍后重试",
  settings: "设置暂时无法保存，请稍后重试",
  demo: "演示数据暂时不可用，请稍后重试",
};

function toUserMessage(error, context = "service") {
  const source = error && typeof error === "object" ? error : {};
  const raw = String(source.message || source.errMsg || "").trim();
  const code = String(source.code || "").toUpperCase();
  const statusCode = Number(source.statusCode);
  const baseUrl = getBaseUrl();
  const technical = /request\s+failed|unable|network|connect|timeout|timed?\s*out|errMsg|http\s*\d|json|syntax|typeerror|undefined|null|stack|upload\s+failed|download\s+failed/i;

  if (code === "INVALID_CREDENTIALS") return raw && raw.length <= 80 && !technical.test(raw) && /[\u4e00-\u9fa5]/.test(raw) ? raw : "账号或密码错误";
  if (code === "AUTH_REQUIRED" || statusCode === 401) return "请先登录会员账号";
  if (!baseUrl) return "请先在连接设置中填写服务器地址";
  if (/domain|合法域名|url not in domain/i.test(raw)) return "请求域名未配置：请在微信公众平台配置服务器域名，开发工具可临时关闭域名校验";
  if (/127\.0\.0\.1|localhost/i.test(baseUrl) && /fail|network|connect/i.test(raw)) return "手机不能连接电脑的 127.0.0.1，请填写电脑的局域网 IP";
  if (/ssl|certificate|证书|tls/i.test(raw)) return "HTTPS 证书校验失败，请检查服务器证书与小程序域名配置";
  if (/refused|unreachable|ENOTFOUND|dns/i.test(raw)) return "服务器无法访问，请检查后端是否启动、地址和端口是否正确";
  if (code === "ETIMEDOUT" || code === "TIMEOUT" || /timeout|timed?\s*out|超时/i.test(raw)) {
    return context === "device" || context === "video"
      ? "智能购物设备响应超时，请检查设备连接"
      : "网络连接超时，请稍后重试";
  }
  if (statusCode >= 500 || /server\s+error|internal\s+error/i.test(raw)) {
    return "服务暂时不可用，请稍后重试";
  }
  if (statusCode === 404 || /not\s+found/i.test(raw)) return "暂时找不到这项内容，请稍后重试";
  if (/network|connect|request\s+failed|unable|errMsg|fail/i.test(raw)) {
    return "连接门店服务器失败，请检查服务器地址、同一局域网和防火墙后重试";
  }
  if (raw && raw.length <= 80 && !technical.test(raw) && /[\u4e00-\u9fa5]/.test(raw)) return raw;
  return USER_ERROR_FALLBACKS[context] || USER_ERROR_FALLBACKS.service;
}

function openMemberCenter() {
  wx.switchTab({ url: "/pages/member/index" });
}

function buildUrl(path) {
  const baseUrl = getBaseUrl();
  if (!baseUrl) throw new Error("请先在连接设置中填写服务器地址");
  const suffix = String(path || "");
  return `${baseUrl}${suffix.startsWith("/") ? suffix : `/${suffix}`}`;
}

function request(path, options = {}) {
  let url;
  try {
    url = buildUrl(path);
  } catch (error) {
    return Promise.reject(error);
  }

  const session = getSessionContext();
  return new Promise((resolve, reject) => {
    wx.request({
      url,
      method: options.method || "GET",
      data: options.data,
      timeout: options.timeout || 5000,
      header: buildHeaders({ "content-type": "application/json" }, options.header),
      success(response) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        if (response.statusCode >= 200 && response.statusCode < 300) {
          const data = parseResponseData(response.data);
          if (response.statusCode === 204) { resolve(null); return; }
          if (!data || typeof data !== "object") { reject(createApiError("Invalid JSON response", {code:"INVALID_RESPONSE"})); return; }
          resolve(data);
          return;
        }

        const responseData = response.data || {};
        const message = responseData.error || `Request failed with status ${response.statusCode}`;
        const responseErrorCode = response.data && response.data.error_code
          ? response.data.error_code
          : responseData.code;
        reject(createApiError(message, {
          code: responseErrorCode,
          statusCode: response.statusCode,
          data: responseData,
        }));
      },
      fail(requestError) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        reject(createApiError(requestError.errMsg || "Unable to connect to server", {
          code: requestError.code,
          data: requestError,
        }));
      },
    });
  });
}

function requestBinary(path, options = {}) {
  let url;
  try {
    url = buildUrl(path);
  } catch (error) {
    return Promise.reject(error);
  }

  const session = getSessionContext();
  return new Promise((resolve, reject) => {
    wx.request({
      url,
      method: options.method || "GET",
      timeout: options.timeout || 5000,
      header: buildHeaders({ Accept: "image/jpeg" }, options.header),
      responseType: "arraybuffer",
      success(response) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        const headers = response.header || response.headers || {};
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve({
            data: response.data,
            statusCode: response.statusCode,
            headers,
          });
          return;
        }

        reject(createApiError(`Request failed with status ${response.statusCode}`, {
          statusCode: response.statusCode,
          data: response.data,
        }));
      },
      fail(requestError) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        reject(createApiError(requestError.errMsg || "Unable to connect to server", {
          code: requestError.code,
          data: requestError,
        }));
      },
    });
  });
}

function parseResponseData(value) {
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value);
  } catch (error) {
    return value;
  }
}

function upload(path, filePath, name = "file", options = {}) {
  let url;
  try {
    url = buildUrl(path);
  } catch (error) {
    return Promise.reject(error);
  }

  const session = getSessionContext();
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url,
      filePath,
      name,
      timeout: options.timeout || 10000,
      formData: options.formData || {},
      header: buildHeaders({}, options.header),
      success(response) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        const responseData = parseResponseData(response.data);
        if (response.statusCode >= 200 && response.statusCode < 300) {
          if (response.statusCode === 204) { resolve(null); return; }
          if (!responseData || typeof responseData !== "object") { reject(createApiError("Invalid JSON response", {code:"INVALID_RESPONSE"})); return; }
          resolve(responseData);
          return;
        }
        reject(createApiError(
          responseData && responseData.error
            ? responseData.error
            : `Upload failed with status ${response.statusCode}`,
          {
            code: responseData && (responseData.error_code || responseData.code),
            statusCode: response.statusCode,
            data: responseData,
          },
        ));
      },
      fail(requestError) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        reject(createApiError(requestError.errMsg || "Unable to upload file", {
          code: requestError.code,
          data: requestError,
        }));
      },
    });
  });
}

function download(path, options = {}) {
  let url;
  try {
    url = buildUrl(path);
  } catch (error) {
    return Promise.reject(error);
  }

  const session = getSessionContext();
  return new Promise((resolve, reject) => {
    wx.downloadFile({
      url,
      timeout: options.timeout || 10000,
      header: buildHeaders({}, options.header),
      success(response) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        if (response.statusCode >= 200 && response.statusCode < 300 && response.tempFilePath) {
          resolve(response.tempFilePath);
          return;
        }
        const responseHeaders = response.header || response.headers || {};
        const errorCode = Object.keys(responseHeaders).reduce((value, key) => (
          value || (key.toLowerCase() === "x-voice-error-code" ? responseHeaders[key] : "")
        ), "");
        reject(createApiError(
          `Download failed with status ${response.statusCode}`,
          { code: errorCode, statusCode: response.statusCode },
        ));
      },
      fail(requestError) {
        if (!isSessionCurrent(session)) { reject(sessionChangedError()); return; }
        reject(createApiError(requestError.errMsg || "Unable to download file", {
          code: requestError.code,
          data: requestError,
        }));
      },
    });
  });
}

module.exports = {
  getSessionContext, isSessionCurrent, isSessionChanged, optionalResult, subscribeSession,
  buildUrl,
  createApiError,
  getBaseUrl,
  normalizeBaseUrl,
  request,
  requestBinary,
  upload,
  download,
  setBaseUrl,
  getAuthToken,
  setAuthToken,
  clearAuthToken,
  getAuthHeaders,
  isAuthError,
  toUserMessage,
  openMemberCenter,
};
