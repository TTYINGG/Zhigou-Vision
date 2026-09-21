const api = require("../../utils/api");
const assets = require("../../utils/assets");

function money(cents) {
  const value = Number(cents);
  return Number.isFinite(value) ? `¥${(value / 100).toFixed(2)}` : "¥0.00";
}

function chooseRecommendations(items, previousItems) {
  const previousIds = new Set((previousItems || []).map((item) => item.id));
  const freshItems = items.filter((item) => !previousIds.has(item.id));
  const pool = freshItems.length >= 4 ? freshItems : items.slice();
  for (let index = pool.length - 1; index > 0; index -= 1) {
    const randomIndex = Math.floor(Math.random() * (index + 1));
    [pool[index], pool[randomIndex]] = [pool[randomIndex], pool[index]];
  }
  return pool.slice(0, 4);
}

function decorateRecommendations(items, cart) {
  const quantities = new Map(
    ((cart && cart.items) || []).map((item) => [item.product_id, Number(item.quantity || 0)]),
  );
  return items.map((item) => ({
    ...item,
    quantity: quantities.get(item.id) || 0,
    price_display: money(item.price_cents),
    visual_text: String(item.name || "商品").slice(0, 1),
    image_url: assets.productImage(item.id),
  }));
}

Page({
  openFeature(event){wx.navigateTo({url:'/pages/'+event.currentTarget.dataset.page+'/index'});},
  openGuide() { wx.navigateTo({ url: "/pages/guide/index" }); },
  openMap() { wx.navigateTo({ url: "/pages/store-map/index" }); },
  data: {
    features:[{page:'guide',title:'智能采购',note:'知识推荐与商品清单'},{page:'store-map',title:'立体地图',note:'多楼层商品定位'},{page:'catalog',title:'商品目录',note:'查看价格与库存'},{page:'merchant',title:'商家工作台',note:'商品、知识与空间'},{page:'rag-demo',title:'推荐演示',note:'对比效果与检索来源'},{page:'settings',title:'连接设置',note:'服务器与演示模式'}],
    loading: true,
    error: "",
    user: null,
    loggedIn: false,
    avatarText: "会",
    greeting: "欢迎来到智能购物",
    points: 0,
    products: [],
    mutationBusy: false,
    deviceOnline: false,
    deviceText: "识别终端连接中",
    cart: { item_count: 0, total_display: "¥0.00", items: [] },
    cartPoints: "结算后获得积分",
  },

  onShow() {
    this.loadHome();
  },

  onPullDownRefresh() {
    this.loadHome().finally(() => wx.stopPullDownRefresh());
  },

  refreshHome() {
    if (this.data.loading) return;
    this.loadHome(true);
  },

  loadHome(rotateRecommendations = false) {
    this.setData({ loading: true, error: "" });
    const stateRequest = api.request("/api/state").catch(() => null);
    const productsRequest = api.request("/api/products").catch(() => ({ products: [] }));
    const memberRequest = api.getAuthToken()
      ? api.request("/api/member/summary").catch(() => null)
      : Promise.resolve(null);
    return Promise.all([stateRequest, productsRequest, memberRequest])
      .then(([state, productPayload, summary]) => {
        const device = (state && state.device) || {};
        const cart = (state && state.cart) || { item_count: 0, total_display: "¥0.00", items: [] };
        const user = summary && summary.user ? summary.user : null;
        const availableProducts = (productPayload && Array.isArray(productPayload.products)
          ? productPayload.products : [])
          .filter((item) => item.active !== false && item.recognition_mode === "vision");
        const recommendedItems = (rotateRecommendations
          ? chooseRecommendations(availableProducts, this.data.products)
          : availableProducts.slice(0, 4));
        const products = decorateRecommendations(recommendedItems, cart);
        const itemCount = Number(cart.item_count || 0);
        const totalCents = Number(cart.total_cents || 0);
        this.setData({
          user,
          loggedIn: Boolean(user),
          avatarText: user && user.nickname ? user.nickname.charAt(0) : "会",
          greeting: user && user.nickname ? `你好，${user.nickname}` : "欢迎来到智能购物",
          points: user ? Number(user.points || 0) : 0,
          products,
          cart,
          cartPoints: itemCount ? `预计获得 ${Math.max(1, Math.floor((totalCents + 500) / 1000))} 积分` : "结算后获得积分",
          deviceOnline: Boolean(device.connected || device.responsive),
          deviceText: device.connected || device.responsive ? "智能识别已连接" : "识别终端暂时离线",
          loading: false,
        });
      })
      .catch((error) => this.setData({ loading: false, error: api.toUserMessage(error, "service") }));
  },

  startShopping() {
    wx.switchTab({ url: "/pages/cart/index" });
  },

  openCart() {
    wx.switchTab({ url: "/pages/cart/index" });
  },

  openOrders() {
    wx.switchTab({ url: "/pages/orders/index" });
  },

  openMember() {
    wx.switchTab({ url: "/pages/member/index" });
  },

  openMall() {
    wx.navigateTo({ url: "/pages/points-mall/index" });
  },

  adjustQuantity(event) {
    if (this.data.mutationBusy) return;
    const productId = Number(event.currentTarget.dataset.id);
    const delta = Number(event.currentTarget.dataset.delta);
    const product = this.data.products.find((item) => item.id === productId);
    if (!product || !Number.isFinite(delta) || !delta || (delta < 0 && !product.quantity)) return;

    this.setData({ mutationBusy: true, error: "" });
    const request = delta > 0
      ? api.request("/api/scan-event", {
        method: "POST",
        data: {
          label: product.recognition_label,
          event_id: `home-${Date.now()}-${productId}-${Math.random().toString(36).slice(2, 8)}`,
          confidence: 1,
        },
      })
      : api.request(`/api/cart/items/${productId}/decrement`, {
        method: "POST",
        data: { quantity: 1 },
      });

    request
      .then((state) => this.applyCartState(state))
      .then(() => wx.showToast({ title: delta > 0 ? "已加入购物车" : "已减少数量", icon: "success" }))
      .catch((error) => {
        const message = api.toUserMessage(error, "cart");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => this.setData({ mutationBusy: false }));
  },

  applyCartState(state) {
    const cart = state && state.cart ? state.cart : state;
    if (!cart || !Array.isArray(cart.items)) return;
    const quantities = new Map(cart.items.map((item) => [item.product_id, Number(item.quantity || 0)]));
    const products = this.data.products.map((product) => ({
      ...product,
      quantity: quantities.get(product.id) || 0,
    }));
    const itemCount = Number(cart.item_count || 0);
    const totalCents = Number(cart.total_cents || 0);
    this.setData({
      products,
      cart,
      cartPoints: itemCount ? `预计获得 ${Math.max(1, Math.floor((totalCents + 500) / 1000))} 积分` : "结算后获得积分",
    });
  },

});
