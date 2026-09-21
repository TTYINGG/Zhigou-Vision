const access=require('../../utils/access');
const api=require('../../utils/api'),service=require('../../utils/supermarket');
const empty=()=>({title:'',content:'',source:'本店资料'});
Page({data:{documents:[],form:empty(),busy:false,error:'',message:''},async onShow(){if(!await access.requireStaff())return;this.load();},
  load(){return service.documents().then(data=>this.setData({documents:data.documents,error:''})).catch(e=>this.setData({error:api.toUserMessage(e)}));},
  field(e){this.setData({['form.'+e.currentTarget.dataset.key]:e.detail.value});},
  edit(e){if(this.data.busy)return;const doc=this.data.documents.find(d=>d.id===Number(e.currentTarget.dataset.id));this.setData({form:{...doc},message:''});},
  create(){if(!this.data.busy)this.setData({form:empty(),message:''});},
  async save(){if(this.data.busy)return;this.setData({busy:true,error:''});try{await service.saveDocument(this.data.form);this.setData({form:empty(),message:'已保存，下次推荐立即生效'});await this.load();}catch(e){this.setData({error:api.toUserMessage(e)});}finally{this.setData({busy:false});}},
  remove(e){if(this.data.busy)return;const id=Number(e.currentTarget.dataset.id);wx.showModal({title:'删除资料',content:'删除后不再用于推荐，是否继续？',success:async r=>{if(!r.confirm)return;this.setData({busy:true});try{await service.deleteDocument(id);if(this.data.form.id===id)this.setData({form:empty()});await this.load();}catch(error){this.setData({error:api.toUserMessage(error)});}finally{this.setData({busy:false});}}});},
});
