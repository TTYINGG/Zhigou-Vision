const api = require("../../utils/api");
const orderCache = require("../../utils/order-cache");
const assets = require("../../utils/assets");

function withOrderImages(order) {
  if (!order || typeof order !== "object") return order;
  return { ...order, items: (Array.isArray(order.items) ? order.items : []).map(assets.withProductImage) };
}

function withOrderImagesList(orders) {
  return (Array.isArray(orders) ? orders : []).map(withOrderImages);
}

Page({
  data: {
    orders: [],
    visibleOrders: [],
    activeFilter: "all",
    loading: false,
    error: "",
  },

  onShow() {
    this.loadOrders();
  },

  onPullDownRefresh() {
    this.loadOrders({ forceRefresh: true }).finally(() => wx.stopPullDownRefresh());
  },

  loadOrders(options = {}) {
    if (this.loadPromise) return this.loadPromise;
    const forceRefresh = Boolean(options.forceRefresh);
    const cachedOrders = forceRefresh ? [] : orderCache.getOrders();

    this.setData({
      orders: cachedOrders.length ? cachedOrders : this.data.orders,
      visibleOrders: this.filterOrders(cachedOrders.length ? cachedOrders : this.data.orders, this.data.activeFilter),
      loading: true,
      error: "",
    });

    this.loadPromise = api.request("/api/orders")
      .then((payload) => {
      const orders = withOrderImagesList(payload.orders || []);
        orderCache.putOrders(orders);
        this.setData({ orders, visibleOrders: this.filterOrders(orders, this.data.activeFilter) });
      })
      .catch((error) => {
        if (api.isAuthError(error)) {
          wx.showToast({ title: "请先登录会员账号", icon: "none" });
          api.openMemberCenter();
          return;
        }
        const message = api.toUserMessage(error, "order");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {
        this.loadPromise = null;
        this.setData({ loading: false });
      });

    return this.loadPromise;
  },

  filterOrders(orders, filter) {
    const values = Array.isArray(orders) ? orders : [];
    if (filter === "pending") {
      return values.filter((item) => item.payment_status === "pending" && item.order_status !== "cancelled");
    }
    if (filter === "paid") {
      return values.filter((item) => item.payment_status === "paid");
    }
    return values;
  },

  setOrderFilter(event) {
    const filter = String(event.currentTarget.dataset.filter || "all");
    if (!["all", "pending", "paid"].includes(filter)) return;
    this.setData({
      activeFilter: filter,
      visibleOrders: this.filterOrders(this.data.orders, filter),
    });
  },

  reloadOrders() {
    return this.loadOrders({ forceRefresh: true });
  },

  startShopping() {
    wx.switchTab({ url: "/pages/cart/index" });
  },

  openOrderDetail(event) {
    const orderNumber = event.currentTarget.dataset.orderNumber;
    if (!orderNumber) return;
    wx.navigateTo({
      url: `/pages/order-detail/index?orderNumber=${encodeURIComponent(orderNumber)}`,
    });
  },

  continuePayment(event) {
    const orderNumber = event.currentTarget.dataset.orderNumber;
    const order = this.data.orders.find((item) => item.order_number === orderNumber);
    if (!order || order.payment_status !== "pending" || order.order_status === "cancelled") return;
    orderCache.putOrder(order);
    wx.navigateTo({
      url: `/pages/payment/index?orderNumber=${encodeURIComponent(orderNumber)}`,
    });
  },

  cancelOrder(event) {
    const orderNumber = event.currentTarget.dataset.orderNumber;
    if (!orderNumber) return;
    wx.showModal({
      title: "取消订单",
      content: "取消后该订单将无法继续支付，确定取消吗？",
      confirmText: "确认取消",
      confirmColor: "#b4443c",
      success: (result) => {
        if (!result.confirm) return;
        api.request(`/api/orders/${encodeURIComponent(orderNumber)}/cancel`, {
          method: "POST",
          data: {},
        })
          .then((payload) => {
            if (payload.order) orderCache.putOrder(payload.order);
            wx.showToast({ title: "订单已取消", icon: "success" });
            return this.loadOrders({ forceRefresh: true });
          })
          .catch((error) => wx.showToast({
            title: api.toUserMessage(error, "order"),
            icon: "none",
          }));
      },
    });
  },
});
