const sessionPage = require("../../utils/session-page");
const access=require('../../utils/access');
const service=require('../../utils/supermarket'),api=require('../../utils/api');
Page(sessionPage.withSession({onShow(){access.requireStaff();},data:{purpose:'做番茄炒蛋要买什么',busy:false,error:'',baseline:null,enhanced:null,examples:['做番茄炒蛋要买什么','宿舍没有锅想买点便携食物','想煮香菇豆腐汤','和朋友吃火锅准备什么食材','赶早八，想边走边吃','去草地下午茶','朋友升职想庆功']},
  input(e){this.setData({purpose:e.detail.value});},example(e){if(this.data.busy)return;this.setData({purpose:e.currentTarget.dataset.purpose});this.run();},
  async run(){
    const session = api.getSessionContext();if(this.data.busy)return;this.setData({busy:true,error:'',baseline:null,enhanced:null});try{const [baseline,enhanced]=await sessionPage.awaitCurrent(session, Promise.all([service.plan(this.data.purpose,false),service.plan(this.data.purpose,true)]));this.setData({baseline,enhanced});}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
  locate(e){wx.navigateTo({url:'/pages/store-map/index?product_id='+e.currentTarget.dataset.id});},
}));
