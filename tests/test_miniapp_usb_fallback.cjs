const assert = require("node:assert/strict");
const api = require("../wxapp/utils/api");

let page;
global.Page = (definition) => { page = definition; };
global.wx = {
  arrayBufferToBase64: (buffer) => Buffer.from(buffer).toString("base64"),
  getStorageSync: (key) => ({ apiBaseUrl: "http://192.168.1.8:8000", smartCartUserToken: "test-token", smartCartUserScope: "http://192.168.1.8:8000", smartCartSessionId: "test-session" }[key] || ""),
};
require("../wxapp/pages/cart/index.js");
page.data = { ...page.data };
page.setData = function (values) { Object.assign(this.data, values); };
page.onLoad();
page.visible = true;
page.visibilityToken = 1;
page.videoGeneration = 1;
page.data.videoMode = "fallback";

let requestedPath;
const originalRequestBinary = api.requestBinary;
api.requestBinary = async (path) => {
  requestedPath = path;
  return { data: Uint8Array.from([0xff, 0xd8, 0xff, 0xd9]).buffer, statusCode: 200 };
};

async function main() {
  page.applyState({
    device: { connected: true, cart_binding: "mine" },
    camera: { available: true, stale: false, sequence: 7 },
    cart: { items: [], item_count: 0, total_cents: 0 },
    server: { serial_reader: { enabled: true } },
  });
  await new Promise(setImmediate);
  assert.match(requestedPath, /^\/api\/camera\/frame\?sequence=7/);
  assert.equal(page.data.videoUrl, "data:image/jpeg;base64,/9j/2Q==");
  page.applyVideoStatus({ connected: false, stage: "disconnected" }, 1, Date.now());
  assert.equal(page.data.videoStageLabel, "USB 传输中");
  assert.equal(page.data.videoStage, "streaming");
  page.applyVideoFailure(new Error("WiFi unavailable"));
  assert.equal(page.data.videoStageLabel, "USB 传输中");
  page.lastCameraState = { ...page.lastCameraState, stale: true };
  page.applyVideoStatus({ connected: false, stage: "disconnected" }, 1, Date.now());
  assert.equal(page.data.videoStageLabel, "USB 画面中断");
  assert.equal(page.data.videoStage, "reconnecting");
  const requestVideoFrame = page.requestVideoFrame;
  page.requestVideoFrame = () => {};
  page.applyVideoStatus({ connected: true, stage: "streaming", sequence: 1 }, 1, Date.now());
  assert.equal(page.data.videoStageLabel, "WiFi 传输中");
  assert.equal(page.data.videoMode, "wifi");
  page.requestVideoFrame = requestVideoFrame;
  page.applyState({
    device: { connected: true, cart_binding: "busy" },
    camera: { available: true, stale: false, sequence: 8 },
    cart: { items: [], item_count: 0, total_cents: 0 },
    server: { serial_reader: { enabled: true } },
  });
  await new Promise(setImmediate);
  assert.equal(page.data.videoUrl, "");
  assert.equal(requestedPath, "/api/camera/frame?sequence=7");
  page.applyState({
    device: { connected: true, cart_binding: "mine" },
    camera: { available: true, stale: false, sequence: 7 },
    cart: { items: [], item_count: 0, total_cents: 0 },
    server: { serial_reader: { enabled: true } },
  });
  await new Promise(setImmediate);
  assert.equal(page.data.videoUrl, "data:image/jpeg;base64,/9j/2Q==", "reclaim restores the last USB frame");
  api.requestBinary = originalRequestBinary;
  let requestHeader;
  global.wx.request = ({ header, success }) => {
    requestHeader = header;
    success({ statusCode: 200, data: new ArrayBuffer(0) });
  };
  await api.requestBinary("/api/camera/frame");
  assert.equal(requestHeader["X-User-Token"], "test-token");
  console.log("Mini-app USB fallback loads an authenticated JPEG frame");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
