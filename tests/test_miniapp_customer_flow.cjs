const assert = require("node:assert/strict");
const api = require("../wxapp/utils/api");
const assets = require("../wxapp/utils/assets");

const storage = {};
global.getApp = () => ({ globalData: {} });
global.wx = {
  getStorageSync: (key) => storage[key] || "",
  setStorageSync: (key, value) => { storage[key] = value; },
  showToast: () => {},
  switchTab: () => {},
  navigateTo: () => {},
};

function loadPage(path) {
  let page;
  global.Page = (definition) => {
    page = definition;
  };
  require(path);
  page.data = { ...page.data };
  page.setData = function (values) {
    Object.assign(this.data, values);
  };
  return page;
}

const apple = {
  id: 1001,
  name: "苹果",
  sku: "1001",
  price_cents: 350,
  recognition_mode: "vision",
  recognition_label: "apple",
  active: true,
};
const qrProduct = {
  id: 2001,
  name: "扫码商品",
  sku: "2001",
  price_cents: 500,
  recognition_mode: "qr",
  active: true,
};
const emptyCart = { items: [], item_count: 0, total_cents: 0 };
const calls = [];
api.request = async (path) => {
  calls.push(path);
  if (path === "/api/products") return { products: [apple, qrProduct] };
  if (path === "/api/state") return { cart: emptyCart };
  return { cart: { items: [{ product_id: qrProduct.id, quantity: 1 }], item_count: 1, total_cents: 500 } };
};

async function main() {
  const catalog = loadPage("../wxapp/pages/catalog/index.js");
  await catalog.loadCatalog();
  assert.deepEqual(catalog.data.products.map((item) => item.id), [apple.id, qrProduct.id]);
  const connectedRequest = api.request;
  api.request = async (path) => {
    if (path === "/api/state") throw Object.assign(new Error("需要登录"), { statusCode: 401 });
    return connectedRequest(path);
  };
  catalog.setData({ products: [], filteredProducts: [] });
  await catalog.loadCatalog();
  assert.deepEqual(catalog.data.products.map((item) => item.id), [apple.id, qrProduct.id]);
  api.request = connectedRequest;

  const guide = loadPage("../wxapp/pages/guide/index.js");
  const guideCalls = [];
  api.request = async (path) => {
    guideCalls.push(path);
    return { cart: emptyCart };
  };
  guide.addProduct({ currentTarget: { dataset: { id: apple.id } } });
  await new Promise(setImmediate);
  assert.ok(guideCalls.includes(`/api/cart/items/${apple.id}/add`));
  api.request = connectedRequest;
  catalog.adjustQuantity({ currentTarget: { dataset: { id: qrProduct.id, delta: 1 } } });
  await new Promise(setImmediate);
  assert.ok(calls.includes(`/api/cart/items/${qrProduct.id}/add`));
  assert.ok(!calls.includes("/api/scan-event"));
  let switchedTo = "";
  global.wx.switchTab = ({ url }) => {
    switchedTo = url;
  };
  api.request = async () => {
    throw Object.assign(new Error("需要登录"), { statusCode: 401 });
  };
  catalog.adjustQuantity({ currentTarget: { dataset: { id: qrProduct.id, delta: 1 } } });
  await new Promise(setImmediate);
  assert.equal(switchedTo, "/pages/member/index");
  api.request = connectedRequest;

  const home = loadPage("../wxapp/pages/home/index.js");
  assert.equal(home.data.features.some((item) => ["merchant", "rag-demo"].includes(item.page)), false);
  assert.equal(typeof home.openCatalog, "function");
  const originalGetBaseUrl = api.getBaseUrl;
  api.getBaseUrl = () => "";
  home.data.products = [apple];
  await home.loadHome();
  assert.equal(home.data.needsConnection, true);
  assert.match(home.data.error, /服务器地址/);
  assert.deepEqual(home.data.products, []);
  api.getBaseUrl = originalGetBaseUrl;
  storage.apiBaseUrl = "http://192.168.1.8:8000";
  assert.equal(assets.productImage({ id: 2001, image_url: "/api/products/2001/image" }), "http://192.168.1.8:8000/api/products/2001/image");
  assert.match(assets.productImage({ id: 9999, image_url: null }), /product-placeholder\.webp$/);
  api.request = async (path) => {
    if (path === "/api/products") throw new Error("request:fail connect refused");
    return connectedRequest(path);
  };
  await home.loadHome();
  assert.equal(home.data.needsConnection, true);
  assert.match(home.data.error, /无法访问|服务器/);
  assert.deepEqual(home.data.products, []);
  api.request = connectedRequest;
  assert.match(api.toUserMessage(new Error("request:fail url not in domain list")), /域名/);
  const settings = loadPage("../wxapp/pages/settings/index.js");
  settings.data.apiBaseUrl = "http://192.168.1.8:8000";
  let healthRequested = false;
  api.request = async (path) => {
    if (path === "/api/health") { healthRequested = true; return { ok: true, server: { build_id: "test" } }; }
    return connectedRequest(path);
  };
  settings.testConnection();
  await new Promise(setImmediate);
  assert.equal(healthRequested, true);
  assert.equal(settings.data.resultOk, true);
  api.request = connectedRequest;
  home.data.products = [{ ...apple, quantity: 0 }];
  home.adjustQuantity({ currentTarget: { dataset: { id: apple.id, delta: 1 } } });
  await new Promise(setImmediate);
  assert.ok(calls.includes(`/api/cart/items/${apple.id}/add`));
  assert.ok(!calls.includes("/api/scan-event"));
  console.log("Mini-app customer catalog, navigation and manual add flow passed");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
