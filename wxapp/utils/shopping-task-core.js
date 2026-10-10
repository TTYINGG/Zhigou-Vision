(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory();
  else root.ShoppingTask=factory();
})(typeof window!=='undefined'?window:this,function(){
  const VERSION='1.0.1';
  const SUPPORTED_VERSIONS=['1.0.0',VERSION];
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
      if(field&&!(field in data))throw error('任务接口返回数据不完整','INVALID_RESPONSE');
      const invalid=()=>{throw error('任务接口字段类型与契约不一致','INVALID_RESPONSE');};
      if(['tasks','plans','events','bindings','rules'].includes(field)&&!Array.isArray(data[field]))invalid();
      if(field==='task'&&data.task!==null){
        const task=data.task;
        if(!Number.isSafeInteger(task.id)||task.id<1||!Number.isSafeInteger(task.task_revision)||task.task_revision<1||!Number.isSafeInteger(task.cart_revision)||task.cart_revision<0||!Array.isArray(task.requirements))invalid();
        if(!['active','awaiting_payment','completed','partial','cancelled','archived'].includes(task.status))invalid();
        if(task.requirements.some(r=>typeof r.key!=='string'||typeof r.title!=='string'||typeof r.unit_code!=='string'||typeof r.mandatory!=='boolean'||!Number.isSafeInteger(r.required_quantity)||r.required_quantity<1||['planned_quantity','user_picked_quantity','confirmed_allocated_quantity','ordered_allocated_quantity','paid_allocated_quantity'].some(k=>!Number.isSafeInteger(r[k])||r[k]<0)))invalid();
      }
      if(field==='task'&&data.task===null&&path!=='/shopping/tasks/current')invalid();
      if(field==='plan'&&(!data.plan||!['OPTIMAL','FEASIBLE','INFEASIBLE','UNKNOWN'].includes(data.plan.solver_status)||!Array.isArray(data.plan.items)||!Array.isArray(data.plan.allocations)))invalid();
      if(field==='events'&&data.events.some(e=>!Number.isSafeInteger(e.id)||!Array.isArray(e.candidates)||!['pending','confirmed','ignored','expired'].includes(e.status)))invalid();
      if(field==='events'&&data.events.some(e=>e.candidates.some(c=>!Number.isSafeInteger(c.product_id)||!Number.isSafeInteger(c.price_cents)||!Number.isSafeInteger(c.stock_quantity)||typeof c.excluded!=='boolean')))invalid();
      if(field==='reconciliation'&&(!data.reconciliation||typeof data.reconciliation.token!=='string'||typeof data.reconciliation.complete!=='boolean'||!Array.isArray(data.reconciliation.requirements)||!Number.isSafeInteger(data.reconciliation.total_cents)))invalid();
      return data;
    }
    const t=value=>'/shopping/tasks/'+id(value);
    const page=(cursor,limit)=>`?cursor=${Number.isSafeInteger(cursor)&&cursor>=0?cursor:0}&limit=${limit}`;
    return {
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
      events:(roundId,cursor=0)=>call('/shopping/check-rounds/'+id(roundId)+'/events'+page(cursor,50),'GET',undefined,'events'),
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
      round:null,events:[],reconciliation:null,route:null,result:null,draft:null,warnings:[],pendingWrites:[],error:'',errorCode:'',loading:false,busy:false,unintegrated:false};
    let active=true,generation=0,readSequence=0,eventSequence=0,historySequence=0,planSequence=0,timer,context=options.context(),eventCursor=0;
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
    function clear(){clearTimeout(timer);Object.assign(state,{task:null,history:[],historyCursor:null,plans:[],plansCursor:null,cart:null,products:[],layout:null,layoutRevision:null,round:null,events:[],reconciliation:null,route:null,result:null,draft:null,warnings:[],pendingWrites:[],error:'',errorCode:'',busy:false,loading:false,unintegrated:false});eventCursor=0;}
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
    async function refresh(taskId){
      if(!active)return;
      if(context!==options.context()){context=options.context();generation++;clear();}
      const ticket=capture(),sequence=++readSequence;state.loading=true;state.error='';pending();emit();
      try{
        const payload=taskId?await client.detail(taskId):await client.current();
        if(!current(ticket)||sequence!==readSequence)return;
        const detail=payload.task&&!taskId?await client.detail(payload.task.id):payload;
        if(!current(ticket)||sequence!==readSequence)return;
        applyTask(detail.task);state.plans=detail.task?.plan?[detail.task.plan]:[];state.events=[];eventCursor=0;
        const results=await Promise.allSettled([request('/api/state'),request('/api/products'),request('/api/store-map')]);
        if(!current(ticket)||sequence!==readSequence)return;
        if(results[0].status==='fulfilled')state.cart=results[0].value.cart;
        if(results[1].status==='fulfilled')state.products=results[1].value.products||[];
        if(results[2].status==='fulfilled'){state.layout=results[2].value.layout;state.layoutRevision=results[2].value.revision;}
        state.warnings=results.filter(r=>r.status==='rejected').map(r=>r.reason.message||'部分资料暂不可用');
        if(state.task&&(state.task.order||['awaiting_payment','completed','partial','archived'].includes(state.task.status))){
          const result=await client.result(state.task.id);if(!current(ticket)||sequence!==readSequence)return;state.result=result;applyTask(result.task);state.result=result;
        }
        if(state.round?.status==='active'){await pollEvents();}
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
        const data=await client.events(roundId,eventCursor);
        if(!current(ticket)||sequence!==eventSequence||state.round?.id!==roundId)return;
        state.round=data.round;
        const events=new Map(state.events.map(e=>[e.id,e]));data.events.forEach(e=>events.set(e.id,e));state.events=[...events.values()];
        eventCursor=data.next_cursor;emit();
        const detail=await client.detail(state.task.id);
        if(!current(ticket)||sequence!==eventSequence||state.round?.id!==roundId)return;
        if(detail.task.task_revision!==state.task.task_revision||detail.task.cart_revision!==state.task.cart_revision){state.reconciliation=null;state.route=null;eventCursor=0;}
        state.task=detail.task;state.round=detail.task.active_round||null;emit();
      }catch(e){if(current(ticket)&&sequence===eventSequence)fail(e);}
      finally{if(current(ticket)&&sequence===eventSequence&&state.round?.status==='active')timer=setTimeout(pollEvents,1000);}
    }
    return {state,refresh,
      stop(){active=false;generation++;clearTimeout(timer);},
      resume(taskId){active=true;generation++;state.busy=false;return refresh(taskId);},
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
      edit:body=>mutate('edit',()=>client.edit(state.task.id,{...body,...taskOnly()}),()=>{state.plans=[];}),
      lifecycle:action=>mutate(action,()=>client.lifecycle(state.task.id,action,taskOnly())),
      plan:(objective,replan=false)=>mutate('plan',()=>client.plan(state.task.id,{...taskOnly(),objective,reason:replan?'用户修改条件或报告差异':undefined},replan),data=>{state.plans=[data.plan,...state.plans.filter(p=>p.id!==data.plan.id)];}),
      accept:plan=>mutate('accept',()=>client.accept(state.task.id,plan.id,revisions())),
      picked:(productId,quantity)=>mutate('picked',()=>client.picked(state.task.id,{...taskOnly(),product_id:productId,quantity})),
      cart:(productId,quantity,reason)=>{
        const body={...revisions(),product_id:productId,quantity,reason};
        return mutate('cart-'+state.task.id+'-'+productId,key=>client.cart(state.task.id,{...body,idempotency_key:key}),()=>{},body);
      },
      beginRound:mode=>mutate('round',()=>client.beginRound(state.task.id,{...taskOnly(),mode}),async data=>{state.round=data.round;state.events=[];eventCursor=0;await refresh(state.task.id);}),
      closeRound:()=>mutate('close',()=>client.closeRound(state.round.id,{reason:'用户明确结束核验轮次'}),async(data,isCurrent)=>{
        clearTimeout(timer);await refresh(state.task.id);if(!isCurrent())return;
        const events=await client.events(data.round.id,0);if(!isCurrent())return;state.round=events.round;state.events=events.events;eventCursor=events.next_cursor;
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
      roundHistory:async()=>{
        if(!state.round)return;const ticket=capture(),roundId=state.round.id;
        try{const data=await client.events(roundId,eventCursor);if(!current(ticket)||state.round?.id!==roundId)return;
          const events=new Map(state.events.map(e=>[e.id,e]));data.events.forEach(e=>events.set(e.id,e));state.events=[...events.values()];state.round=data.round;eventCursor=data.next_cursor;emit();
        }catch(e){if(current(ticket))fail(e);}
      },
      clearIntent(operation){const scope=options.identity?.()||state.task?.user_id;if(scope)options.storage?.remove('shopping-task-v1:'+scope+':'+operation);},
    };
  }
  return {VERSION,createClient,createController,requirements,routeSegments,money,solverLabel,taskLabel,sourceLabel};
});
