const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const orderCache = require("../../utils/order-cache");
const assets = require("../../utils/assets");

function fetchOrderFromApi(orderNumber) {
  return api.request(`/api/orders/${encodeURIComponent(orderNumber)}`)
    .then((payload) => payload.order || null);
}

function getPointsText(order) {
  if (!order) return "";
  const awarded = Number(order.points_awarded || 0);
  if (awarded > 0) return `本单已获得 ${awarded} 积分`;
  if (order.payment_status === "pending" && order.order_status !== "cancelled") {
    const expected = Math.max(1, Math.floor((Number(order.total_cents || 0) + 500) / 1000));
    return `支付后预计获得 ${expected} 积分`;
  }
  return "订单未产生积分";
}

function getAmountBreakdown(order) {
  const total = order && order.total_display ? order.total_display : "¥0.00";
  return {
    subtotal: total,
    discount: "-¥0.00",
    pointsDeduction: "-¥0.00",
    payable: total,
  };
}

Page(sessionPage.withSession({
  data: {
    orderNumber: "",
    order: null,
    loading: true,
    error: "",
    missing: false,
    pointsText: "",
    amountBreakdown: { subtotal: "¥0.00", discount: "-¥0.00", pointsDeduction: "-¥0.00", payable: "¥0.00" },
  },

  onLoad(options) {
    const orderNumber = decodeURIComponent((options && options.orderNumber) || "");
    this.setData({ orderNumber });
  },

  onShow() { return this.loadOrder({ forceRefresh: true }); },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    this.loadOrder({ forceRefresh: true }).finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  loadOrder(options = {}) {
    const session = api.getSessionContext();
    const orderNumber = this.data.orderNumber;
    if (!orderNumber) {
      this.setData({
        loading: false,
        error: "缺少订单号",
        missing: false,
      });
      return Promise.resolve();
    }

    const forceRefresh = Boolean(options.forceRefresh);
    const cachedOrder = forceRefresh ? null : orderCache.getOrder(orderNumber);
    this.setData({
      order: cachedOrder || null,
      loading: true,
      error: "",
      missing: false,
    });

    return fetchOrderFromApi(orderNumber)
      .then((order) => {if (!api.isSessionCurrent(session)) return;
        orderCache.putOrder(order);
        this.setData({
          order: { ...order, items: (Array.isArray(order.items) ? order.items : []).map(assets.withProductImage) },
          loading: false,
          error: "",
          missing: false,
          pointsText: getPointsText(order),
          amountBreakdown: getAmountBreakdown(order),
        });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (api.isAuthError(error)) {
          wx.showToast({ title: "请先登录会员账号", icon: "none" });
          api.openMemberCenter();
          return;
        }
        if (error && error.code === "ORDER_NOT_FOUND") {
          orderCache.removeOrder(orderNumber);
          this.setData({
            order: null,
            loading: false,
            error: "",
            missing: true,
          });
          return;
        }

        this.setData({
          loading: false,
          error: api.toUserMessage(error, "order"),
          missing: false,
        });
      });
  },

  goBack() {
    wx.navigateBack({ delta: 1 });
  },

  continuePayment() {
    const order = this.data.order;
    if (!order || !order.order_number || order.payment_status !== "pending"
        || order.order_status === "cancelled") return;
    orderCache.putOrder(order);
    wx.navigateTo({
      url: `/pages/payment/index?orderNumber=${encodeURIComponent(order.order_number)}`,
    });
  },

  cancelOrder() {
    const session = api.getSessionContext();
    const order = this.data.order;
    if (!order || order.payment_status !== "pending" || order.order_status === "cancelled") return;
    wx.showModal({
      title: "取消订单",
      content: "取消后该订单将无法继续支付，确定取消吗？",
      confirmText: "确认取消",
      confirmColor: "#b4443c",
      success: (result) => {if (!api.isSessionCurrent(session)) return;
        if (!result.confirm) return;
        api.request(`/api/orders/${encodeURIComponent(order.order_number)}/cancel`, {
          method: "POST",
          data: {},
        })
          .then((payload) => {if (!api.isSessionCurrent(session)) return;
            if (!payload.order) throw new Error("订单状态更新失败");
            orderCache.putOrder(payload.order);
            this.setData({
              order: { ...payload.order, items: (Array.isArray(payload.order.items) ? payload.order.items : []).map(assets.withProductImage) },
              error: "",
              pointsText: "订单已取消，不发放积分",
            });
            wx.showToast({ title: "订单已取消", icon: "success" });
          })
          .catch((error) => { if (!api.isSessionCurrent(session)) return; return this.setData({ error: api.toUserMessage(error, "order") }); });
      },
    });
  },
}));
