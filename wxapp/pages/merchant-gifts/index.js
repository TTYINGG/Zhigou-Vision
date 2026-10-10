const sessionPage = require("../../utils/session-page");
const api=require('../../utils/api'),access=require('../../utils/access');
const empty=()=>({gift_code:'',name:'',description:'',points_cost:40,stock_quantity:0});
Page(sessionPage.withSession({data:{gifts:[],form:empty(),busy:false,error:'',message:'',change:'',fields:[{key:'gift_code',label:'礼品编码'},{key:'name',label:'礼品名称'},{key:'description',label:'礼品说明'},{key:'points_cost',label:'兑换积分'}]},
  async onShow(){
    const session = api.getSessionContext();if(await access.requireStaff())this.load();},
  async load(){
    const session = api.getSessionContext();try{const data=await sessionPage.awaitCurrent(session, api.request('/api/admin/gifts'));this.setData({gifts:data.gifts});}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}},
  field(e){this.setData({['form.'+e.currentTarget.dataset.key]:e.detail.value});},
  edit(e){if(this.data.busy)return;const gift=this.data.gifts.find(g=>g.id===Number(e.currentTarget.dataset.id));this.setData({form:{...gift},change:'',message:''});wx.pageScrollTo({scrollTop:0});},
  create(){if(!this.data.busy)this.setData({form:empty(),change:'',message:''});},
  async save(){
    const session = api.getSessionContext();if(this.data.busy)return;this.setData({busy:true,error:''});try{const f=this.data.form,data={gift_code:f.gift_code,name:f.name,description:f.description,points_cost:Number(f.points_cost)};if(!f.id)data.stock_quantity=Number(f.stock_quantity);await sessionPage.awaitCurrent(session, api.request('/api/admin/gifts'+(f.id?'/'+f.id:''),{method:f.id?'PUT':'POST',data}));this.setData({form:empty(),message:'礼品已保存，小程序商城重新进入即可看到'});await sessionPage.awaitCurrent(session, this.load());}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
  delta(e){this.setData({change:e.detail.value});},
  async stock(){
    const session = api.getSessionContext();if(this.data.busy||!this.data.form.id)return;this.setData({busy:true,error:''});try{const data=await sessionPage.awaitCurrent(session, api.request('/api/admin/gifts/'+this.data.form.id+'/stock',{method:'POST',data:{change_quantity:Number(this.data.change)}}));this.setData({'form.stock_quantity':data.gift.stock_quantity,change:'',message:'库存已调整'});await sessionPage.awaitCurrent(session, this.load());}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
  async toggle(e){
    const session = api.getSessionContext();if(this.data.busy)return;const gift=this.data.gifts.find(g=>g.id===Number(e.currentTarget.dataset.id));this.setData({busy:true,error:''});try{await sessionPage.awaitCurrent(session, api.request('/api/admin/gifts/'+gift.id+(gift.active?'/disable':'/enable'),{method:'POST'}));await sessionPage.awaitCurrent(session, this.load());}catch(error){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(error)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
}));
