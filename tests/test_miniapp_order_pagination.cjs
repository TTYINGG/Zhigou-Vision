const assert = require("node:assert/strict");
const api = require("../wxapp/utils/api");
const storage = {};
global.getApp = () => ({ globalData: {} });
global.wx = {
  getStorageSync: key => storage[key] || "",
  setStorageSync: (key, value) => { storage[key] = value; },
  removeStorageSync: key => { delete storage[key]; },
  showToast() {}, switchTab() {}, stopPullDownRefresh() {},
};
api.setBaseUrl("https://orders.example");
api.setAuthToken("test-order-member-token");
const orders = Array.from({ length: 25 }, (_, index) => ({
  order_number: `ORDER-${String(25 - index).padStart(3, "0")}`,
  payment_status: index % 3 === 0 ? "paid" : "pending",
  order_status: index % 5 === 0 && index % 3 !== 0 ? "cancelled" : "created",
  items: [],
}));
const calls = [];
let hold;
api.request = async path => {
  calls.push(path);
  const url = new URL(path, "https://orders.example");
  const page = Number(url.searchParams.get("page") || 1);
  const size = Number(url.searchParams.get("page_size") || 10);
  const status = url.searchParams.get("status") || "all";
  const rows = orders.filter(order => status === "all" ||
    (status === "pending" && order.payment_status === "pending" && order.order_status !== "cancelled") ||
    (status === "paid" && order.payment_status === "paid") ||
    (status === "cancelled" && order.order_status === "cancelled"));
  const payload = { orders: rows.slice((page - 1) * size, page * size),
    page, page_size: size, total: rows.length, has_more: page * size < rows.length };
  if (hold && status === "all") await hold;
  return payload;
};
let definition;
global.Page = value => { definition = value; };
require("../wxapp/pages/orders/index.js");
function createPage() {
  return { ...definition, data: JSON.parse(JSON.stringify(definition.data)),
    setData(values) { Object.assign(this.data, values); } };
}
const flush = () => new Promise(setImmediate);

async function main() {
  const page = createPage();
  await page.loadOrders({ forceRefresh: true });
  assert.equal(page.data.orders.length, 10);
  assert.equal(page.data.hasMore, true);
  await page.loadMore();
  assert.equal(page.data.orders.length, 20);
  await page.loadMore();
  assert.equal(page.data.orders.length, 25);
  assert.equal(new Set(page.data.orders.map(order => order.order_number)).size, 25);
  assert.equal(page.data.hasMore, false);
  const completedCalls = calls.length;
  await page.loadMore();
  assert.equal(calls.length, completedCalls);
  page.setOrderFilter({ currentTarget: { dataset: { filter: "paid" } } });
  await flush();
  assert.equal(page.data.orders.length, orders.filter(order => order.payment_status === "paid").length);
  assert.ok(page.data.orders.every(order => order.payment_status === "paid"));

  let release;
  hold = new Promise(resolve => { release = resolve; });
  const raced = createPage();
  const original = raced.loadOrders({ forceRefresh: true });
  raced.setOrderFilter({ currentTarget: { dataset: { filter: "cancelled" } } });
  await flush();
  assert.ok(raced.data.orders.length > 0);
  assert.ok(raced.data.orders.every(order => order.order_status === "cancelled"));
  release(); await original; await flush();
  assert.equal(raced.data.activeFilter, "cancelled");
  assert.ok(raced.data.orders.every(order => order.order_status === "cancelled"));
  assert.equal(raced.data.loading, false);
  console.log("Mini-app history pagination, global filters and stale list responses passed");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
