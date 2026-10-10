const sessionPage = require("../../utils/session-page");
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
    image_url: assets.productImage(item),
  }));
}

Page(sessionPage.withSession({
  openFeature(event){const page=event.currentTarget.dataset.page;if(page==='catalog')wx.switchTab({url:'/pages/catalog/index'});else wx.navigateTo({url:'/pages/'+page+'/index'});},
  openGuide() { wx.navigateTo({ url: "/pages/guide/index" }); },
  openTask() { wx.navigateTo({ url: "/pages/task-assistant/index" }); },
  openMap() { wx.navigateTo({ url: "/pages/store-map/index" }); },
  openCatalog() { wx.switchTab({ url: "/pages/catalog/index" }); },
  openSettings() { wx.navigateTo({ url: "/pages/settings/index" }); },
  data: {
    features:[{page:'catalog',title:'商品目录',note:'查价格、看商品图、直接加购'},{page:'store-map',title:'门店地图',note:'快速找到商品所在货架'}],
    loading: true,
    error: "",
    needsConnection: false,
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
    const session = api.getSessionContext();
    this.loadHome().finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  refreshHome() {
    if (this.data.loading) return;
    this.loadHome(true);
  },

  loadHome(rotateRecommendations = false) {
    const session = api.getSessionContext();
    if (!api.getBaseUrl()) {
      this.setData({
        loading: false,
        needsConnection: true,
        error: "请先在连接设置中填写服务器地址",
        products: [],
        user: null,
        loggedIn: false,
        avatarText: "会",
        greeting: "欢迎来到智能购物",
        points: 0,
        deviceOnline: false,
        deviceText: "尚未连接门店服务器",
        cart: { item_count: 0, total_display: "¥0.00", items: [] },
        cartPoints: "结算后获得积分",
      });
      return Promise.resolve();
    }
    this.setData({ loading: true, error: "", needsConnection: false });
    const stateRequest = api.request("/api/state").catch(api.optionalResult);
    const productsRequest = api.request("/api/products");
    const memberRequest = api.getAuthToken()
      ? api.request("/api/member/summary").catch(api.optionalResult)
      : Promise.resolve(null);
    return Promise.all([stateRequest, productsRequest, memberRequest])
      .then(([state, productPayload, summary]) => {if (!api.isSessionCurrent(session)) return;
        const device = (state && state.device) || {};
        const cart = (state && state.cart) || { item_count: 0, total_display: "¥0.00", items: [] };
        const user = summary && summary.user ? summary.user : null;
        const availableProducts = (productPayload && Array.isArray(productPayload.products)
          ? productPayload.products : [])
          .filter((item) => item.active !== false);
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
      .catch((error) => { if (!api.isSessionCurrent(session)) return; return this.setData({ loading: false, needsConnection: true, products: [], error: api.toUserMessage(error, "service") }); });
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
    const session = api.getSessionContext();
    if (this.data.mutationBusy) return;
    const productId = Number(event.currentTarget.dataset.id);
    const delta = Number(event.currentTarget.dataset.delta);
    const product = this.data.products.find((item) => item.id === productId);
    if (!product || !Number.isFinite(delta) || !delta || (delta < 0 && !product.quantity)) return;

    this.setData({ mutationBusy: true, error: "" });
    const request = delta > 0
      ? api.request(`/api/cart/items/${productId}/add`, {
        method: "POST",
        data: {},
      })
      : api.request(`/api/cart/items/${productId}/decrement`, {
        method: "POST",
        data: { quantity: 1 },
      });

    request
      .then((state) => { if (!api.isSessionCurrent(session)) return; return this.applyCartState(state); })
      .then(() => { if (!api.isSessionCurrent(session)) return; return wx.showToast({ title: delta > 0 ? "已加入购物车" : "已减少数量", icon: "success" }); })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (api.isAuthError(error)) {
          api.openMemberCenter();
          return;
        }
        const message = api.toUserMessage(error, "cart");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ mutationBusy: false }); });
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

}));
