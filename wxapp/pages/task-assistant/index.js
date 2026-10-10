const api=require('../../utils/api'),sessionPage=require('../../utils/session-page'),assets=require('../../utils/assets');
const {core,client,request,storage}=require('../../utils/shopping-task');
const clone=value=>JSON.parse(JSON.stringify(value));
function newId(){return 'wx-task-'+Date.now().toString(36)+'-'+Array.from({length:4},()=>Math.floor(Math.random()*0x100000000).toString(16)).join('');}
const freshDraft=()=>({purpose:'',people:'',budget:'',requirements:[],excluded_product_ids:[]});
Page(sessionPage.withSession({
  data:{stage:'task',stages:[{key:'task',title:'需求确认'},{key:'plans',title:'方案比较'},{key:'execute',title:'执行取货'},{key:'check',title:'终端核验'},{key:'diff',title:'差异结算'},{key:'result',title:'结果历史'}],
    task:null,plans:[],history:[],products:[],events:[],pending:[],round:null,cart:null,reconciliation:null,route:null,result:null,layout:null,
    loading:false,busy:false,error:'',localError:'',warnings:[],unintegrated:false,editing:false,draft:freshDraft(),manual:{productId:0,quantity:1,reason:'用户人工确认或数量修正'},
    pickedValues:{},candidateChoices:{},eventQuantities:{},start:{floor_id:'',x:'',z:''},floorId:'',selectedShelf:'',routeSegments:[],planItems:[],frame:'',statusText:'',budgetText:'',orderNumber:'',paid:false,active:false},
  onLoad(options){this.taskId=Number(options.taskId)||undefined;this.generation=0;},
  async onShow(){
    this.visible=true;const generation=++this.generation,session=api.getSessionContext();this.setData({loading:true,localError:''});
    try{const summary=await api.request('/api/member/summary');if(!this.current(generation,session))return;this.identity=summary.user.id;
      if(!this.controller)this.controller=core.createController({client,request,storage,newId,context:api.getSessionContext,identity:()=>this.identity?api.getBaseUrl()+'|'+this.identity:null,
        changed:value=>{if(this.visible)this.render(value);}});
      await this.controller.resume(this.taskId);if(!this.current(generation,session))return;await this.controller.history();this.camera(generation,session);
    }catch(e){if(this.current(generation,session))this.setData({loading:false,error:api.toUserMessage(e,'member')});}
  },
  onHide(){this.visible=false;this.generation=(this.generation||0)+1;this.controller?.stop();clearTimeout(this.frameTimer);},
  onUnload(){this.onHide();this.controller=null;},
  onSessionReset(){this.controller?.stop();this.controller=null;this.identity=null;this.taskId=undefined;clearTimeout(this.frameTimer);this.generation=(this.generation||0)+1;if(this.visible)this.onShow();},
  current(generation,session){return this.visible&&generation===this.generation&&api.isSessionCurrent(session);},
  render(value){
    const {draft:serverDraft,...presentation}=value;
    const product=id=>value.products.find(p=>p.id===id),task=value.task;
    const plans=value.plans.map(p=>({...p,totalText:core.money(p.total_cents),statusText:core.solverLabel(p.solver_status),acceptable:['OPTIMAL','FEASIBLE'].includes(p.solver_status),
      accepted:task?.accepted_plan_id===p.id,details:core.planDetails(p),walkingSegments:core.routeSegments(p.walking_route),stockRows:(p.stock_snapshot||[]).map(v=>({...v,priceText:core.money(v.price_cents)})),items:p.items.map(i=>({...i,priceText:core.money(i.price_cents),image:assets.productImage(product(i.product_id)||{id:i.product_id})})),
      allocations:p.allocations.map(a=>({...a,title:task?.requirements.find(r=>r.key===a.requirement_key)?.title||'需求'})),
      explanations:p.explanations.map(e=>({...e,evidenceText:(e.evidence_refs||[]).join('、')}))}));
    const selectedPlan=value.plans.find(p=>p.id===task?.accepted_plan_id)||task?.plan;
    const events=value.events.map(e=>({...e,sourceText:core.sourceLabel(e.source),statusText:e.status==='confirmed'?'用户已确认':e.status==='ignored'?'用户已忽略':e.status==='expired'?'轮次结束后失效':'待确认',selectedIndex:Math.max(0,e.candidates.findIndex(c=>c.product_id===this.data.candidateChoices[e.id])),
      candidates:e.candidates.map(c=>({...c,priceText:core.money(c.price_cents),profileText:core.profileText(c.purchase_profile),matches:(c.match_explanations||[]).map(m=>({...m,text:`符合需求 ${m.title}：每销售单位供给 ${m.units_supplied} ${m.unit_code}，来源：${m.verification_source}。${m.locked?'用户锁定':m.preferred?'用户偏好':'业务匹配'}`})),image:assets.productImage(product(c.product_id)||{id:c.product_id})}))}));
    const requirements=(task?.requirements||[]).map(r=>({...r,missingPaid:Math.max(0,r.required_quantity-r.paid_allocated_quantity)}));
    let segments=[];try{segments=core.routeSegments(value.route);}catch(e){this.setData({localError:e.message});}
    const reconciliation=value.reconciliation?{...value.reconciliation,details:core.reconciliationDetails(value.reconciliation),totalText:core.money(value.reconciliation.total_cents),
      requirements:value.reconciliation.requirements.map(r=>({...r,title:task?.requirements.find(q=>q.key===r.key)?.title||'需求'})),
      extras:value.reconciliation.extras.map(e=>({...e,name:product(e.product_id)?.name||'商品'}))}:null;
    const result=value.result,order=result?.order||task?.order;
    const update={...presentation,catalogRows:(value.catalog?.requirements||[]).map(r=>({...r,label:r.title+' · '+r.unit_code})),activities:(task?.activities||[]).map(a=>({...a,text:typeof a==='string'?a:a.summary||'历史记录未提供说明'})),task:task?{...task,requirements}:null,plans,events,pending:value.round?.status==='active'?events.filter(e=>e.status==='pending'):[],reconciliation,
      processed:events.filter(e=>e.status!=='pending'),
      lockProducts:[{name:'不锁定'},...value.products],products:value.products.map(p=>({...p,excludedForm:this.data.draft.excluded_product_ids.includes(p.id)})),
      history:value.history.map(t=>({...t,statusText:core.taskLabel(t.status)})),routeSegments:segments,
      planItems:(selectedPlan?.items||[]).map(i=>({...i,location:product(i.product_id)?.location_display||'尚未维护位置',cartQuantity:value.cart?.items?.find(p=>p.product_id===i.product_id)?.quantity||0})),
      statusText:core.taskLabel(task?.status),budgetText:task?.budget_cents===null?'未设置':core.money(task?.budget_cents),active:task?.status==='active',
      paid:order?.payment_status==='paid',orderNumber:order?.order_number||'',cartTotal:core.money(value.cart?.total_cents)};
    update.orderCancelled=order?.order_status==='cancelled';
    if(value.layout&&!this.data.floorId){update.floorId=value.layout.floors[0]?.id||'';update.start={...this.data.start,floor_id:update.floorId};}
    this.setData(update);
  },
  changeStage(e){const stage=e.currentTarget.dataset.stage;this.setData({stage,localError:''});if(stage==='diff'&&this.data.active&&!this.data.busy&&!this.data.loading)return this.controller?.reconcile();},
  reload(){this.setData({localError:''});return this.controller?.refresh(this.taskId||this.data.task?.id);},
  retryPending(e){return this.controller?.retryPending(e.currentTarget.dataset.operation);},
  onPullDownRefresh(){const generation=this.generation,session=api.getSessionContext();Promise.resolve(this.reload()).finally(()=>{if(this.current(generation,session))wx.stopPullDownRefresh();});},
  updateDraft(e){this.setData({['draft.'+e.currentTarget.dataset.field]:e.detail.value});},
  updateRequirement(e){const {index,field}=e.currentTarget.dataset;this.setData({[`draft.requirements[${index}].${field}`]:e.detail.value});},
  mandatory(e){this.setData({[`draft.requirements[${e.currentTarget.dataset.index}].mandatory`]:e.detail.value});},
  addRequirement(){this.setData({'draft.requirements':[...this.data.draft.requirements,{key:'',title:'',required_quantity:1,unit_code:'',mandatory:true,accepted_product_ids:[],preferred_product_ids:[],locked_product_id:null,products:this.data.products.map(p=>({...p,allowed:false,preferred:false}))}]});},
  catalogRequirement(e){const index=Number(e.currentTarget.dataset.index),row=this.data.catalog?.requirements[Number(e.detail.value)];if(!row)return;try{const selected=core.catalogRequirement(this.data.catalog.requirements,row.key+'|'+row.unit_code);this.setData({[`draft.requirements[${index}]`]:{...selected,products:this.data.products.map(p=>({...p,allowed:false,preferred:false})),lockedName:'不锁定'}});}catch(error){this.setData({localError:error.message});}},
  retrySuggestion(){return this.data.suggestionObjective==='less_walking'?this.plan({currentTarget:{dataset:{objective:'less_walking'}}}):this.controller?.retrySuggestion();},
  rounds(){return this.controller?.rounds();},moreRounds(){return this.controller?.rounds(true);},
  selectRound(e){return this.controller?.selectRound(Number(e.currentTarget.dataset.id));},
  removeRequirement(e){this.setData({'draft.requirements':this.data.draft.requirements.filter((_,i)=>i!==Number(e.currentTarget.dataset.index))});},
  exclude(e){const ids=e.detail.value.map(Number);this.setData({'draft.excluded_product_ids':ids,products:this.data.products.map(p=>({...p,excludedForm:ids.includes(p.id)}))});},
  allowed(e){const index=e.currentTarget.dataset.index,field=e.currentTarget.dataset.field,ids=e.detail.value.map(Number),row=this.data.draft.requirements[index];
    this.setData({[`draft.requirements[${index}].${field}`]:ids,[`draft.requirements[${index}].products`]:this.data.products.map(p=>({...p,allowed:(field==='accepted_product_ids'?ids:row.accepted_product_ids).includes(p.id),preferred:(field==='preferred_product_ids'?ids:row.preferred_product_ids).includes(p.id)}))});},
  lock(e){const index=Number(e.detail.value)-1,row=e.currentTarget.dataset.index;this.setData({[`draft.requirements[${row}].locked_product_id`]:index<0?null:this.data.products[index].id,[`draft.requirements[${row}].lockedName`]:index<0?'不锁定':this.data.products[index].name});},
  async preview(){const d=this.data.draft,data=await this.controller?.preview({purpose:d.purpose,people:d.people===''?null:Number(d.people)});if(data)this.copyDraft(data.draft);},
  copyDraft(task){this.setData({editing:true,draft:{...this.data.draft,purpose:task.purpose,budget:task.budget_cents===null?'':(task.budget_cents/100).toFixed(2),requirements:clone(task.requirements).map(r=>({...r,lockedName:this.data.products.find(p=>p.id===r.locked_product_id)?.name||'不锁定',products:this.data.products.map(p=>({...p,allowed:r.accepted_product_ids.includes(p.id),preferred:r.preferred_product_ids.includes(p.id)}))})),excluded_product_ids:[...task.excluded_product_ids]},products:this.data.products.map(p=>({...p,excludedForm:task.excluded_product_ids.includes(p.id)}))});},
  edit(){this.copyDraft(this.data.task);this.setData({stage:'task'});},
  async save(){
    try{const d=this.data.draft;if(!d.purpose.trim())throw new Error('请填写采购目的');if(d.budget!==''&&!/^\d+(\.\d{1,2})?$/.test(String(d.budget)))throw new Error('预算最多保留两位小数');
      const [a,b='']=String(d.budget).split('.'),body={purpose:d.purpose.trim(),budget_cents:d.budget===''?null:Number(a)*100+Number(b.padEnd(2,'0')),requirements:core.requirements(d.requirements),excluded_product_ids:d.excluded_product_ids};
      const result=this.data.active?await this.controller.edit(body):await this.controller.create(body);
      if(result){this.taskId=result.task.id;this.setData({editing:false,stage:'plans'});if(!this.data.active)await this.controller.refresh(this.taskId);}
    }catch(e){this.setData({localError:e.message});}
  },
  async confirm(content,title){const generation=this.generation,session=api.getSessionContext();return new Promise(resolve=>wx.showModal({title,content,success:r=>resolve(this.current(generation,session)&&r.confirm===true),fail:()=>resolve(false)}));},
  async lifecycle(e){const action=e.currentTarget.dataset.action;if(await this.confirm(action==='cancel'?'取消任务？购物车商品由你自行处理。':'归档此任务？','任务操作'))await this.controller.lifecycle(action);},
  plan(e){const objective=e.currentTarget.dataset.objective;if(objective==='less_walking'){const start=this.data.start;if(!start.floor_id||start.x===''||start.z===''||!Number.isFinite(Number(start.x))||!Number.isFinite(Number(start.z))){this.setData({localError:'请在执行取货中主动确认起点楼层与 x/z（米）'});return;}return this.controller?.plan(objective,!!this.data.task?.accepted_plan_id,{floor_id:start.floor_id,x:Number(start.x),z:Number(start.z)});}return this.controller?.plan(objective,!!this.data.task?.accepted_plan_id);},
  plans(){return this.controller?.plans();},morePlans(){return this.controller?.plans(true);},
  accept(e){const p=this.controller.state.plans.find(p=>p.id===Number(e.currentTarget.dataset.id));if(p)this.controller.accept(p);},
  pickedInput(e){this.setData({[`pickedValues.${e.currentTarget.dataset.id}`]:Number(e.detail.value)});},
  pickedConfirm(e){const id=Number(e.currentTarget.dataset.id),q=this.data.pickedValues[id];if(!Number.isInteger(q)||q<0||q>10000){this.setData({localError:'请确认 0 至 10000 的整数已取数量'});return;}this.controller?.picked(id,q);},
  manualProduct(e){this.setData({'manual.productId':this.data.products[Number(e.detail.value)]?.id||0});},
  manualInput(e){this.setData({['manual.'+e.currentTarget.dataset.field]:e.detail.value});},
  async manualConfirm(){const m=this.data.manual,q=Number(m.quantity);if(!m.productId||!Number.isInteger(q)||q<0||q>10000){this.setData({localError:'请选择商品，并确认 0 至 10000 的销售数量'});return;}if(await this.confirm('将所选 SKU 购物车绝对数量改为 '+q+'？','人工确认数量'))await this.controller.cart(m.productId,q,m.reason);},
  async beginRound(e){const mode=e.currentTarget.dataset.mode;if(await this.confirm(mode==='device'?'请主动清空镜头，再逐件放入；每个类别事件需确认 SKU 与数量。':'开始全手动轮次，不生成视觉事件。','开始核验轮次'))await this.controller.beginRound(mode);},
  async closeRound(){if(await this.confirm('剩余待确认事件将失效，不代表已购买。确认结束本轮？','结束核验轮次'))await this.controller.closeRound();},
  async device(e){const generation=this.generation,session=api.getSessionContext();if(this.deviceBusy)return;this.deviceBusy=true;try{await api.request('/api/cart/device/'+e.currentTarget.dataset.action,{method:'POST',data:{}});if(this.current(generation,session))await this.reload();}catch(error){if(this.current(generation,session))this.setData({localError:api.toUserMessage(error,'device')});}finally{this.deviceBusy=false;}},
  candidate(e){this.setData({[`candidateChoices.${e.currentTarget.dataset.event}`]:Number(e.currentTarget.dataset.product)});},
  eventQuantity(e){this.setData({[`eventQuantities.${e.currentTarget.dataset.id}`]:Number(e.detail.value)});},
  async decide(e){const event=this.controller.state.events.find(v=>v.id===Number(e.currentTarget.dataset.id)),ignore=e.currentTarget.dataset.ignore===true;
    const productId=this.data.candidateChoices[event.id],quantity=this.data.eventQuantities[event.id]??1;
    if(!ignore&&(!productId||!Number.isInteger(quantity)||quantity<1||quantity>10000)){this.setData({localError:'请主动选择候选 SKU 并确认数量'});return;}
    if(await this.confirm(ignore?'忽略此类别事件，不修改购物车？':'确认实物是所选 SKU，并加入 '+quantity+' 个销售单位？',ignore?'忽略事件':'SKU 与数量确认'))await this.controller.decision(event,productId,quantity,ignore);
  },
  reconcile(){return this.controller?.reconcile();},
  moreRoundHistory(){return this.controller?.roundHistory();},
  async checkout(){const data=await this.controller?.reconcile();if(!data)return;const r=data.reconciliation;
    if(r.pending_event_count||r.over_budget||r.stock_conflicts?.length||r.excluded_product_ids?.length){this.setData({localError:'请先处理未决事件、预算、库存或排除冲突，再重新核对'});return;}
    if(!await this.confirm(r.complete?'按最新购物车创建待支付订单？':'仍有缺项，确认继续下单？支付后任务保留具体缺项。','任务结算'))return;
    const result=await this.controller.checkout(!r.complete);if(result)wx.navigateTo({url:'/pages/payment/index?orderNumber='+encodeURIComponent(result.order.order_number)+'&taskId='+result.task.id});
  },
  startInput(e){this.setData({['start.'+e.currentTarget.dataset.field]:e.detail.value});},
  startFloor(e){const id=this.data.layout.floors[Number(e.detail.value)].id;this.setData({'start.floor_id':id,floorId:id});},
  displayFloor(e){this.setData({floorId:this.data.layout.floors[Number(e.detail.value)].id,selectedShelf:''});},
  async routeRequest(){const start=this.data.start;if(!start.floor_id||start.x===''||start.z===''){this.setData({localError:'请主动确认楼层与起点 x/z（米）'});return;}await this.controller.route({floor_id:start.floor_id,x:Number(start.x),z:Number(start.z)});},
  async arrived(e){const p=this.data.route.pickup_points.find(p=>p.product_id===Number(e.currentTarget.dataset.id));if(!p)return;if(await this.confirm('你已实际到达此取货点？确认后以此为新起点。','确认到达')){this.setData({start:{floor_id:p.floor_id,x:p.x,z:p.z},floorId:p.floor_id});await this.routeRequest();}},
  routeSelect(e){this.setData({selectedShelf:e.detail.id});},routeError(e){this.setData({localError:e.detail.message});},
  map(e){wx.navigateTo({url:'/pages/store-map/index?view=3d&product_id='+Number(e.currentTarget.dataset.id)});},
  catalog(){wx.switchTab({url:'/pages/catalog/index'});},cart(){wx.switchTab({url:'/pages/cart/index'});},login(){api.openMemberCenter();},
  history(){return this.controller?.history();},moreHistory(){return this.controller?.history(true);},
  historyTask(e){this.taskId=Number(e.currentTarget.dataset.id);this.controller?.refresh(this.taskId);},
  async newTask(e){const old=this.data.task,remaining=e?.currentTarget?.dataset?.remaining===true;this.taskId=undefined;await this.controller.refresh();if(!this.data.task){if(remaining&&old)this.copyDraft({...old,purpose:old.purpose+'（补购草稿）',budget_cents:null,requirements:old.requirements.filter(r=>r.required_quantity>r.paid_allocated_quantity).map(r=>({...r,required_quantity:r.required_quantity-r.paid_allocated_quantity}))});else this.setData({draft:freshDraft()});this.setData({editing:true,stage:'task'});}},
  order(){if(this.data.orderNumber)wx.navigateTo({url:'/pages/payment/index?orderNumber='+encodeURIComponent(this.data.orderNumber)+'&taskId='+this.data.task.id});},
  async camera(generation,session){
    try{const data=await api.request('/api/state');if(!this.current(generation,session))return;
      const frame=data.device?.cart_binding==='mine'&&data.camera?.available&&!data.camera?.stale?await api.download('/api/camera/frame?sequence='+data.camera.sequence+'&t='+Date.now()):'';
      if(this.current(generation,session))this.setData({frame});}
    catch{if(this.current(generation,session))this.setData({frame:''});}
    if(this.current(generation,session))this.frameTimer=setTimeout(()=>this.camera(generation,session),3000);
  },
  frameError(){this.setData({frame:''});},
}));
