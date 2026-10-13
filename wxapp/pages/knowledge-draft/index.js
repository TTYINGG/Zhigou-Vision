const api = require('../../utils/api');
const sessionPage = require('../../utils/session-page');
const core = require('../../utils/knowledge-task-core');

Page(sessionPage.withSession({
  data: {proposal:null,form:null,error:'',busy:false,pending:null,validation:'',conflict:false},
  onLoad(options) { this.id=options.id; this.generation=0; this.visible=false; },
  onShow() { this.visible=true; this.load(); },
  onHide() { this.visible=false; this.generation++; },
  onUnload() { this.onHide(); },
  onSessionReset() { this.generation++; if(this.visible)this.load(); },
  ticket() { return {context:api.getSessionContext(),generation:++this.generation}; },
  current(ticket) { return this.visible&&ticket.generation===this.generation&&api.isSessionCurrent(ticket.context); },
  key() { return core.storageKey(core.sessionScope(api.getSessionContext()),this.id); },
  persist() { wx.setStorageSync(this.key(),{form:this.data.form,pending:this.data.pending}); },
  validate() { let validation='';try{core.body(this.data.proposal,this.data.form,'validate');}catch(e){validation=e.message;}this.setData({validation}); },
  async load() {
    const ticket=this.ticket();this.setData({busy:true,error:''});
    try {
      const r=await api.request('/api/shopping/task-drafts/'+encodeURIComponent(this.id));
      if(!this.current(ticket))return;
      const proposal=core.validateResponse(r),saved=wx.getStorageSync(this.key());
      this.setData({proposal,form:saved?.form||core.form(proposal),pending:saved?.pending||null});this.validate();
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)});}
    finally{if(this.current(ticket))this.setData({busy:false});}
  },
  field(e) { this.setData({['form.'+e.currentTarget.dataset.field]:e.detail.value});this.persist();this.validate(); },
  row(e) { this.setData({['form.rows['+e.currentTarget.dataset.index+'].'+e.currentTarget.dataset.field]:e.detail.value});this.persist();this.validate(); },
  binding(e) { const n=e.currentTarget.dataset.index,b=this.data.form.rows[n].bindings[Number(e.detail.value)];this.setData({['form.rows['+n+'].binding']:b?core.bindingId(b):''});this.persist();this.validate(); },
  include(e) { this.setData({['form.rows['+e.currentTarget.dataset.index+'].included']:e.detail.value.length>0});this.persist();this.validate(); },
  ack(e) { this.setData({'form.acknowledged':e.detail.value.length>0});this.persist();this.validate(); },
  unlock() { this.setData({pending:null,conflict:false});this.persist(); },
  async scenario(e) {
    if(this.data.busy)return;const ticket=this.ticket();this.setData({busy:true,error:''});
    try {
      const r=await api.request('/api/shopping/task-drafts',{method:'POST',data:{purpose:this.data.proposal.purpose,scenario_id:e.currentTarget.dataset.id,...core.overrides(this.data.proposal)}});
      if(this.current(ticket))wx.redirectTo({url:'/pages/knowledge-draft/index?id='+core.validateResponse(r).id});
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)});}
    finally{if(this.current(ticket))this.setData({busy:false});}
  },
  async recompile() {
    if(this.data.busy)return;const ticket=this.ticket();this.setData({busy:true,error:''});
    try {
      const old=this.data.proposal,r=await api.request('/api/shopping/task-drafts',{method:'POST',data:{purpose:old.purpose,...(old.scenario?{scenario_id:old.scenario.id}:{}),...core.overrides(old)}});
      if(!this.current(ticket))return;
      const fresh=core.validateResponse(r),form=core.mergeForm(fresh,this.data.form);
      this.id=fresh.id;this.setData({proposal:fresh,form,pending:null,conflict:false});this.persist();this.validate();
      wx.redirectTo({url:'/pages/knowledge-draft/index?id='+fresh.id});
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)});}
    finally{if(this.current(ticket))this.setData({busy:false});}
  },
  async submit() {
    if(this.data.busy)return;const ticket=this.ticket();this.setData({busy:true,error:''});
    try {
      const pending=core.pending(this.data.proposal,this.data.form,this.data.pending,()=>Date.now().toString(36)+'-'+Math.random().toString(36).slice(2));
      this.setData({pending});this.persist();
      const r=await api.request('/api/shopping/task-drafts/'+this.id+'/confirm',{method:'POST',data:pending});
      if(!this.current(ticket))return;
      wx.removeStorageSync(this.key());wx.redirectTo({url:'/pages/task-assistant/index?taskId='+r.task.id});
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e),conflict:e.statusCode===409});}
    finally{if(this.current(ticket))this.setData({busy:false});}
  },
  catalog() { wx.switchTab({url:'/pages/catalog/index'}); },
  task() { wx.navigateTo({url:'/pages/task-assistant/index'+(this.data.proposal?.task_id?'?taskId='+this.data.proposal.task_id:'')}); }
}));
