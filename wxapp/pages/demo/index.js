const api = require("../../utils/api");

function normalizeProducts(products, cart) {
  const quantities = new Map(
    ((cart && cart.items) || []).map((item) => [
      item.recognition_label,
      Number(item.quantity || 0),
    ]),
  );
  return (products || [])
    .filter((product) => product.recognition_mode === "vision")
    .map((product) => ({
      ...product,
      simulatorQuantity: quantities.get(product.recognition_label) || 0,
    }));
}

Page({
  openGuide() { wx.navigateTo({ url: "/pages/guide/index" }); },
  openMap() { wx.navigateTo({ url: "/pages/store-map/index" }); },
  openCart() { wx.switchTab({ url: "/pages/cart/index" }); },
  openOrders() { wx.switchTab({ url: "/pages/orders/index" }); },
  data: {
    products: [],
    filteredProducts: [],
    quickProducts: [],
    searchText: "",
    loading: false,
    mutationBusy: false,
    error: "",
    selectedCount: 0,
    selectedKinds: 0,
  },

  onShow() {
    if (!this.ensureDemoMode()) return;
    this.loadDemoData();
  },

  onPullDownRefresh() {
    if (!this.ensureDemoMode()) {
      wx.stopPullDownRefresh();
      return;
    }
    this.loadDemoData().finally(() => wx.stopPullDownRefresh());
  },

  ensureDemoMode() {
    if (Boolean(wx.getStorageSync("smartCartDemoModeEnabled"))) return true;
    wx.showToast({ title: "请先在设置中开启演示模式", icon: "none" });
    setTimeout(() => wx.navigateBack(), 300);
    return false;
  },

  loadDemoData() {
    if (this.data.loading || this.data.mutationBusy) return Promise.resolve();
    this.setData({ loading: true, error: "" });
    return Promise.all([
      api.request("/api/products", { timeout: 5000 }),
      api.request("/api/state", { timeout: 5000 }),
    ])
      .then(([catalog, state]) => {
        const products = normalizeProducts(catalog.products, state.cart);
        this.setData({
          products,
          quickProducts: products.slice(0, 6),
          loading: false,
          error: "",
        });
        this.applyFilter();
        this.updateSummary();
      })
      .catch((error) => {
        this.setData({
          loading: false,
          error: api.toUserMessage(error, "demo"),
        });
      });
  },

  updateSearch(event) {
    this.setData({ searchText: event.detail.value || "" });
    this.applyFilter();
  },

  clearSearch() {
    this.setData({ searchText: "" });
    this.applyFilter();
  },

  applyFilter() {
    const keyword = String(this.data.searchText || "").trim().toLowerCase();
    const filteredProducts = keyword
      ? this.data.products.filter((product) => [
        product.name,
        product.recognition_label,
        product.sku,
      ].some((value) => String(value || "").toLowerCase().includes(keyword)))
      : this.data.products;
    this.setData({ filteredProducts });
  },

  adjustProduct(event) {
    const label = String(event.currentTarget.dataset.label || "");
    const delta = Number(event.currentTarget.dataset.delta || 0);
    this.updateProductQuantity(label, delta);
  },

  updateProductQuantity(label, delta) {
    if (this.data.mutationBusy) return;
    if (!label || !Number.isFinite(delta) || !delta) return;
    const products = this.data.products.map((product) => (
      product.recognition_label === label
        ? {
          ...product,
          simulatorQuantity: Math.max(
            0,
            Number(product.simulatorQuantity || 0) + delta,
          ),
        }
        : product
    ));
    this.setData({ products });
    this.refreshDerivedLists();
  },

  addQuickProduct(event) {
    const label = String(event.currentTarget.dataset.label || "");
    this.updateProductQuantity(label, 1);
  },

  refreshDerivedLists() {
    const quantities = new Map(
      this.data.products.map((product) => [
        product.recognition_label,
        product.simulatorQuantity,
      ]),
    );
    this.setData({
      quickProducts: this.data.quickProducts.map((product) => ({
        ...product,
        simulatorQuantity: quantities.get(product.recognition_label) || 0,
      })),
    });
    this.applyFilter();
    this.updateSummary();
  },

  updateSummary() {
    const selected = this.data.products.filter(
      (product) => Number(product.simulatorQuantity) > 0,
    );
    this.setData({
      selectedKinds: selected.length,
      selectedCount: selected.reduce(
        (total, product) => total + Number(product.simulatorQuantity || 0),
        0,
      ),
    });
  },

  buildSnapshotItems() {
    return Object.fromEntries(
      this.data.products
        .filter((product) => Number(product.simulatorQuantity) > 0)
        .map((product) => [
          product.recognition_label,
          Number(product.simulatorQuantity),
        ]),
    );
  },

  addProducts() {
    return this.submitSnapshot(this.buildSnapshotItems(), "商品已添加");
  },

  clearSnapshot() {
    const products = this.data.products.map((product) => ({
      ...product,
      simulatorQuantity: 0,
    }));
    this.setData({ products });
    this.refreshDerivedLists();
    return this.submitSnapshot({}, "模拟数据已清空");
  },

  submitSnapshot(items, successMessage) {
    if (this.data.mutationBusy) return Promise.resolve();
    this.setData({ mutationBusy: true, error: "" });
    return api.request("/api/snapshot", {
      method: "POST",
      data: { items },
      timeout: 5000,
    })
      .then(() => {
        wx.showToast({ title: successMessage, icon: "success" });
      })
      .catch((error) => {
        const message = api.toUserMessage(error, "demo");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => this.setData({ mutationBusy: false }));
  },
});
