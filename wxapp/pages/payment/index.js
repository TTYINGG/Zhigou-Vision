const api = require("../../utils/api");
const orderCache = require("../../utils/order-cache");
const assets = require("../../utils/assets");

const PAYMENT_METHODS = {
  wechat_demo: "微信支付（演示）",
  alipay_demo: "支付宝（演示）",
};

function fetchOrder(orderNumber) {
  return api.request(`/api/orders/${encodeURIComponent(orderNumber)}`)
    .then((payload) => payload.order || null);
}

function wait(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

function getPointsText(order) {
  if (!order) return "支付后按消费金额获得积分";
  const awarded = Number(order.points_awarded || 0);
  if (awarded > 0) return `本单已获得 ${awarded} 积分`;
  const expected = Math.max(1, Math.floor((Number(order.total_cents || 0) + 500) / 1000));
  return `支付后预计获得 ${expected} 积分`;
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

Page({
  data: {
    orderNumber: "",
    order: null,
    loading: true,
    error: "",
    paymentMethod: "wechat_demo",
    paymentMethodText: PAYMENT_METHODS.wechat_demo,
    paymentBusy: false,
    paymentPhase: "ready",
    paymentStage: 0,
    paymentStatusText: "等待确认支付",
    pointsText: "支付后按消费金额获得积分",
    amountBreakdown: { subtotal: "¥0.00", discount: "-¥0.00", pointsDeduction: "-¥0.00", payable: "¥0.00" },
  },

  onLoad(options) {
    const orderNumber = decodeURIComponent((options && options.orderNumber) || "");
    this.setData({ orderNumber });
    this.loadOrder();
  },

  onPullDownRefresh() {
    this.loadOrder({ forceRefresh: true }).finally(() => wx.stopPullDownRefresh());
  },

  loadOrder(options = {}) {
    const orderNumber = this.data.orderNumber;
    if (!orderNumber) {
      this.setData({ loading: false, error: "缺少订单号" });
      return Promise.resolve();
    }

    const cachedOrder = options.forceRefresh ? null : orderCache.getOrder(orderNumber);
    this.setData({
      order: cachedOrder || this.data.order,
      loading: true,
      error: "",
    });

    return fetchOrder(orderNumber)
      .then((order) => {
        if (!order) throw new Error("订单不存在");
        orderCache.putOrder(order);
        const displayOrder = { ...order, items: (Array.isArray(order.items) ? order.items : []).map(assets.withProductImage) };
        this.setData({ order: displayOrder, loading: false, error: "", pointsText: getPointsText(order), amountBreakdown: getAmountBreakdown(order) });
      })
      .catch((error) => {
        if (api.isAuthError(error)) {
          wx.showToast({ title: "请先登录会员账号", icon: "none" });
          api.openMemberCenter();
          return;
        }
        this.setData({
          loading: false,
          error: api.toUserMessage(error, "payment"),
        });
      });
  },

  selectPaymentMethod(event) {
    if (this.data.paymentBusy) return;
    const method = event.currentTarget.dataset.method;
    if (!PAYMENT_METHODS[method]) return;
    this.setData({
      paymentMethod: method,
      paymentMethodText: PAYMENT_METHODS[method],
    });
  },

  submitPayment() {
    const order = this.data.order;
    if (!order || !order.order_number || this.data.paymentBusy) return;
    if (order.order_status === "cancelled") {
      this.openOrderDetail();
      return;
    }
    if (order.payment_status === "paid") {
      this.openOrderDetail();
      return;
    }

    const startedAt = Date.now();
    this.setData({
      paymentBusy: true,
      paymentPhase: "processing",
      paymentStage: 1,
      paymentStatusText: "正在发起付款",
      error: "",
    });

    (async () => {
      try {
        await wait(320);
        this.setData({ paymentStage: 2, paymentStatusText: "正在确认支付结果" });
        const payload = await api.request(`/api/orders/${encodeURIComponent(order.order_number)}/pay`, {
          method: "POST",
          data: { payment_method: this.data.paymentMethod },
        });
        const paidOrder = payload.order;
        if (!paidOrder || paidOrder.payment_status !== "paid") {
          throw new Error("支付状态未确认，请重试");
        }

        await wait(Math.max(0, 900 - (Date.now() - startedAt)));
        orderCache.putOrder(paidOrder);
        this.setData({
          order: { ...paidOrder, items: (Array.isArray(paidOrder.items) ? paidOrder.items : []).map(assets.withProductImage) },
          pointsText: getPointsText(paidOrder),
          paymentPhase: "success",
          paymentStage: 3,
          paymentStatusText: "支付成功",
        });
        wx.showToast({ title: "支付成功", icon: "success" });
        await wait(350);
        wx.redirectTo({
          url: `/pages/payment-success/index?orderNumber=${encodeURIComponent(order.order_number)}`,
        });
      } catch (error) {
        this.setData({
          paymentBusy: false,
          paymentPhase: "ready",
          paymentStage: 0,
          paymentStatusText: "等待确认支付",
          error: api.toUserMessage(error, "payment"),
        });
      } finally {
        if (this.data.paymentPhase !== "success") {
          this.setData({ paymentBusy: false });
        }
      }
    })();
  },

  cancelOrder() {
    const order = this.data.order;
    if (!order || order.payment_status !== "pending"
        || order.order_status === "cancelled" || this.data.paymentBusy) return;
    wx.showModal({
      title: "取消订单",
      content: "取消后该订单将无法继续支付，确定取消吗？",
      confirmText: "确认取消",
      confirmColor: "#b4443c",
      success: (result) => {
        if (!result.confirm) return;
        this.setData({ paymentBusy: true, error: "" });
        api.request(`/api/orders/${encodeURIComponent(order.order_number)}/cancel`, {
          method: "POST",
          data: {},
        })
          .then((payload) => {
            const cancelledOrder = payload.order;
            if (!cancelledOrder) throw new Error("订单状态更新失败");
            orderCache.putOrder(cancelledOrder);
            this.setData({
              order: { ...cancelledOrder, items: (Array.isArray(cancelledOrder.items) ? cancelledOrder.items : []).map(assets.withProductImage) },
              pointsText: "订单已取消，不发放积分",
              paymentStatusText: "订单已取消",
            });
            wx.showToast({ title: "订单已取消", icon: "success" });
          })
          .catch((error) => this.setData({ error: api.toUserMessage(error, "payment") }))
          .finally(() => this.setData({ paymentBusy: false }));
      },
    });
  },

  openOrderDetail() {
    const orderNumber = this.data.orderNumber;
    if (!orderNumber) return;
    wx.redirectTo({
      url: `/pages/order-detail/index?orderNumber=${encodeURIComponent(orderNumber)}`,
    });
  },
});
