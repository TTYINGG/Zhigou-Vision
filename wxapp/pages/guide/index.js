const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const service = require("../../utils/supermarket");
const assets = require("../../utils/assets");

Page(sessionPage.withSession({
  data: { purpose: "", loading: false, error: "", plan: null, foundCount: 0 },
  onLoad(options) { if(options.purpose)this.setData({purpose:decodeURIComponent(options.purpose)}); },
  updatePurpose(event) { this.setData({ purpose: event.detail.value }); },
  chooseExample(event) { this.setData({ purpose: event.currentTarget.dataset.purpose }); },
  generatePlan() {
    const session = api.getSessionContext();
    if (this.data.loading) return;
    if (!this.data.purpose.trim()) { this.setData({ error: "请先描述这次购物的目的" }); return; }
    this.setData({ loading: true, error: "", plan: null, foundCount: 0 });
    service.plan(this.data.purpose.trim()).then(plan => {if (!api.isSessionCurrent(session)) return;
      plan.items = (plan.items || []).map(item => ({ ...item, found: false, imageDisplay: assets.productImage(item) }));
      this.setData({ plan });
    }).catch(error => {if (!api.isSessionCurrent(session)) return;
      this.setData({ error: api.toUserMessage(error) });
    }).finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ loading: false }); });
  },
  toggleFound(event) {
    const id = Number(event.currentTarget.dataset.id);
    const plan = this.data.plan;
    if (!plan) return;
    const items = plan.items.map(item => item.id === id ? { ...item, found: !item.found } : item);
    this.setData({ plan: { ...plan, items }, foundCount: items.filter(item => item.found).length });
  },
  async createDraft(){const session=api.getSessionContext();if(this.data.loading||!this.data.purpose.trim())return;this.setData({loading:true,error:''});try{const r=await api.request('/api/shopping/task-drafts',{method:'POST',data:{purpose:this.data.purpose}});if(api.isSessionCurrent(session))wx.navigateTo({url:'/pages/knowledge-draft/index?id='+r.proposal.id});}catch(e){if(api.isSessionCurrent(session))this.setData({error:api.toUserMessage(e)});}finally{if(api.isSessionCurrent(session))this.setData({loading:false});}},
  openSettings() { wx.navigateTo({ url: "/pages/settings/index" }); },
  openMap(event) { wx.navigateTo({ url: `/pages/store-map/index?product_id=${encodeURIComponent(event.currentTarget.dataset.id)}` }); },
  addProduct(event) {
    const session = api.getSessionContext();
    const id = Number(event.currentTarget.dataset.id);
    if (!id) return;
    api.request(`/api/cart/items/${id}/add`, { method: "POST", data: {} })
      .then(() => { if (!api.isSessionCurrent(session)) return; return wx.showToast({ title: "已加入购物车", icon: "success" }); })
      .catch(error => {if (!api.isSessionCurrent(session)) return;
        if (api.isAuthError(error)) return api.openMemberCenter();
        wx.showToast({ title: api.toUserMessage(error, "cart"), icon: "none" });
      });
  },
  openCart() { wx.switchTab({ url: "/pages/cart/index" }); },
}));
