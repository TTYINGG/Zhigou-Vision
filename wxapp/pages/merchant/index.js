const sessionPage = require("../../utils/session-page");
const access=require('../../utils/access');
const api=require('../../utils/api');
Page(sessionPage.withSession({
  data:{overview:null,error:'',entries:[{page:'merchant-gifts',title:'积分商城管理',note:'礼品、兑换积分、库存与上下架'},{page:'merchant-products',title:'商品与库存',note:'录入价格、用途、库存与货架层数'},{page:'knowledge',title:'门店知识库',note:'维护导购资料，推荐立即生效'},{page:'store-editor',title:'超市空间编辑',note:'墙体、货架、方向、楼层与模块库'},{page:'rag-demo',title:'知识推荐演示',note:'对比推荐效果，展示检索证据'}]},
  async onShow(){
    const session = api.getSessionContext();if(!await access.requireStaff())return;api.request('/api/admin/overview').then(data=>{ if (!api.isSessionCurrent(session)) return; return this.setData({overview:data.overview||data,error:''}); }).catch(error=>{ if (!api.isSessionCurrent(session)) return; return this.setData({error:api.toUserMessage(error)}); });},
  open(event){wx.navigateTo({url:'/pages/'+event.currentTarget.dataset.page+'/index'});},
  settings(){wx.navigateTo({url:'/pages/settings/index'});},
}));
