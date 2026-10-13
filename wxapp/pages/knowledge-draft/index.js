const api = require('../../utils/api');
const sessionPage = require('../../utils/session-page');
const core = require('../../utils/knowledge-task-core');

Page(sessionPage.withSession({
  data: {proposal:null,form:null,error:'',message:'',busy:false,pending:null,validation:'',conflict:false,history:[],historyCursor:null,historyBusy:false,historyStatus:'draft',statuses:['未确认','已确认','已归档','全部']},
  onLoad(options) { this.id=options.id||''; this.generation=0; this.visible=false;this.historyGeneration=0; },
  onShow() { this.visible=true;this.setData({historyBusy:false});return this.load(); },
  onHide() { this.visible=false; this.generation++; },
  onUnload() { this.onHide(); },
  onSessionReset() { this.generation++;this.id=''; if(this.visible)this.load(); },
  ticket() { return {context:api.getSessionContext(),generation:++this.generation}; },
  current(ticket) { return this.visible&&ticket.generation===this.generation&&api.isSessionCurrent(ticket.context); },
  key() { return core.storageKey(core.sessionScope(api.getSessionContext()),this.id); },
  persist() { wx.setStorageSync(this.key(),{form:this.data.form,pending:this.data.pending,revision:this.data.proposal.revision}); },
  validate() { let validation='';try{core.body(this.data.proposal,this.data.form,'validate');}catch(e){validation=e.message;}this.setData({validation}); },
  async load() {
    const ticket=this.ticket();this.setData({busy:true,error:''});
    try {
      const r=await api.request('/api/shopping/task-drafts/'+(this.id?encodeURIComponent(this.id):'current'));
      if(!this.current(ticket))return;
      const proposal=this.id?core.validateResponse(r):core.validateCurrent(r);
      if(!proposal){this.setData({proposal:null,form:null,pending:null,validation:''});return;}
      this.id=proposal.id;const saved=wx.getStorageSync(this.key()),restored=core.restore(proposal,saved);
      this.setData({proposal,...restored,conflict:proposal.stale===true});this.validate();
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)});}
    finally{if(this.current(ticket))this.setData({busy:false});}
  },
  field(e) { this.setData({['form.'+e.currentTarget.dataset.field]:e.detail.value});this.persist();this.validate(); },
  row(e) { this.setData({['form.rows['+e.currentTarget.dataset.index+'].'+e.currentTarget.dataset.field]:e.detail.value});this.persist();this.validate(); },
  binding(e) { const n=e.currentTarget.dataset.index,b=this.data.form.rows[n].bindings[Number(e.detail.value)];this.setData({['form.rows['+n+'].binding']:b?core.bindingId(b):'',['form.rows['+n+'].bindingText']:b?b.title+' · '+b.unit_code:'请选择已核实需求单位'});this.persist();this.validate(); },
  include(e) { this.setData({['form.rows['+e.currentTarget.dataset.index+'].included']:e.detail.value.length>0});this.persist();this.validate(); },
  ack(e) { this.setData({'form.acknowledged':e.detail.value.length>0});this.persist();this.validate(); },
  unlock() { this.setData({pending:null,conflict:false,'form.acknowledged':false});this.persist();this.validate(); },
  async saveInput(){
    if(this.data.busy||this.data.pending)return;const ticket=this.ticket();this.setData({busy:true,error:'',message:''});
    try{const data=core.saveBody(this.data.proposal,this.data.form),r=await api.request('/api/shopping/task-drafts/'+this.id+'/input',{method:'PATCH',data});
      if(!this.current(ticket))return;const proposal=core.validateResponse(r);this.setData({proposal,form:core.form(proposal),message:'输入已保存到服务器，另一端可恢复；创建前请重新核对。'});this.persist();this.validate();
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)+'；本地输入仍保留，请重新读取服务器后核对。'});}
    finally{if(this.current(ticket))this.setData({busy:false});}
  },
  async loadHistory(more=false){
    if(this.data.historyBusy)return;const context=api.getSessionContext(),generation=++this.historyGeneration,lifecycle=this.generation;
    this.setData({historyBusy:true});
    const current=()=>this.visible&&generation===this.historyGeneration&&lifecycle===this.generation&&api.isSessionCurrent(context);
    try{const r=core.validateHistory(await api.request('/api/shopping/task-drafts?cursor='+(more?this.data.historyCursor:0)+'&limit=20&status='+this.data.historyStatus));
      if(!current())return;this.setData({history:more?[...this.data.history,...r.proposals]:r.proposals,historyCursor:r.next_cursor});
    }catch(e){if(current())this.setData({error:api.toUserMessage(e)});}finally{if(current())this.setData({historyBusy:false});}
  },
  historyFilter(e){this.setData({historyStatus:['draft','confirmed','archived','all'][Number(e.detail.value)]});this.loadHistory();},
  refreshHistory(){return this.loadHistory();},moreHistory(){return this.loadHistory(true);},
  openDraft(e){wx.navigateTo({url:'/pages/knowledge-draft/index?id='+Number(e.currentTarget.dataset.id)});},
  async decide(content){const context=api.getSessionContext(),generation=this.generation;return new Promise(resolve=>wx.showModal({title:'采购草稿',content,success:r=>resolve(this.visible&&generation===this.generation&&api.isSessionCurrent(context)&&r.confirm===true),fail:()=>resolve(false)}));},
  async archive(){
    if(this.data.busy||this.data.pending||!await this.decide('归档此草稿？任务、订单和购物车不会改变。'))return;
    const ticket=this.ticket();this.setData({busy:true});
    try{const r=await api.request('/api/shopping/task-drafts/'+this.id+'/archive',{method:'POST',data:{expected_revision:this.data.proposal.revision}});
      if(!this.current(ticket))return;this.setData({proposal:core.validateResponse(r),pending:null});wx.removeStorageSync(this.key());this.validate();
    }catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)});}finally{if(this.current(ticket))this.setData({busy:false});}
  },
  async remove(){
    if(this.data.busy||!await this.decide('永久清理已归档且未确认的草稿？'))return;
    const ticket=this.ticket();this.setData({busy:true});
    try{await api.request('/api/shopping/task-drafts/'+this.id,{method:'DELETE'});if(!this.current(ticket))return;wx.removeStorageSync(this.key());wx.redirectTo({url:'/pages/knowledge-draft/index'});}
    catch(e){if(this.current(ticket))this.setData({error:api.toUserMessage(e)});}finally{if(this.current(ticket))this.setData({busy:false});}
  },
  async scenario(e) {
    if(this.data.busy)return;const ticket=this.ticket();this.setData({busy:true,error:''});
    try {
      const r=await api.request('/api/shopping/task-drafts',{method:'POST',data:{purpose:this.data.proposal.purpose,scenario_id:e.currentTarget.dataset.id,...core.overrides(this.data.proposal)}});
      if(!this.current(ticket))return;
      const fresh=core.validateResponse(r),form=core.mergeForm(fresh,this.data.form);
      this.id=fresh.id;this.setData({proposal:fresh,form,pending:null,conflict:false});this.persist();
      wx.redirectTo({url:'/pages/knowledge-draft/index?id='+fresh.id});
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
