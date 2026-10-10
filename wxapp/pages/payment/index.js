const sessionPage = require("../../utils/session-page");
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

Page(sessionPage.withSession({
  data: {
    taskId: 0,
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
    this.setData({ orderNumber, taskId: Number(options && options.taskId) || 0 });
  },

  onShow() {
    this.paymentVisible = true;
    this.paymentGeneration = (this.paymentGeneration || 0) + 1;
    this.setData({ paymentBusy: false, paymentPhase: "ready", paymentStage: 0, paymentStatusText: "等待确认支付" });
    return this.loadOrder({ forceRefresh: true });
  },

  onHide() { this.stopPaymentWork(); },
  onUnload() { this.stopPaymentWork(); },
  onSessionReset() { this.stopPaymentWork(); },

  stopPaymentWork() {
    this.paymentVisible = false;
    this.paymentGeneration = (this.paymentGeneration || 0) + 1;
    if (this.paymentWaits) {
      this.paymentWaits.forEach((cancel) => cancel());
      this.paymentWaits.clear();
    }
  },

  capturePaymentWork() {
    return { session: api.getSessionContext(), generation: this.paymentGeneration || 0 };
  },

  isPaymentWorkActive(work) {
    return this.paymentVisible !== false && work.generation === (this.paymentGeneration || 0)
      && api.isSessionCurrent(work.session);
  },

  waitForPayment(milliseconds, work) {
    if (!this.isPaymentWorkActive(work)) return Promise.resolve(false);
    if (!this.paymentWaits) this.paymentWaits = new Set();
    return new Promise((resolve) => {
      const finish = (ready) => { clearTimeout(timer); this.paymentWaits.delete(cancel); resolve(ready); };
      const cancel = () => finish(false);
      const timer = setTimeout(() => finish(this.isPaymentWorkActive(work)), milliseconds);
      this.paymentWaits.add(cancel);
    });
  },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    this.loadOrder({ forceRefresh: true }).finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  loadOrder(options = {}) {
    const session = api.getSessionContext();
    const work = this.capturePaymentWork();
    const orderNumber = this.data.orderNumber;
    if (!orderNumber) {
      this.setData({ loading: false, error: "缺少订单号" });
      return Promise.resolve();
    }

    const cachedOrder = options.forceRefresh ? null : orderCache.getOrder(orderNumber);
    this.setData({
      order: cachedOrder || null,
      loading: true,
      error: "",
    });

    return fetchOrder(orderNumber)
      .then((order) => {if (!api.isSessionCurrent(session)) return;
        if (!order) throw new Error("订单不存在");
        orderCache.putOrder(order);
        if (!this.isPaymentWorkActive(work)) return;
        const displayOrder = { ...order, items: (Array.isArray(order.items) ? order.items : []).map(assets.withProductImage) };
        this.setData({ order: displayOrder, loading: false, error: "", pointsText: getPointsText(order), amountBreakdown: getAmountBreakdown(order) });
      })
      .catch((error) => {if (!this.isPaymentWorkActive(work)) return;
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

  async submitPayment() {
    const work = this.capturePaymentWork();
    const order = this.data.order;
    if (!this.isPaymentWorkActive(work) || !order || !order.order_number || this.data.paymentBusy) return;
    if (order.order_status === "cancelled" || order.payment_status === "paid") {
      this.openOrderDetail(); return;
    }
    const paymentMethod = this.data.paymentMethod;
    const startedAt = Date.now();
    this.setData({ paymentBusy: true, paymentPhase: "processing", paymentStage: 1,
      paymentStatusText: "正在发起付款", error: "" });
    try {
      if (!await this.waitForPayment(320, work)) return;
      if (!this.isPaymentWorkActive(work)) return;
      this.setData({ paymentStage: 2, paymentStatusText: "正在确认支付结果" });
      const payload = await api.request(`/api/orders/${encodeURIComponent(order.order_number)}/pay`, {
        method: "POST", data: { payment_method: paymentMethod },
      });
      if (!api.isSessionCurrent(work.session)) return;
      const paidOrder = payload.order;
      if (!paidOrder || paidOrder.payment_status !== "paid") throw new Error("支付状态未确认，请重试");
      // A submitted payment may finish while hidden. Cache only for its original session.
      orderCache.putOrder(paidOrder);
      if (!this.isPaymentWorkActive(work)) return;
      if (!await this.waitForPayment(Math.max(0, 900 - (Date.now() - startedAt)), work)) return;
      if (!this.isPaymentWorkActive(work)) return;
      this.setData({
        order: { ...paidOrder, items: (Array.isArray(paidOrder.items) ? paidOrder.items : []).map(assets.withProductImage) },
        pointsText: getPointsText(paidOrder), amountBreakdown: getAmountBreakdown(paidOrder),
        paymentPhase: "success", paymentStage: 3, paymentStatusText: "支付成功",
      });
      wx.showToast({ title: "支付成功", icon: "success" });
      if (!await this.waitForPayment(350, work)) return;
      if (!this.isPaymentWorkActive(work)) return;
      wx.redirectTo({ url: `/pages/payment-success/index?orderNumber=${encodeURIComponent(order.order_number)}${this.data.taskId ? '&taskId='+this.data.taskId : ''}` });
    } catch (error) {
      if (!this.isPaymentWorkActive(work)) return;
      this.setData({ paymentBusy: false, paymentPhase: "ready", paymentStage: 0,
        paymentStatusText: "等待确认支付", error: api.toUserMessage(error, "payment") });
    } finally {
      if (this.isPaymentWorkActive(work) && this.data.paymentPhase !== "success") this.setData({ paymentBusy: false });
    }
  },

  cancelOrder() {
    const session = api.getSessionContext();
    const work = this.capturePaymentWork();
    const order = this.data.order;
    if (!order || order.payment_status !== "pending"
        || order.order_status === "cancelled" || this.data.paymentBusy) return;
    wx.showModal({
      title: "取消订单",
      content: "取消后该订单将无法继续支付，确定取消吗？",
      confirmText: "确认取消",
      confirmColor: "#b4443c",
      success: (result) => {if (!this.isPaymentWorkActive(work)) return;
        if (!result.confirm) return;
        this.setData({ paymentBusy: true, error: "" });
        api.request(`/api/orders/${encodeURIComponent(order.order_number)}/cancel`, {
          method: "POST",
          data: {},
        })
          .then((payload) => {if (!api.isSessionCurrent(session)) return;
            const cancelledOrder = payload.order;
            if (!cancelledOrder) throw new Error("订单状态更新失败");
            orderCache.putOrder(cancelledOrder);
            if (!this.isPaymentWorkActive(work)) return;
            this.setData({
              order: { ...cancelledOrder, items: (Array.isArray(cancelledOrder.items) ? cancelledOrder.items : []).map(assets.withProductImage) },
              pointsText: "订单已取消，不发放积分",
              paymentStatusText: "订单已取消",
            });
            wx.showToast({ title: "订单已取消", icon: "success" });
          })
          .catch((error) => { if (!this.isPaymentWorkActive(work)) return; return this.setData({ error: api.toUserMessage(error, "payment") }); })
          .finally(() => { if (!this.isPaymentWorkActive(work)) return; return this.setData({ paymentBusy: false }); });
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
}));
