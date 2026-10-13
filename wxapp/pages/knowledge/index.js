const sessionPage = require("../../utils/session-page");
const access=require('../../utils/access');
const api=require('../../utils/api'),service=require('../../utils/supermarket');
const empty=()=>({title:'',content:'',source:'本店资料'});
Page(sessionPage.withSession({data:{documents:[],form:empty(),busy:false,error:'',message:''},async onShow(){
    const session = api.getSessionContext();if(!await access.requireStaff())return;this.load();},
  scenarios(){wx.navigateTo({url:"/pages/knowledge-scenarios/index"});},
  load(){
    const session = api.getSessionContext();return service.documents().then(data=>{ if (!api.isSessionCurrent(session)) return; return this.setData({documents:data.documents,error:''}); }).catch(e=>{ if (!api.isSessionCurrent(session)) return; return this.setData({error:api.toUserMessage(e)}); });},
  field(e){this.setData({['form.'+e.currentTarget.dataset.key]:e.detail.value});},
  edit(e){if(this.data.busy)return;const doc=this.data.documents.find(d=>d.id===Number(e.currentTarget.dataset.id));this.setData({form:{...doc},message:''});},
  create(){if(!this.data.busy)this.setData({form:empty(),message:''});},
  async save(){
    const session = api.getSessionContext();if(this.data.busy)return;this.setData({busy:true,error:''});try{await sessionPage.awaitCurrent(session, service.saveDocument(this.data.form));this.setData({form:empty(),message:'已保存，下次推荐立即生效'});await sessionPage.awaitCurrent(session, this.load());}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
  remove(e){
    const session = api.getSessionContext();if(this.data.busy)return;const id=Number(e.currentTarget.dataset.id),doc=this.data.documents.find(d=>d.id===id);if(!doc)return;wx.showModal({title:'删除资料',content:'仍关联场景的资料需要先解除关联，确认删除？',success:async r=>{if (!api.isSessionCurrent(session)) return;if(!r.confirm)return;this.setData({busy:true});try{await sessionPage.awaitCurrent(session, service.deleteDocument(id,doc.revision));if(this.data.form.id===id)this.setData({form:empty()});await sessionPage.awaitCurrent(session, this.load());}catch(error){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(error)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}}});},
}));
