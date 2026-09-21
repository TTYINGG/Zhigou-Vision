const api = require("../../utils/api");
const orderCache = require("../../utils/order-cache");

Page({
  data: { order: null, points: 0, orderNumber: "", loading: true },

  onLoad(options) {
    const orderNumber = decodeURIComponent((options && options.orderNumber) || "");
    const order = orderNumber ? orderCache.getOrder(orderNumber) : null;
    this.setData({ order, orderNumber, loading: !order });
    if (order) this.loadMemberPoints();
  },

  loadMemberPoints() {
    return api.request("/api/member/summary")
      .then((summary) => this.setData({ points: Number(summary.user && summary.user.points || 0), loading: false }))
      .catch(() => this.setData({ loading: false }));
  },

  viewOrder() {
    if (!this.data.orderNumber) return;
    wx.redirectTo({ url: `/pages/order-detail/index?orderNumber=${encodeURIComponent(this.data.orderNumber)}` });
  },

  continueShopping() {
    wx.switchTab({ url: "/pages/cart/index" });
  },
});
