const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const assets = require("../../utils/assets");

const CATEGORIES = ["全部", "数码", "食品", "饮料", "其他"];

function money(cents) {
  const value = Number(cents);
  return Number.isFinite(value) ? `¥${(value / 100).toFixed(2)}` : "¥0.00";
}

function categoryFor(product) {
  if (product.category) return product.category;
  const label = `${product.name || ""} ${product.recognition_label || ""}`.toLowerCase();
  if (/laptop|电脑|手机|cell phone|tablet|平板|mouse|keyboard|remote|鼠标|键盘|遥控/.test(label)) return "数码";
  if (/apple|banana|orange|sandwich|pizza|donut|cake|broccoli|carrot|hot dog|苹果|香蕉|橙子|三明治|披萨|甜甜圈|蛋糕|西兰花|胡萝卜|热狗|薯片|chips/.test(label)) return "食品";
  if (/bottle|drink|饮料|矿泉水|cup|杯|wine glass|红酒杯|饮品/.test(label)) return "饮料";
  return "其他";
}

function decorateProducts(products, cart) {
  const quantities = new Map(
    ((cart && cart.items) || []).map((item) => [item.product_id, Number(item.quantity || 0)]),
  );
  return (products || [])
    .filter((product) => product.active !== false)
    .map((product) => ({
      ...product,
      category: categoryFor(product),
      price_display: money(product.price_cents),
      image_url: assets.productImage(product),
      quantity: quantities.get(product.id) || 0,
    }));
}

Page(sessionPage.withSession({
  data: {
    categories: CATEGORIES,
    activeCategory: "全部",
    searchText: "",
    products: [],
    filteredProducts: [],
    cartItemCount: 0,
    loading: true,
    mutationBusy: false,
    error: "",
  },

  onShow() {
    this.loadCatalog();
  },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    this.loadCatalog().finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },
  openSettings() { wx.navigateTo({ url: "/pages/settings/index" }); },
  openProductMap(event) {
    const productId = Number(event.currentTarget.dataset.id);
    if (productId > 0) wx.navigateTo({ url: `/pages/store-map/index?product_id=${productId}` });
  },

  loadCatalog() {
    const session = api.getSessionContext();
    if (this.data.mutationBusy) return Promise.resolve();
    this.setData({ loading: true, error: "" });
    return Promise.all([
      api.request("/api/products"),
      api.request("/api/state").catch(api.optionalResult),
    ])
      .then(([catalog, state]) => {if (!api.isSessionCurrent(session)) return;
        const cart = state && state.cart ? state.cart : { items: [], item_count: 0 };
        const products = decorateProducts(catalog && catalog.products, cart);
        this.setData({
          categories: ["全部", ...new Set(products.map(product => product.category))],
          products,
          cartItemCount: Number(cart.item_count || 0),
          loading: false,
          error: "",
        });
        this.applyFilter();
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        this.setData({ loading: false, error: api.toUserMessage(error, "cart") });
      });
  },

  updateSearch(event) {
    this.setData({ searchText: event.detail.value || "" });
    this.applyFilter();
  },

  selectCategory(event) {
    this.setData({ activeCategory: event.currentTarget.dataset.category || "全部" });
    this.applyFilter();
  },

  applyFilter() {
    const keyword = String(this.data.searchText || "").trim().toLowerCase();
    const category = this.data.activeCategory;
    const filteredProducts = this.data.products.filter((product) => {
      const matchesCategory = category === "全部" || product.category === category;
      const matchesKeyword = !keyword || [product.name, product.recognition_label, product.sku]
        .some((value) => String(value || "").toLowerCase().includes(keyword));
      return matchesCategory && matchesKeyword;
    });
    this.setData({ filteredProducts });
  },

  adjustQuantity(event) {
    const session = api.getSessionContext();
    if (this.data.mutationBusy) return;
    const productId = Number(event.currentTarget.dataset.id);
    const delta = Number(event.currentTarget.dataset.delta);
    const product = this.data.products.find((item) => item.id === productId);
    if (!product || !Number.isFinite(delta) || !delta || (delta < 0 && !product.quantity)) return;

    if (delta < 0 && product.quantity === 1) {
      wx.showModal({
        title: "删除商品",
        content: `购物车中只剩 1 件${product.name || "该商品"}，继续减少将删除它。`,
        confirmText: "删除",
        cancelText: "取消",
        success: (result) => {if (!api.isSessionCurrent(session)) return;
          if (result.confirm) this.removeProduct(productId);
        },
      });
      return;
    }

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
      .then(() => { if (!api.isSessionCurrent(session)) return; return wx.showToast({
        title: delta > 0 ? "已加入购物车" : "已减少数量",
        icon: "success",
        duration: 700,
      }); })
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

  removeProduct(productId) {
    const session = api.getSessionContext();
    if (this.data.mutationBusy) return;
    this.setData({ mutationBusy: true, error: "" });
    api.request(`/api/cart/items/${productId}/remove`, {
      method: "POST",
      data: {},
    })
      .then((state) => { if (!api.isSessionCurrent(session)) return; return this.applyCartState(state); })
      .then(() => { if (!api.isSessionCurrent(session)) return; return wx.showToast({ title: "已删除商品", icon: "success", duration: 700 }); })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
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
    this.setData({ products, cartItemCount: Number(cart.item_count || 0) });
    this.applyFilter();
  },

  openCart() {
    wx.switchTab({ url: "/pages/cart/index" });
  },
}));
