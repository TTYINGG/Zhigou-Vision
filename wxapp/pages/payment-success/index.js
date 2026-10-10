const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const orderCache = require("../../utils/order-cache");

Page(sessionPage.withSession({
  data: { order: null, points: 0, orderNumber: "", loading: true },

  onLoad(options) {
    const orderNumber = decodeURIComponent((options && options.orderNumber) || "");
    const order = orderNumber ? orderCache.getOrder(orderNumber) : null;
    this.setData({ order, orderNumber, loading: !order });

  },

  onShow() {
    const session = api.getSessionContext();
    const orderNumber = this.data.orderNumber;
    this.setData({ order: orderNumber ? orderCache.getOrder(orderNumber) : null, points: 0, loading: true });
    if (!orderNumber) { this.setData({loading:false}); return Promise.resolve(); }
    return api.request(`/api/orders/${encodeURIComponent(orderNumber)}`)
      .then((payload) => {
        if (!api.isSessionCurrent(session)) return;
        orderCache.putOrder(payload.order);
        this.setData({ order: payload.order || null });
        return this.loadMemberPoints();
      })
      .catch((error) => { if (!api.isSessionCurrent(session)) return; this.setData({order:null, loading:false}); });
  },

  loadMemberPoints() {
    const session = api.getSessionContext();
    return api.request("/api/member/summary")
      .then((summary) => { if (!api.isSessionCurrent(session)) return; return this.setData({ points: Number(summary.user && summary.user.points || 0), loading: false }); })
      .catch(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ loading: false }); });
  },

  viewOrder() {
    if (!this.data.orderNumber) return;
    wx.redirectTo({ url: `/pages/order-detail/index?orderNumber=${encodeURIComponent(this.data.orderNumber)}` });
  },

  continueShopping() {
    wx.switchTab({ url: "/pages/cart/index" });
  },
}));
