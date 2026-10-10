const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const orderCache = require("../../utils/order-cache");
const shoppingTask = require("../../utils/shopping-task");

Page(sessionPage.withSession({
  data: { order: null, points: 0, orderNumber: "", loading: true, taskId:0, taskResult:null, taskError:'' },

  onLoad(options) {
    const orderNumber = decodeURIComponent((options && options.orderNumber) || "");
    const order = orderNumber ? orderCache.getOrder(orderNumber) : null;
    this.setData({ order, orderNumber, loading: !order, taskId:Number(options && options.taskId)||0 });

  },

  onShow() {
    this.visible=true;this.generation=(this.generation||0)+1;
    this.loadTaskResult();
    const session = api.getSessionContext();
    const generation=this.generation;
    const orderNumber = this.data.orderNumber;
    this.setData({ order: orderNumber ? orderCache.getOrder(orderNumber) : null, points: 0, loading: true });
    if (!orderNumber) { this.setData({loading:false}); return Promise.resolve(); }
    return api.request(`/api/orders/${encodeURIComponent(orderNumber)}`)
      .then((payload) => {
        if (!api.isSessionCurrent(session)) return;
        orderCache.putOrder(payload.order);
        if(!this.visible||generation!==this.generation)return;
        this.setData({ order: payload.order || null });
        return this.loadMemberPoints();
      })
      .catch((error) => { if (!api.isSessionCurrent(session)||!this.visible||generation!==this.generation) return; this.setData({order:null, loading:false}); });
  },
  onHide(){this.visible=false;this.generation=(this.generation||0)+1;},
  onUnload(){this.onHide();},
  async loadTaskResult(){
    if(!this.data.taskId)return;const session=api.getSessionContext(),generation=this.generation;
    try{const data=await shoppingTask.client.result(this.data.taskId);if(!this.visible||generation!==this.generation||!api.isSessionCurrent(session))return;
      this.setData({taskResult:{statusText:shoppingTask.core.taskLabel(data.task.status),partial:data.task.status==='partial',requirements:data.task.requirements.map(r=>({...r,missing:Math.max(0,r.required_quantity-r.paid_allocated_quantity)}))},taskError:''});
    }catch(e){if(this.visible&&generation===this.generation&&api.isSessionCurrent(session))this.setData({taskError:e.message});}
  },
  openTask(){wx.navigateTo({url:'/pages/task-assistant/index?taskId='+this.data.taskId});},

  loadMemberPoints() {
    const session = api.getSessionContext();
    const generation=this.generation;
    return api.request("/api/member/summary")
      .then((summary) => { if (!api.isSessionCurrent(session)||!this.visible||generation!==this.generation) return; return this.setData({ points: Number(summary.user && summary.user.points || 0), loading: false }); })
      .catch(() => { if (!api.isSessionCurrent(session)||!this.visible||generation!==this.generation) return; return this.setData({ loading: false }); });
  },

  viewOrder() {
    if (!this.data.orderNumber) return;
    wx.redirectTo({ url: `/pages/order-detail/index?orderNumber=${encodeURIComponent(this.data.orderNumber)}` });
  },

  continueShopping() {
    wx.switchTab({ url: "/pages/cart/index" });
  },
}));
