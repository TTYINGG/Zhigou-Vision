const api = require("./api");
const STORAGE_KEY = "smartCartOrderCache";
const MAX_ORDER_COUNT = 20;
const MAX_CACHE_AGE_MS = 5 * 60 * 1000;

function now() {
  return Date.now();
}

function emptyCache() {
  return { scope: api.getSessionContext(), orders: [] };
}

function cloneOrder(order) {
  return order ? JSON.parse(JSON.stringify(order)) : null;
}

function isFresh(record, timestamp) {
  return Boolean(
    record
      && record.order
      && record.order.order_number
      && timestamp - record.cachedAt <= MAX_CACHE_AGE_MS
  );
}

function mergeOrder(existing, incoming) {
  if (!existing) return cloneOrder(incoming);
  if (existing.items && existing.items.length && (!incoming.items || !incoming.items.length)) {
    return Object.assign({}, incoming, { items: existing.items });
  }
  return Object.assign({}, existing, incoming);
}

function persist(cache) {
  try {
    wx.setStorageSync(STORAGE_KEY, Object.assign({}, cache, { scope: api.getSessionContext() }));
  } catch (error) {
    // Ignore cache persistence failures and fall back to fresh API reads.
  }
  return cache;
}

function readCache() {
  try {
    const cache = wx.getStorageSync(STORAGE_KEY);
    if (!cache || cache.scope !== api.getSessionContext() || typeof cache !== "object" || !Array.isArray(cache.orders)) {
      return emptyCache();
    }
    return cache;
  } catch (error) {
    return emptyCache();
  }
}

function pruneCache(cache) {
  const timestamp = now();
  const orders = (cache.orders || [])
    .filter((record) => isFresh(record, timestamp))
    .sort((left, right) => right.cachedAt - left.cachedAt)
    .slice(0, MAX_ORDER_COUNT);
  return persist({ orders });
}

function upsertOrders(orders) {
  const timestamp = now();
  const nextByNumber = {};

  pruneCache(readCache()).orders.forEach((record) => {
    nextByNumber[record.order.order_number] = {
      cachedAt: record.cachedAt,
      order: cloneOrder(record.order),
    };
  });

  orders.forEach((order) => {
    if (!order || !order.order_number) return;
    const existing = nextByNumber[order.order_number];
    nextByNumber[order.order_number] = {
      cachedAt: timestamp,
      order: mergeOrder(existing && existing.order, order),
    };
  });

  const nextCache = {
    orders: Object.keys(nextByNumber)
      .map((orderNumber) => nextByNumber[orderNumber])
      .sort((left, right) => right.cachedAt - left.cachedAt)
      .slice(0, MAX_ORDER_COUNT),
  };

  persist(nextCache);
}

function getOrders() {
  return pruneCache(readCache()).orders.map((record) => cloneOrder(record.order));
}

function putOrders(orders) {
  persist(emptyCache());
  upsertOrders(Array.isArray(orders) ? orders : []);
  return getOrders();
}

function getOrder(orderNumber) {
  if (!orderNumber) return null;
  const record = pruneCache(readCache()).orders.find((item) => item.order.order_number === orderNumber);
  return record ? cloneOrder(record.order) : null;
}

function putOrder(order) {
  if (!order || !order.order_number) return null;
  upsertOrders([order]);
  return getOrder(order.order_number);
}

function clearOrders() {
  persist(emptyCache());
}

function removeOrder(orderNumber) {
  if (!orderNumber) return;
  const cache = pruneCache(readCache());
  persist({
    orders: cache.orders.filter((record) => record.order.order_number !== orderNumber),
  });
}

module.exports = {
  clearOrders,
  getOrder,
  getOrders,
  putOrder,
  putOrders,
  removeOrder,
};
