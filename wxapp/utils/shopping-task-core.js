(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory();
  else root.ShoppingTask=factory();
})(typeof window!=='undefined'?window:this,function(){
  const VERSION='1.0.2';
  const SUPPORTED_VERSIONS=['1.0.0','1.0.1',VERSION];
  const error=(message,code)=>Object.assign(new Error(message),{code});
  const id=value=>{if(!Number.isSafeInteger(value)||value<=0)throw error('任务或商品编号无效','INVALID_REQUEST');return value;};
  const money=value=>Number.isSafeInteger(value)?`¥${(value/100).toFixed(2)}`:'金额待核实';
  const solverLabel=value=>({OPTIMAL:'已证明所选目标最优',FEASIBLE:'已找到可行方案，未证明最优',INFEASIBLE:'已证明当前条件不可行',UNKNOWN:'求解尚未确定，可调整条件后重试'}[value]||'求解状态待核实');
  const taskLabel=value=>({active:'执行中',awaiting_payment:'订单待支付',completed:'任务完成',partial:'任务部分完成',cancelled:'已取消',archived:'已归档'}[value]||'状态待核实');
  const sourceLabel=value=>value==='serial'?'设备类别事件':value==='http'?'后端输入（不等同真实识别）':value==='contract_fixture'?'契约 Mock 输入':'服务器记录的输入';
  function createClient(request){
    async function call(path,method='GET',body,field){
      let data;
      try{data=await request('/api'+path,{method,body});}
      catch(e){
        if([404,405].includes(e.status||e.statusCode)&&!e.data?.api_version&&!['TASK_NOT_FOUND','ROUND_NOT_FOUND','EVENT_NOT_FOUND','PRODUCT_NOT_FOUND'].includes(e.code))
          throw error('任务接口未联调，请等待后端交付；现有目录和购物车仍可使用','NOT_INTEGRATED');
        throw e;
      }
      if(!data||!SUPPORTED_VERSIONS.includes(data.api_version))throw error('任务接口版本未经客户端适配，请联系维护人员','API_CONTRACT_MISMATCH');
      if(field&&field!=='catalog'&&!(field in data))throw error('任务接口返回数据不完整','INVALID_RESPONSE');
      const invalid=()=>{throw error('任务接口字段类型与契约不一致','INVALID_RESPONSE');};
      if(['tasks','plans','events','bindings','rules'].includes(field)&&!Array.isArray(data[field]))invalid();
      if(field==='task'&&data.task!==null){
        const task=data.task;
        if(!Number.isSafeInteger(task.id)||task.id<1||!Number.isSafeInteger(task.task_revision)||task.task_revision<1||!Number.isSafeInteger(task.cart_revision)||task.cart_revision<0||!Array.isArray(task.requirements))invalid();
        if(!['active','awaiting_payment','completed','partial','cancelled','archived'].includes(task.status))invalid();
        if(task.requirements.some(r=>!r||typeof r.key!=='string'||typeof r.title!=='string'||typeof r.unit_code!=='string'||typeof r.mandatory!=='boolean'||!Number.isSafeInteger(r.required_quantity)||r.required_quantity<1||['planned_quantity','user_picked_quantity','confirmed_allocated_quantity','ordered_allocated_quantity','paid_allocated_quantity'].some(k=>!Number.isSafeInteger(r[k])||r[k]<0)))invalid();
      }
      if(field==='task'&&data.task===null&&path!=='/shopping/tasks/current')invalid();
      if(field==='plan'&&(!data.plan||!['OPTIMAL','FEASIBLE','INFEASIBLE','UNKNOWN'].includes(data.plan.solver_status)||!Array.isArray(data.plan.items)||!Array.isArray(data.plan.allocations)))invalid();
      if(field==='events'&&data.events.some(e=>!e||!Number.isSafeInteger(e.id)||!Array.isArray(e.candidates)||!['pending','confirmed','ignored','expired'].includes(e.status)))invalid();
      if(field==='events'&&data.events.some(e=>e.candidates.some(c=>!c||!Number.isSafeInteger(c.product_id)||!Number.isSafeInteger(c.price_cents)||!Number.isSafeInteger(c.stock_quantity)||typeof c.excluded!=='boolean')))invalid();
      if(field==='reconciliation'&&(!data.reconciliation||typeof data.reconciliation.token!=='string'||typeof data.reconciliation.complete!=='boolean'||!Array.isArray(data.reconciliation.requirements)||!Number.isSafeInteger(data.reconciliation.total_cents)))invalid();
      if(data.api_version==='1.0.2'){
        const integer=v=>Number.isSafeInteger(v), text=v=>typeof v==='string',nonnegative=v=>integer(v)&&v>=0;
        const verifiedSource=v=>typeof v.verified==='boolean'&&(v.verified?text(v.verification_source)&&v.verification_source.trim().length>0:v.verification_source===null||text(v.verification_source));
        const profile=p=>p===null||(p&&['brand','specification','unit_code','verification_source'].every(k=>p[k]===null||text(p[k]))&&(p.package_quantity===null||(integer(p.package_quantity)&&p.package_quantity>0))&&typeof p.verified==='boolean');
        const candidate=c=>c&&integer(c.product_id)&&text(c.name)&&integer(c.price_cents)&&integer(c.stock_quantity)&&profile(c.purchase_profile)&&text(c.identity_notice);
        const round=r=>r&&integer(r.id)&&integer(r.task_id)&&['active','closed','expired'].includes(r.status)&&['device','manual'].includes(r.mode)&&text(r.started_at)&&(r.closed_at===null||text(r.closed_at))&&(r.close_reason===null||text(r.close_reason));
        const allocation=a=>a&&text(a.requirement_key)&&integer(a.product_id)&&nonnegative(a.sales_quantity)&&nonnegative(a.supplied_quantity)&&integer(a.rule_id);
        const plan=p=>p&&integer(p.id)&&['save_money','preference','less_walking'].includes(p.objective)&&['OPTIMAL','FEASIBLE','INFEASIBLE','UNKNOWN'].includes(p.solver_status)&&(p.total_cents===null||nonnegative(p.total_cents))&&Array.isArray(p.explanations)&&p.explanations.every(e=>e&&text(e.outcome)&&Array.isArray(e.evidence_refs)&&e.evidence_refs.every(text))&&Array.isArray(p.items)&&p.items.every(v=>v&&integer(v.product_id)&&text(v.name)&&nonnegative(v.quantity)&&nonnegative(v.price_cents))&&Array.isArray(p.allocations)&&p.allocations.every(allocation)&&(p.created_at===null||text(p.created_at))&&(p.inventory_snapshot_at===null||text(p.inventory_snapshot_at))&&Array.isArray(p.stock_snapshot)&&p.stock_snapshot.every(v=>v&&integer(v.product_id)&&integer(v.stock_quantity)&&integer(v.price_cents)&&typeof v.active==='boolean')&&Array.isArray(p.changes)&&p.changes.every(v=>v&&integer(v.product_id)&&integer(v.before_quantity)&&integer(v.after_quantity)&&integer(v.quantity_delta)&&text(v.reason))&&Array.isArray(p.diagnostics)&&p.diagnostics.every(v=>v&&text(v.code)&&(v.requirement_key===null||text(v.requirement_key))&&text(v.detail))&&Array.isArray(p.substitution_suggestions)&&p.substitution_suggestions.every(v=>v&&integer(v.id)&&integer(v.source_product_id)&&integer(v.target_product_id)&&text(v.requirement_key)&&text(v.unit_code)&&integer(v.units_supplied)&&verifiedSource(v))&&(p.walking_search===null||(p.walking_search&&Array.isArray(p.walking_search.candidate_product_ids)&&p.walking_search.candidate_product_ids.every(integer)&&['combination_limit','evaluated_combinations','feasible_combinations'].every(k=>nonnegative(p.walking_search[k]))&&typeof p.walking_search.search_complete==='boolean'&&p.walking_search.global_optimality_proven===false&&text(p.walking_search.distance_model)));
        const taskShape=t=>t&&integer(t.id)&&t.id>0&&integer(t.task_revision)&&t.task_revision>0&&nonnegative(t.cart_revision)&&text(t.purpose)&&['active','awaiting_payment','completed','partial','cancelled','archived'].includes(t.status)&&(t.budget_cents===null||nonnegative(t.budget_cents))&&Array.isArray(t.requirements)&&t.requirements.every(r=>r&&text(r.key)&&text(r.title)&&text(r.unit_code)&&typeof r.mandatory==='boolean'&&integer(r.required_quantity)&&r.required_quantity>0&&['planned_quantity','user_picked_quantity','confirmed_allocated_quantity','ordered_allocated_quantity','paid_allocated_quantity'].every(k=>nonnegative(r[k]))&&['accepted_product_ids','preferred_product_ids'].every(k=>Array.isArray(r[k])&&r[k].every(integer))&&(r.locked_product_id===null||integer(r.locked_product_id)))&&Array.isArray(t.excluded_product_ids)&&t.excluded_product_ids.every(integer)&&typeof t.plan_stale==='boolean'&&typeof t.needs_replan==='boolean'&&(t.replan_basis_plan_id===null||integer(t.replan_basis_plan_id))&&Array.isArray(t.activities)&&t.activities.every(a=>a&&integer(a.id)&&text(a.kind)&&a.payload&&typeof a.payload==='object'&&!Array.isArray(a.payload)&&integer(a.revision_after)&&text(a.created_at)&&text(a.summary))&&(t.plan===null||plan(t.plan))&&(t.active_round===null||round(t.active_round));
        if(field==='tasks'&&data.tasks.some(t=>!taskShape(t)))invalid();
        if(field==='task'&&data.task!==null&&!taskShape(data.task))invalid();
        if(field==='event'){const e=data.event;if(!e||!integer(e.id)||(e.event_revision!==undefined&&!integer(e.event_revision))||!['pending','confirmed','ignored','expired'].includes(e.status)||!Array.isArray(e.candidates)||e.candidates.some(c=>!candidate(c)||typeof c.excluded!=='boolean'||!Array.isArray(c.match_explanations)||!text(c.snapshot_at)))invalid();}
        if(field==='navigation'&&data.navigation!==null){const n=data.navigation;if(!n||!integer(n.layout_revision)||!verifiedSource(n)||!Number.isFinite(n.clearance_m)||!Number.isFinite(n.grid_size_m)||!Array.isArray(n.fixture_rules)||!Array.isArray(n.pickup_points)||!Array.isArray(n.connections))invalid();}
        if(field==='profile'&&!profile(data.profile))invalid();
        if(field==='bindings'&&data.bindings.some(b=>!b||!text(b.class_label)||typeof b.active!=='boolean'))invalid();
        if(field==='rules'&&data.rules.some(r=>!r||!text(r.requirement_key)||!text(r.unit_code)||!integer(r.units_supplied)||r.units_supplied<1||!verifiedSource(r)||(path.includes('/supply-')?(!integer(r.product_id)||!text(r.title)):(!integer(r.source_product_id)||!integer(r.target_product_id)))))invalid();
        if(field==='reconciliation'){const r=data.reconciliation;if(r.requirements.some(v=>!v||!text(v.key)||!text(v.title)||!text(v.unit_code)||['required_quantity','covered_quantity','missing_quantity','surplus_quantity'].some(k=>!nonnegative(v[k]))||typeof v.mandatory!=='boolean')||(r.budget_difference_cents!==null&&!integer(r.budget_difference_cents))||!Array.isArray(r.plan_quantity_changes)||r.plan_quantity_changes.some(v=>!v||!integer(v.product_id)||!nonnegative(v.before_quantity)||!nonnegative(v.after_quantity)||!integer(v.quantity_delta))||!Array.isArray(r.extras)||r.extras.some(v=>!v||!integer(v.product_id)||!nonnegative(v.quantity))||!Array.isArray(r.allocations)||r.allocations.some(a=>!allocation(a))||!Array.isArray(r.stock_conflicts)||r.stock_conflicts.some(v=>!v||!integer(v.product_id)||!text(v.reason))||!Array.isArray(r.excluded_product_ids)||r.excluded_product_ids.some(v=>!integer(v))||!nonnegative(r.pending_event_count)||typeof r.over_budget!=='boolean')invalid();}
        if(path.startsWith('/admin/')&&(!integer(data.configuration_revision)||data.configuration_revision<0))invalid();
        if(field==='catalog'){
          if(!Array.isArray(data.requirements)||!Array.isArray(data.products)||!text(data.catalog_fingerprint)||!text(data.inventory_snapshot_at)||typeof data.navigation_available!=='boolean'||(data.layout_revision!==null&&!integer(data.layout_revision))||!integer(data.navigation_revision))invalid();
          if(data.products.some(c=>!candidate(c))||data.requirements.some(r=>!r||!text(r.key)||!text(r.title)||!text(r.unit_code)||!Array.isArray(r.supplies)||r.supplies.some(v=>!v||!integer(v.product_id)||!integer(v.rule_id)||!integer(v.units_supplied)||v.units_supplied<1||!text(v.verification_source))))invalid();
        }
        if(field==='rounds'&&(!Array.isArray(data.rounds)||data.rounds.some(r=>!round(r))))invalid();
        if(field==='round'&&!round(data.round))invalid();
        if(field==='events'&&(!round(data.round)||(path.includes('update_cursor=')?!integer(data.next_update_cursor):data.next_update_cursor!==undefined&&!integer(data.next_update_cursor))||data.events.some(e=>(path.includes('update_cursor=')?!integer(e.event_revision):e.event_revision!==undefined&&!integer(e.event_revision))||!text(e.received_at)||e.candidates.some(c=>!candidate(c)||!text(c.snapshot_at)||!Array.isArray(c.match_explanations)||c.match_explanations.some(m=>!m||!text(m.requirement_key)||!text(m.title)||!text(m.unit_code)||!integer(m.units_supplied)||!integer(m.rule_id)||!text(m.verification_source)||['preferred','locked','accepted'].some(k=>typeof m[k]!=='boolean'))))))invalid();
        if(field==='plan'&&!plan(data.plan))invalid();
        if(field==='plans'&&data.plans.some(p=>!plan(p)))invalid();
        if(field==='task'&&data.task&&((data.task.plan&&!plan(data.task.plan))||typeof data.task.plan_stale!=='boolean'||typeof data.task.needs_replan!=='boolean'||(data.task.replan_basis_plan_id!==null&&!integer(data.task.replan_basis_plan_id))))invalid();
        if(['tasks','plans','rounds','events'].includes(field)&&data.next_cursor!==null&&!integer(data.next_cursor))invalid();
      }
      return data;
    }
    const t=value=>'/shopping/tasks/'+id(value);
    const page=(cursor,limit)=>`?cursor=${Number.isSafeInteger(cursor)&&cursor>=0?cursor:0}&limit=${limit}`;
    return {
      catalog:()=>call('/shopping/task-catalog','GET',undefined,'catalog'),
      rounds:(taskId,cursor=0)=>call(t(taskId)+'/check-rounds'+page(cursor,20),'GET',undefined,'rounds'),
      preview:body=>call('/shopping/tasks/preview','POST',body,'draft'),
      create:body=>call('/shopping/tasks','POST',body,'task'),
      current:()=>call('/shopping/tasks/current','GET',undefined,'task'),
      history:(cursor=0)=>call('/shopping/tasks'+page(cursor,20),'GET',undefined,'tasks'),
      detail:taskId=>call(t(taskId),'GET',undefined,'task'),
      edit:(taskId,body)=>call(t(taskId),'PATCH',body,'task'),
      lifecycle:(taskId,action,body)=>{if(!['cancel','archive'].includes(action))throw error('未知任务操作','INVALID_REQUEST');return call(t(taskId)+'/'+action,'POST',body,'task');},
      plan:(taskId,body,replan=false)=>call(t(taskId)+(replan?'/replan':'/plans'),'POST',body,'plan'),
      plans:(taskId,cursor=0)=>call(t(taskId)+'/plans'+page(cursor,20),'GET',undefined,'plans'),
      accept:(taskId,planId,body)=>call(t(taskId)+'/plans/'+id(planId)+'/accept','POST',body,'task'),
      picked:(taskId,body)=>call(t(taskId)+'/picked','POST',body,'task'),
      cart:(taskId,body)=>call(t(taskId)+'/cart-items','POST',body,'task'),
      beginRound:(taskId,body)=>call(t(taskId)+'/check-rounds','POST',body,'round'),
      events:(roundId,cursor=0,updateCursor)=>call('/shopping/check-rounds/'+id(roundId)+'/events'+page(cursor,50)+(Number.isSafeInteger(updateCursor)?'&update_cursor='+updateCursor:''),'GET',undefined,'events'),
      decision:(eventId,body)=>call('/shopping/check-events/'+id(eventId)+'/decision','POST',body,'event'),
      closeRound:(roundId,body)=>call('/shopping/check-rounds/'+id(roundId)+'/close','POST',body,'round'),
      reconcile:(taskId,body)=>call(t(taskId)+'/reconcile','POST',body,'reconciliation'),
      checkout:(taskId,body)=>call(t(taskId)+'/checkout','POST',body,'order'),
      result:taskId=>call(t(taskId)+'/result','GET',undefined,'task'),
      route:(taskId,body)=>call(t(taskId)+'/route','POST',body,'route'),
      profile:(productId,body)=>call('/admin/products/'+id(productId)+'/purchase-profile',body===undefined?'GET':'PUT',body,'profile'),
      bindings:(productId,body)=>call('/admin/products/'+id(productId)+'/recognition-bindings',body===undefined?'GET':'PUT',body,'bindings'),
      rules:(type,body)=>{if(!['supply','substitution'].includes(type))throw error('规则类型无效','INVALID_REQUEST');return call('/admin/shopping/'+type+'-rules',body===undefined?'GET':'PUT',body,'rules');},
      navigation:body=>call('/admin/store-navigation',body===undefined?'GET':'PUT',body,'navigation'),
    };
  }
  function requirements(rows){
    if(!Array.isArray(rows)||!rows.length||rows.length>24)throw error('请确认 1 至 24 项具体需求','INVALID_REQUEST');
    const keys=new Set();
    return rows.map(row=>{
      const quantity=Number(row.required_quantity),key=String(row.key||'').trim(),unit=String(row.unit_code||'').trim();
      if(!key||keys.has(key)||!String(row.title||'').trim())throw error('需求名称与唯一需求标识不能为空','INVALID_REQUEST');keys.add(key);
      if(!Number.isSafeInteger(quantity)||quantity<1||quantity>10000)throw error('需求数量须为 1 至 10000 的整数','INVALID_REQUEST');
      if(!/^[a-z][a-z0-9_]{0,31}$/.test(unit))throw error('单位未知，请填写商家已核实的单位代码；不要猜测换算','UNKNOWN_UNIT');
      return {key,title:String(row.title).trim(),required_quantity:quantity,unit_code:unit,mandatory:row.mandatory!==false,
        accepted_product_ids:row.accepted_product_ids||[],preferred_product_ids:row.preferred_product_ids||[],locked_product_id:row.locked_product_id||null};
    });
  }
  function catalogRequirement(rows,selection){
    const row=rows.find(r=>r.key+'|'+r.unit_code===selection);
    if(!row)throw error('请选择目录中的已核实需求，未知单位请咨询门店','UNKNOWN_UNIT');
    return {key:row.key,title:row.title,unit_code:row.unit_code,required_quantity:1,mandatory:true,accepted_product_ids:[],preferred_product_ids:[],locked_product_id:null};
  }
  function profileText(p){
    if(!p)return '品牌与规格资料未知，请核对实物';
    return `品牌：${p.brand||'未知'} · 规格：${p.specification||'未知'} · 包装内容：${p.package_quantity??'未知'} ${p.unit_code||'未知单位'} · ${p.verified?'经人工核实':'未核实'} · 来源：${p.verification_source||'未提供'}`;
  }
  function planDetails(p){
    return [...(p.changes||[]).map(c=>`商品 #${c.product_id}：${c.before_quantity} → ${c.after_quantity} 个销售单位。原因：${c.reason||'历史未记录原因'}`),
      ...(p.diagnostics||[]).map(d=>d.detail||'历史诊断未提供说明'),
      ...(p.substitution_suggestions||[]).map(r=>`可选替代 #${r.source_product_id} → #${r.target_product_id}：每销售单位供给 ${r.units_supplied} ${r.unit_code}，来源：${r.verification_source}。请修改允许商品并确认需求后重新求解，不会自动替换。`)];
  }
  function reconciliationDetails(r){
    return [...(r.requirements||[]).filter(v=>v.surplus_quantity>0).map(v=>`${v.title||'需求'}：实际分配供给过量 ${v.surplus_quantity} ${v.unit_code}，不等同浪费，请结合用途确认。`),
      r.budget_difference_cents===null||r.budget_difference_cents===undefined?'历史已接受方案未提供可比较金额':`实际购物车相对已接受方案金额变化：${r.budget_difference_cents>=0?'+':''}${money(r.budget_difference_cents)}。这不是预算余额。`,
      ...(r.plan_quantity_changes||[]).map(v=>`商品 #${v.product_id}：已接受方案 → 实际购物车 ${v.before_quantity} → ${v.after_quantity} 个销售单位；数量变化不确证实物替代。`)];
  }
  function routeSegments(route){
    if(!route||!['available','partial'].includes(route.status))return [];
    const result=[];let segment;
    for(const p of route.points||[]){
      if(typeof p.floor_id!=='string'||!Number.isFinite(p.x)||!Number.isFinite(p.z))throw error('服务器路线坐标缺失，已停止绘制','INVALID_RESPONSE');
      if(!segment||segment.floorId!==p.floor_id){segment={floorId:p.floor_id,points:[]};result.push(segment);}
      segment.points.push({x:p.x,z:p.z});
    }
    return result;
  }
  function createController(options){
    const client=options.client,request=options.request;
    const state={task:null,history:[],historyCursor:null,plans:[],plansCursor:null,cart:null,products:[],layout:null,layoutRevision:null,
      catalog:null,rounds:[],roundsCursor:null,eventsCursor:null,suggestionObjective:'save_money',suggestionError:'',suggestionPending:false,round:null,events:[],reconciliation:null,route:null,result:null,draft:null,warnings:[],pendingWrites:[],error:'',errorCode:'',loading:false,busy:false,unintegrated:false};
    const suggestionAttempts=new Set();let suggestionObjective='save_money',suggestionStart=null;
    let active=true,generation=0,readSequence=0,eventSequence=0,historySequence=0,planSequence=0,timer,context=options.context(),eventCursor=0,updateCursor=0,roundSequence=0;
    const capture=()=>({generation,context:options.context()});
    const current=ticket=>active&&ticket.generation===generation&&ticket.context===options.context();
    const emit=()=>{if(active)options.changed({...state});};
    const fail=e=>{state.error=e.message||'连接失败，请重试';state.errorCode=e.code||'';state.unintegrated=e.code==='NOT_INTEGRATED';emit();};
    const revisions=()=>({expected_task_revision:state.task.task_revision,expected_cart_revision:state.task.cart_revision});
    const taskOnly=()=>({expected_task_revision:state.task.task_revision});
    const pendingKey=()=> 'shopping-task-v1:'+(options.identity?.()||state.task?.user_id)+':pending';
    function pending(){state.pendingWrites=options.storage?.get(pendingKey())||[];}
    function forget(saved){options.storage?.remove(saved.key);const remaining=(options.storage?.get(pendingKey())||[]).filter(item=>item.key!==saved.key);if(remaining.length)options.storage?.set(pendingKey(),remaining);else options.storage?.remove(pendingKey());pending();}
    function applyTask(task){state.task=task;state.round=task?.active_round||null;state.reconciliation=null;state.route=null;state.result=null;}
    function clear(){clearTimeout(timer);suggestionAttempts.clear();suggestionObjective='save_money';suggestionStart=null;Object.assign(state,{task:null,history:[],historyCursor:null,plans:[],plansCursor:null,cart:null,products:[],layout:null,layoutRevision:null,catalog:null,rounds:[],roundsCursor:null,eventsCursor:null,suggestionObjective:'save_money',suggestionError:'',suggestionPending:false,round:null,events:[],reconciliation:null,route:null,result:null,draft:null,warnings:[],pendingWrites:[],error:'',errorCode:'',busy:false,loading:false,unintegrated:false});eventCursor=0;updateCursor=0;roundSequence++;}
    function intent(operation,payload){
      const scope=options.identity?.()||state.task?.user_id;
      if(!scope)throw error('登录身份尚未就绪，请重新载入','AUTH_REQUIRED');
      const key='shopping-task-v1:'+scope+':'+operation,signature=JSON.stringify(payload);
      const previous=options.storage?.get(key);
      if(previous&&previous.signature!==signature)throw error('上次提交结果尚未确认，请先刷新任务与订单；不要重复提交不同内容','AMBIGUOUS_WRITE');
      const value=previous||{signature,id:options.newId()};options.storage?.set(key,value);
      const list=options.storage?.get(pendingKey())||[];
      if(!list.some(item=>item.key===key))options.storage?.set(pendingKey(),[...list,{key,operation,payload,id:value.id}]);
      pending();
      return {key,value};
    }
    function mergedEvents(previous,incoming){const map=new Map(previous.map(e=>[e.id,e]));for(const event of incoming){if(!map.has(event.id)||(event.event_revision||0)>=(map.get(event.id).event_revision||0))map.set(event.id,event);}return [...map.values()];}
    const suggestionKey=()=>JSON.stringify([state.task?.id,state.task?.task_revision,state.task?.cart_revision,state.task?.catalog_fingerprint]);
    async function suggest(isCurrent=()=>true,force=false){
      if(!state.task||state.task.status!=='active')return;
      state.suggestionObjective=suggestionObjective;
      const key=suggestionKey();if(!force&&suggestionAttempts.has(key))return;suggestionAttempts.add(key);
      if(suggestionObjective==='less_walking'&&!suggestionStart){state.suggestionError='少走路建议需要重新确认起点，请在执行与取货输入楼层和坐标后重新计算';emit();return;}
      const taskId=state.task.id;state.suggestionPending=true;state.suggestionError='';emit();
      try{
        const data=await client.plan(taskId,{...taskOnly(),objective:suggestionObjective,reason:'采购条件已变化，请用户重新确认建议',...(suggestionStart?{start:suggestionStart,expected_layout_revision:state.layoutRevision}:{})},true);
        if(!isCurrent()||state.task?.id!==taskId)return;
        state.plans=[data.plan,...state.plans.filter(p=>p.id!==data.plan.id)];if(data.plan.solver_status==='UNKNOWN')state.suggestionError=(data.plan.diagnostics||[]).map(d=>d.detail).filter(Boolean).join('；')||'求解尚未确定，请重试或调整条件';
      }catch(e){if(isCurrent()&&state.task?.id===taskId)state.suggestionError=e.message||'建议暂不可用，请重试';}
      finally{if(isCurrent()){state.suggestionPending=false;emit();}}
    }
    async function refresh(taskId){
      if(!active)return;
      if(context!==options.context()){context=options.context();generation++;clear();}
      const ticket=capture(),sequence=++readSequence;state.loading=true;state.error='';pending();emit();
      try{
        const payload=taskId?await client.detail(taskId):await client.current();
        if(!current(ticket)||sequence!==readSequence)return;
        const detail=payload.task&&!taskId?await client.detail(payload.task.id):payload;
        if(!current(ticket)||sequence!==readSequence)return;
        const previousTaskId=state.task?.id;eventSequence++;applyTask(detail.task);if(detail.task?.plan?.objective&&(!suggestionStart||previousTaskId!==detail.task.id)){suggestionObjective=detail.task.plan.objective;state.suggestionObjective=suggestionObjective;}state.plans=previousTaskId===detail.task?.id?state.plans:[];if(detail.task?.plan&&!state.plans.some(p=>p.id===detail.task.plan.id))state.plans.push(detail.task.plan);state.events=[];eventCursor=0;updateCursor=0;roundSequence++;
        const results=await Promise.allSettled([request('/api/state'),request('/api/products'),request('/api/store-map'),client.catalog?client.catalog():Promise.resolve(null),state.task&&client.rounds?client.rounds(state.task.id):Promise.resolve(null)]);
        if(!current(ticket)||sequence!==readSequence)return;
        if(results[0].status==='fulfilled')state.cart=results[0].value.cart;
        if(results[1].status==='fulfilled')state.products=results[1].value.products||[];
        if(results[2].status==='fulfilled'){state.layout=results[2].value.layout;state.layoutRevision=results[2].value.revision;}
        if(results[3].status==='fulfilled')state.catalog=results[3].value;
        if(results[4].status==='fulfilled'&&results[4].value){state.rounds=results[4].value.rounds;state.roundsCursor=results[4].value.next_cursor;}
        state.warnings=results.filter(r=>r.status==='rejected').map(r=>r.reason.message||'部分资料暂不可用');
        if(state.task&&(state.task.order||['awaiting_payment','completed','partial','archived'].includes(state.task.status))){
          const result=await client.result(state.task.id);if(!current(ticket)||sequence!==readSequence)return;state.result=result;applyTask(result.task);state.result=result;
        }
        if(state.round?.status==='active'){await pollEvents();}
        if(current(ticket)&&(state.task?.accepted_plan_id||state.task?.replan_basis_plan_id)&&(state.task?.needs_replan||state.task?.plan_stale)&&!state.busy){state.busy=true;try{await suggest(()=>current(ticket)&&sequence===readSequence);}finally{if(current(ticket))state.busy=false;}}
      }catch(e){if(current(ticket)&&sequence===readSequence)fail(e);}
      finally{if(current(ticket)&&sequence===readSequence){state.loading=false;emit();}}
    }
    async function mutate(operation,fn,apply,signature){
      if(!active||state.busy||(!state.task&&state.loading))return;
      if(context!==options.context()){context=options.context();generation++;clear();fail(error('登录会话已变化，请重新载入当前任务','SESSION_CHANGED'));return;}
      const ticket=capture();readSequence++;eventSequence++;clearTimeout(timer);state.loading=false;state.busy=true;state.error='';emit();let saved;
      try{
        if(signature)saved=intent(operation,signature);
        const data=await fn(saved?.value.id);
        if(!current(ticket))return;
        readSequence++;eventSequence++;state.loading=false;
        if(saved)forget(saved);
        if(data.task)applyTask(data.task);if(data.cart)state.cart=data.cart;
        if(apply)await apply(data,()=>current(ticket));
        if(!current(ticket))return;
        emit();return data;
      }catch(e){
        if(!current(ticket))return;
        if(saved&&[400,401,403,404,405,409,422].includes(e.status||e.statusCode))forget(saved);
        if(['STALE_TASK','STALE_CART','STALE_LAYOUT','STALE_PLAN','RECONCILE_REQUIRED','ROUND_CLOSED','EVENT_DECIDED'].includes(e.code))await refresh(state.task?.id);
        if(!current(ticket))return;
        fail(e);
      }finally{if(current(ticket)){state.busy=false;emit();if(state.round?.status==='active')timer=setTimeout(pollEvents,1000);}}
    }
    async function pollEvents(){
      clearTimeout(timer);
      if(!active||state.round?.status!=='active')return;
      const roundId=state.round.id,ticket=capture(),sequence=++eventSequence;
      try{
        const data=await client.events(roundId,eventCursor,updateCursor);
        if(!current(ticket)||sequence!==eventSequence||state.round?.id!==roundId)return;
        state.round=data.round;
        state.events=mergedEvents(state.events,data.events);
        eventCursor=data.next_cursor;updateCursor=data.next_update_cursor??updateCursor;state.eventsCursor=data.next_cursor;emit();
        const detail=await client.detail(state.task.id);
        if(!current(ticket)||sequence!==eventSequence||state.round?.id!==roundId)return;
        if(detail.task.task_revision!==state.task.task_revision||detail.task.cart_revision!==state.task.cart_revision){state.reconciliation=null;state.route=null;eventCursor=0;updateCursor=0;roundSequence++;}
        state.task=detail.task;state.round=detail.task.active_round||null;emit();
        if((state.task.accepted_plan_id||state.task.replan_basis_plan_id)&&(state.task.needs_replan||state.task.plan_stale)&&!state.busy){state.busy=true;try{await suggest(()=>current(ticket)&&sequence===eventSequence);}finally{if(current(ticket))state.busy=false;}}
      }catch(e){if(current(ticket)&&sequence===eventSequence)fail(e);}
      finally{if(current(ticket)&&sequence===eventSequence&&state.round?.status==='active')timer=setTimeout(pollEvents,1000);}
    }
    return {state,refresh,
      stop(){active=false;generation++;clearTimeout(timer);},
      resume(taskId){active=true;generation++;state.busy=false;state.suggestionPending=false;return refresh(taskId);},
      reset(){generation++;clear();emit();},
      retryPending(operation){
        pending();const item=state.pendingWrites.find(i=>i.operation===operation);if(!item)return Promise.resolve();
        const payload=item.payload;
        return mutate(operation,key=>{
          if(operation==='create')return client.create({...payload,idempotency_key:key});
          if(operation.startsWith('cart-'))return client.cart(Number(operation.split('-')[1]),{...payload,idempotency_key:key});
          if(operation.startsWith('decision-'))return client.decision(Number(operation.split('-')[1]),{...payload,idempotency_key:key});
          if(operation.startsWith('checkout-'))return client.checkout(Number(operation.split('-')[1]),{...payload,checkout_token:key});
          throw error('无法恢复此提交，请联系维护人员','INVALID_REQUEST');
        },data=>{if(data.order)state.result={task:data.task,order:data.order};},payload);
      },
      preview:body=>mutate('preview',()=>client.preview(body),data=>{state.draft=data.draft;state.warnings=data.warnings||[];}),
      create:body=>mutate('create',key=>client.create({...body,idempotency_key:key}),()=>{},body),
      edit:body=>mutate('edit',()=>client.edit(state.task.id,{...body,...taskOnly()}),async(data,isCurrent)=>{await suggest(isCurrent,true);}),
      retrySuggestion:()=>mutate('suggestion',async()=>{const ticket=capture();await suggest(()=>current(ticket),true);return {}; }),
      lifecycle:action=>mutate(action,()=>client.lifecycle(state.task.id,action,taskOnly())),
      plan:(objective,replan=false,start)=>mutate('plan',()=>{suggestionObjective=objective;state.suggestionObjective=objective;state.suggestionError='';suggestionStart=start||null;return client.plan(state.task.id,{...taskOnly(),objective,reason:replan?'用户修改条件或报告差异':undefined,...(start?{start,expected_layout_revision:state.layoutRevision}:{})},replan);},data=>{state.plans=[data.plan,...state.plans.filter(p=>p.id!==data.plan.id)];}),
      accept:plan=>mutate('accept',()=>client.accept(state.task.id,plan.id,revisions())),
      picked:(productId,quantity)=>mutate('picked',()=>client.picked(state.task.id,{...taskOnly(),product_id:productId,quantity})),
      cart:(productId,quantity,reason)=>{
        const body={...revisions(),product_id:productId,quantity,reason};
        return mutate('cart-'+state.task.id+'-'+productId,key=>client.cart(state.task.id,{...body,idempotency_key:key}),()=>{},body);
      },
      beginRound:mode=>mutate('round',()=>client.beginRound(state.task.id,{...taskOnly(),mode}),async data=>{state.round=data.round;state.events=[];eventCursor=0;await refresh(state.task.id);}),
      closeRound:()=>mutate('close',()=>client.closeRound(state.round.id,{reason:'用户明确结束核验轮次'}),async(data,isCurrent)=>{
        clearTimeout(timer);await refresh(state.task.id);if(!isCurrent())return;
        const events=await client.events(data.round.id,0,0);if(!isCurrent())return;state.round=events.round;state.events=mergedEvents([],events.events);eventCursor=events.next_cursor;updateCursor=events.next_update_cursor??0;state.eventsCursor=events.next_cursor;
      }),
      decision:(event,productId,quantity,ignore=false)=>{
        const body={...revisions(),decision:ignore?'ignore':'confirm',product_id:ignore?null:productId,quantity:ignore?0:quantity};
        return mutate('decision-'+event.id,key=>client.decision(event.id,{...body,idempotency_key:key}),data=>{state.events=state.events.map(e=>e.id===data.event.id?data.event:e);},body);
      },
      reconcile:()=>mutate('reconcile',()=>client.reconcile(state.task.id,revisions()),data=>{state.reconciliation=data.reconciliation;}),
      checkout:allowPartial=>{
        const body={...revisions(),reconcile_token:state.reconciliation?.token,allow_partial:allowPartial===true};
        if(!body.reconcile_token){fail(error('请先重新核对购物车','RECONCILE_REQUIRED'));return Promise.resolve();}
        return mutate('checkout-'+state.task.id,key=>client.checkout(state.task.id,{...body,checkout_token:key}),data=>{state.result={task:data.task,order:data.order};},body);
      },
      route:start=>mutate('route',()=>client.route(state.task.id,{expected_layout_revision:state.layoutRevision,start}),data=>{state.route=data.route;}),
      history:async(more=false)=>{
        const ticket=capture(),sequence=++historySequence;try{const data=await client.history(more?state.historyCursor:0);if(current(ticket)&&sequence===historySequence){state.history=more?[...state.history,...data.tasks]:data.tasks;state.historyCursor=data.next_cursor;emit();}}catch(e){if(current(ticket)&&sequence===historySequence)fail(e);}
      },
      plans:async(more=false)=>{
        const ticket=capture(),taskId=state.task.id,sequence=++planSequence;try{const data=await client.plans(taskId,more?state.plansCursor:0);if(current(ticket)&&sequence===planSequence&&state.task?.id===taskId){state.plans=more?[...state.plans,...data.plans]:data.plans;state.plansCursor=data.next_cursor;emit();}}catch(e){if(current(ticket)&&sequence===planSequence)fail(e);}
      },
      rounds:async(more=false)=>{
        if(!state.task||!client.rounds)return;const ticket=capture(),taskId=state.task.id,sequence=++roundSequence;
        try{const data=await client.rounds(taskId,more?state.roundsCursor:0);if(current(ticket)&&sequence===roundSequence&&state.task?.id===taskId){state.rounds=more?[...state.rounds,...data.rounds]:data.rounds;state.roundsCursor=data.next_cursor;emit();}}catch(e){if(current(ticket)&&sequence===roundSequence)fail(e);}
      },
      selectRound:async roundId=>{
        const selected=state.rounds.find(r=>r.id===roundId);if(!selected)return;clearTimeout(timer);eventSequence++;state.round=selected;state.events=[];eventCursor=0;updateCursor=0;emit();
        const ticket=capture(),sequence=++eventSequence;
        try{const data=await client.events(roundId,0,0);if(!current(ticket)||sequence!==eventSequence||state.round?.id!==roundId)return;state.round=data.round;state.events=mergedEvents([],data.events);eventCursor=data.next_cursor;updateCursor=data.next_update_cursor??0;state.eventsCursor=data.next_cursor;emit();if(state.round.status==='active')timer=setTimeout(pollEvents,1000);}catch(e){if(current(ticket)&&sequence===eventSequence)fail(e);}
      },
      roundHistory:async()=>{
        if(!state.round)return;clearTimeout(timer);const ticket=capture(),roundId=state.round.id,sequence=++eventSequence;
        try{const data=await client.events(roundId,eventCursor,updateCursor);if(!current(ticket)||sequence!==eventSequence||state.round?.id!==roundId)return;
          state.events=mergedEvents(state.events,data.events);state.round=data.round;eventCursor=data.next_cursor;updateCursor=data.next_update_cursor??updateCursor;state.eventsCursor=data.next_cursor;emit();
        }catch(e){if(current(ticket)&&sequence===eventSequence&&state.round?.id===roundId)fail(e);}
        finally{if(current(ticket)&&sequence===eventSequence&&state.round?.id===roundId&&state.round.status==='active')timer=setTimeout(pollEvents,1000);}
      },
      clearIntent(operation){const scope=options.identity?.()||state.task?.user_id;if(scope)options.storage?.remove('shopping-task-v1:'+scope+':'+operation);},
    };
  }
  return {VERSION,createClient,createController,requirements,catalogRequirement,profileText,planDetails,reconciliationDetails,routeSegments,money,solverLabel,taskLabel,sourceLabel};
});
