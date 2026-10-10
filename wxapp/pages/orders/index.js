const sessionPage = require("../../utils/session-page");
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

Page(sessionPage.withSession({
  data: {
    orders: [],
    visibleOrders: [],
    activeFilter: "all",
    loading: false,
    error: "",
    page: 0,
    pageSize: 10,
    total: 0,
    hasMore: false,
    updatedAt: "",
  },

  onShow() {
    this.ordersVisible = true;
    return this.loadOrders({ forceRefresh: true });
  },

  onHide() {
    this.ordersVisible = false;
    this.orderRequestId = (this.orderRequestId || 0) + 1;
    this.loadPromise = null;
  },

  onUnload() {
    this.onHide();
  },

  onReachBottom() {
    return this.loadMore();
  },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    return this.loadOrders({ forceRefresh: true }).finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  loadOrders(options = {}) {
    const session = api.getSessionContext();
    if (this.loadPromise && !options.forceRefresh) return this.loadPromise;
    const append = Boolean(options.append);
    if (append && !this.data.hasMore) return Promise.resolve();
    const page = append ? this.data.page + 1 : 1;
    const filter = this.data.activeFilter;
    const requestId = this.orderRequestId = (this.orderRequestId || 0) + 1;
    const current = () => api.isSessionCurrent(session) && requestId === this.orderRequestId && this.ordersVisible !== false;
    const forceRefresh = Boolean(options.forceRefresh);
    const cachedOrders = !append && !forceRefresh && filter === "all" ? orderCache.getOrders().slice(0, this.data.pageSize) : this.data.orders;

    this.setData({
      orders: cachedOrders,
      visibleOrders: this.filterOrders(cachedOrders, filter),
      loading: true,
      error: "",
    });

    const query = `page=${page}&page_size=${this.data.pageSize}${filter === "all" ? "" : `&status=${encodeURIComponent(filter)}`}`;
    this.loadPromise = api.request(`/api/orders?${query}`)
      .then((payload) => {
        if (!current()) return;
        const incoming = withOrderImagesList(payload.orders || []);
        const merged = append ? [...this.data.orders, ...incoming] : incoming;
        const orders = Array.from(new Map(merged.map(order => [order.order_number, order])).values());
        // Only a fresh unfiltered first page is an authoritative cached list.
        if (!append && filter === "all") orderCache.putOrders(incoming);
        else incoming.forEach(order => orderCache.putOrder(order));
        this.setData({ orders, visibleOrders: this.filterOrders(orders, filter),
          page, total: Number(payload.total ?? orders.length), hasMore: Boolean(payload.has_more),
          updatedAt: new Date().toLocaleTimeString() });
      })
      .catch((error) => {if (!current()) return;
        if (api.isAuthError(error)) {
          wx.showToast({ title: "请先登录会员账号", icon: "none" });
          api.openMemberCenter();
          return;
        }
        const message = api.toUserMessage(error, "order");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!current()) return;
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
    if (filter === "cancelled") return values.filter(item => item.order_status === "cancelled");
    return values;
  },

  setOrderFilter(event) {
    const filter = String(event.currentTarget.dataset.filter || "all");
    if (!["all", "pending", "paid", "cancelled"].includes(filter) || filter === this.data.activeFilter) return;
    this.setData({
      activeFilter: filter,
      orders: [], visibleOrders: [], page: 0, total: 0, hasMore: false, updatedAt: "",
    });
    return this.loadOrders({ forceRefresh: true });
  },

  loadMore() {
    if (this.data.loading || !this.data.hasMore) return this.loadPromise || Promise.resolve();
    return this.loadOrders({ append: true });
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
    const session = api.getSessionContext();
    const orderNumber = event.currentTarget.dataset.orderNumber;
    if (!orderNumber) return;
    wx.showModal({
      title: "取消订单",
      content: "取消后该订单将无法继续支付，确定取消吗？",
      confirmText: "确认取消",
      confirmColor: "#b4443c",
      success: (result) => {if (!api.isSessionCurrent(session)) return;
        if (!result.confirm) return;
        api.request(`/api/orders/${encodeURIComponent(orderNumber)}/cancel`, {
          method: "POST",
          data: {},
        })
          .then((payload) => {if (!api.isSessionCurrent(session)) return;
            if (payload.order) orderCache.putOrder(payload.order);
            wx.showToast({ title: "订单已取消", icon: "success" });
            return this.loadOrders({ forceRefresh: true });
          })
          .catch((error) => { if (!api.isSessionCurrent(session)) return; return wx.showToast({
            title: api.toUserMessage(error, "order"),
            icon: "none",
          }); });
      },
    });
  },
}));
