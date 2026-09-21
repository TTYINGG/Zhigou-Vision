const access=require('../../utils/access');
const service=require('../../utils/supermarket'),api=require('../../utils/api');
Page({onShow(){access.requireStaff();},data:{purpose:'赶早八，想边走边吃',busy:false,error:'',baseline:null,enhanced:null,examples:['赶早八，想边走边吃','去草地下午茶','朋友升职想庆功']},
  input(e){this.setData({purpose:e.detail.value});},example(e){if(this.data.busy)return;this.setData({purpose:e.currentTarget.dataset.purpose});this.run();},
  async run(){if(this.data.busy)return;this.setData({busy:true,error:'',baseline:null,enhanced:null});try{const [baseline,enhanced]=await Promise.all([service.plan(this.data.purpose,false),service.plan(this.data.purpose,true)]);this.setData({baseline,enhanced});}catch(e){this.setData({error:api.toUserMessage(e)});}finally{this.setData({busy:false});}},
  locate(e){wx.navigateTo({url:'/pages/store-map/index?product_id='+e.currentTarget.dataset.id});},
});
