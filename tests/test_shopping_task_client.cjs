// Contract fixture tests only. These do not certify a backend implementation.
const {test}=require('node:test'),assert=require('node:assert/strict');
const core=require('../wxapp/utils/shopping-task-core');
const response=fields=>({api_version:'1.0.0',...fields});
const task=()=>({id:7,user_id:4,status:'active',task_revision:2,cart_revision:3,requirements:[],plan:null,active_round:null});
const defer=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
function harness(overrides={}){
  let context='A',n=0;const saved=new Map(),calls=[];
  const request=async path=>path.endsWith('/products')?{products:[]}:path.endsWith('/store-map')?{layout:{floors:[]},revision:1}:{cart:{items:[],total_cents:0}};
  const client={current:async()=>response({task:task()}),detail:async()=>response({task:task()}),...overrides};
  const controller=core.createController({client,request,context:()=>context,identity:()=>4,newId:()=>`key-${++n}`,storage:{get:k=>saved.get(k),set:(k,v)=>saved.set(k,v),remove:k=>saved.delete(k)},changed:v=>calls.push(structuredClone(v))});
  return {controller,saved,calls,switch(){context='B';}};
}
test('v1 paths, fields and prefix are identical for both clients',async()=>{
  const calls=[],client=core.createClient(async(path,options)=>{calls.push({path,...options});return response({task:task(),draft:{},tasks:[],plan:{solver_status:'FEASIBLE',items:[],allocations:[]},plans:[],round:{},events:[],event:{},cart:{},reconciliation:{token:'mock',complete:false,requirements:[],total_cents:0},order:{},route:{},profile:null,bindings:[],rules:[],navigation:null});});
  const body={expected_task_revision:2,expected_cart_revision:3};
  const cases=[['preview',[{}],'/shopping/tasks/preview','POST'],['create',[{}],'/shopping/tasks','POST'],['current',[],'/shopping/tasks/current','GET'],['history',[4],'/shopping/tasks?cursor=4&limit=20','GET'],['detail',[7],'/shopping/tasks/7','GET'],['edit',[7,body],'/shopping/tasks/7','PATCH'],['lifecycle',[7,'cancel',body],'/shopping/tasks/7/cancel','POST'],['lifecycle',[7,'archive',body],'/shopping/tasks/7/archive','POST'],['plan',[7,body],'/shopping/tasks/7/plans','POST'],['plan',[7,body,true],'/shopping/tasks/7/replan','POST'],['plans',[7,2],'/shopping/tasks/7/plans?cursor=2&limit=20','GET'],['accept',[7,21,body],'/shopping/tasks/7/plans/21/accept','POST'],['picked',[7,body],'/shopping/tasks/7/picked','POST'],['cart',[7,body],'/shopping/tasks/7/cart-items','POST'],['beginRound',[7,body],'/shopping/tasks/7/check-rounds','POST'],['events',[8,30],'/shopping/check-rounds/8/events?cursor=30&limit=50','GET'],['decision',[30,body],'/shopping/check-events/30/decision','POST'],['closeRound',[8,body],'/shopping/check-rounds/8/close','POST'],['reconcile',[7,body],'/shopping/tasks/7/reconcile','POST'],['checkout',[7,body],'/shopping/tasks/7/checkout','POST'],['result',[7],'/shopping/tasks/7/result','GET'],['route',[7,body],'/shopping/tasks/7/route','POST'],['profile',[12],'/admin/products/12/purchase-profile','GET'],['profile',[12,{profile:null}],'/admin/products/12/purchase-profile','PUT'],['bindings',[12,{bindings:[]}],'/admin/products/12/recognition-bindings','PUT'],['rules',['supply',{rules:[]}],'/admin/shopping/supply-rules','PUT'],['rules',['substitution'], '/admin/shopping/substitution-rules','GET'],['navigation',[{}],'/admin/store-navigation','PUT']];
  for(const [method,args,path,verb] of cases){await client[method](...args);const call=calls.at(-1);assert.equal(call.path,'/api'+path);assert.equal(call.method,verb);}
  assert.throws(()=>client.detail('../7'),/编号/);
  const webCalls=[];const web=core.createClient((path,options)=>{webCalls.push('/api'+path.slice(4));return response({task:null});});await web.current();assert.equal(webCalls[0],'/api/shopping/tasks/current');
});
test('unimplemented endpoint, incompatible version and missing field are never success',async()=>{
  await assert.rejects(core.createClient(async()=>{throw Object.assign(new Error('Not Found'),{status:404,data:{detail:'Not Found'}});}).current(),e=>e.code==='NOT_INTEGRATED');
  await assert.rejects(core.createClient(async()=>({api_version:'2.0.0',task:null})).current(),e=>e.code==='API_CONTRACT_MISMATCH');
  await assert.rejects(core.createClient(async()=>response({})).current(),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>response({task:{...task(),task_revision:'2'}})).current(),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>{throw Object.assign(new Error('任务不存在'),{status:404,code:'TASK_NOT_FOUND',data:response({})});}).detail(7),e=>e.code==='TASK_NOT_FOUND');
});
test('reviewed API patch is supported while unreviewed versions and malformed fields remain rejected',async()=>{
  const client=core.createClient(async()=>({api_version:'1.0.1',task:null}));
  assert.equal((await client.current()).task,null);
  for(const api_version of ['1.0.3','1.1.0','2.0.0','1.0','1.0.1-beta',null])
    await assert.rejects(core.createClient(async()=>({api_version,task:null})).current(),e=>e.code==='API_CONTRACT_MISMATCH');
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.1',task:{...task(),cart_revision:'3'}})).current(),e=>e.code==='INVALID_RESPONSE');
});

test('actions wait for initial recovery so preview cannot discard pending catalog data',async()=>{
  const recovered=defer();let previews=0;
  const controller=core.createController({client:{current:()=>recovered.promise,preview:async()=>{previews++;return response({draft:{purpose:'水果'}});}},
    request:async path=>path.endsWith('/products')?{products:[{id:12,name:'苹果'}]}:path.endsWith('/store-map')?{layout:{floors:[]},revision:1}:{cart:{items:[]}},
    context:()=>4,identity:()=>4,newId:()=> 'test-key',changed:()=>{}});
  const reading=controller.refresh();await controller.preview({purpose:'水果'});assert.equal(previews,0);
  recovered.resolve(response({task:null}));await reading;assert.equal(controller.state.products[0].id,12);
  await controller.preview({purpose:'水果'});assert.equal(previews,1);assert.equal(controller.state.products[0].id,12);controller.stop();
});

test('unknown quantity and amount are not converted to valid facts',()=>{
  assert.equal(core.money(null),'金额待核实');assert.equal(core.money(0),'¥0.00');assert.equal(core.money(1001),'¥10.01');
  assert.match(core.solverLabel('FEASIBLE'),/未证明最优/);assert.match(core.solverLabel('UNKNOWN'),/尚未确定/);
  assert.throws(()=>core.requirements([{key:'fruit',title:'水果',required_quantity:2,unit_code:''}]),e=>e.code==='UNKNOWN_UNIT');
  const r=core.requirements([{key:'fruit',title:'水果',required_quantity:'2',unit_code:'piece',mandatory:false}])[0];assert.equal(r.required_quantity,2);assert.equal(r.mandatory,false);
  assert.throws(()=>core.requirements([{...r,required_quantity:1.5}]),/整数/);
});
test('newest task restore wins; switching accounts discards an old response',async()=>{
  const old=defer(),fresh=defer();let count=0;
  const h=harness({detail:()=>++count===1?old.promise:fresh.promise});
  const a=h.controller.refresh(7),b=h.controller.refresh(7);fresh.resolve(response({task:{...task(),purpose:'new'}}));await b;old.resolve(response({task:{...task(),purpose:'old'}}));await a;assert.equal(h.controller.state.task.purpose,'new');
  const late=defer();h.controller.stop();const next=h.controller.resume(7); // existing detail response remains fresh
  await next;h.switch();const before=h.calls.length;await h.controller.cart(12,1,'manual');assert.equal(h.controller.state.task,null);assert.equal(h.controller.state.errorCode,'SESSION_CHANGED');assert.ok(h.calls.length>before);h.controller.stop();
});
test('duplicate writes submit once, persist retry key on lost response and preserve request',async()=>{
  const pending=defer(),posted=[];let fail=true;
  const h=harness({cart:async(id,body)=>{posted.push(body);if(fail)return pending.promise;return response({task:task(),cart:{items:[]}});}});await h.controller.refresh();
  const a=h.controller.cart(12,2,'manual');await h.controller.cart(12,2,'manual');assert.equal(posted.length,1);pending.reject(new Error('lost response'));await a;assert.equal(h.controller.state.pendingWrites.length,1);
  await h.controller.cart(12,3,'different');assert.equal(posted.length,1);assert.equal(h.controller.state.errorCode,'AMBIGUOUS_WRITE');
  fail=false;await h.controller.cart(12,2,'manual');assert.equal(posted.length,2);assert.equal(posted[0].idempotency_key,posted[1].idempotency_key);assert.equal(h.saved.size,0);h.controller.stop();
});
test('leaving after server submission suppresses callbacks; returning restores authoritative task',async()=>{
  const pending=defer();let applied=task();const h=harness({cart:()=>pending.promise,detail:async()=>response({task:applied})});await h.controller.refresh();
  const write=h.controller.cart(12,1,'manual');h.controller.stop();applied={...task(),task_revision:3};pending.resolve(response({task:applied,cart:{items:[]}}));await write;assert.equal(h.controller.state.task.task_revision,2);
  await h.controller.resume(7);assert.equal(h.controller.state.task.task_revision,3);assert.equal(h.controller.state.busy,false);h.controller.stop();
});
test('stale token refreshes task and clears reconciliation without retrying checkout',async()=>{
  let calls=0;const h=harness({reconcile:async()=>response({reconciliation:{token:'token'}}),checkout:async()=>{calls++;throw Object.assign(new Error('stale'),{status:409,code:'STALE_CART'});}});await h.controller.refresh();await h.controller.reconcile();await h.controller.checkout(false);assert.equal(calls,1);assert.equal(h.controller.state.reconciliation,null);assert.equal(h.controller.state.errorCode,'STALE_CART');h.controller.stop();
});
test('a read started before an acknowledged write cannot roll back task revisions',async()=>{
  let delayed=false;const old=defer();const h=harness({detail:()=>delayed?old.promise:Promise.resolve(response({task:task()})),cart:async()=>response({task:{...task(),task_revision:3,cart_revision:4},cart:{items:[]}})});
  await h.controller.refresh();delayed=true;const loading=h.controller.refresh(7);await h.controller.cart(12,2,'manual');old.resolve(response({task:task()}));await loading;
  assert.equal(h.controller.state.task.task_revision,3);assert.equal(h.controller.state.loading,false);h.controller.stop();
});
test('closed round history is read from server; pending events are not locally declared confirmed',async()=>{
  const closed={id:8,status:'closed',mode:'device'},expired={id:30,status:'expired',candidates:[]};
  const h=harness({closeRound:async()=>response({round:closed}),events:async()=>response({round:closed,events:[expired],next_cursor:30})});await h.controller.refresh();h.controller.state.round={id:8,status:'active'};h.controller.state.events=[{...expired,status:'pending'}];
  await h.controller.closeRound();assert.deepEqual(h.controller.state.events,[expired]);assert.equal(h.controller.state.round.status,'closed');h.controller.stop();
});
test('cross-floor and non-contiguous route segments preserve every original vertex',()=>{
  const points=[{floor_id:'f1',x:1,z:1},{floor_id:'f1',x:2,z:1},{floor_id:'f2',x:2,z:1},{floor_id:'f1',x:4,z:4}];
  const r=core.routeSegments({status:'partial',points});assert.deepEqual(r.map(s=>s.points.length),[2,1,1]);assert.deepEqual(r.flatMap(s=>s.points),points.map(({x,z})=>({x,z})));assert.deepEqual(core.routeSegments({status:'unavailable',points}),[]);
  assert.throws(()=>core.routeSegments({status:'available',points:[{x:1,z:1}]}),/坐标/);
});

test('editing requests a serialized suggestion without accepting or changing cart',async()=>{
  const calls=[],suggestion={id:22,objective:'save_money',solver_status:'FEASIBLE',items:[],allocations:[]};
  const h=harness({edit:async()=>{calls.push('edit');return response({task:{...task(),task_revision:3,plan_stale:true}});},plan:async(id,body,replan)=>{calls.push('plan');assert.equal(body.expected_task_revision,3);assert.equal(replan,true);return response({plan:suggestion});},accept:async()=>calls.push('accept'),cart:async()=>calls.push('cart')});
  await h.controller.refresh();await h.controller.edit({purpose:'changed'});
  assert.deepEqual(calls,['edit','plan']);assert.equal(h.controller.state.task.task_revision,3);assert.equal(h.controller.state.plans[0].id,22);h.controller.stop();
});
test('failed automatic suggestion keeps edited task and exposes explicit retry, never loops on refresh',async()=>{
  let attempts=0;const changed={...task(),task_revision:3,plan_stale:true};
  const h=harness({edit:async()=>response({task:changed}),detail:async()=>response({task:changed}),plan:async()=>{attempts++;throw new Error('planner unavailable');}});
  await h.controller.refresh();await h.controller.edit({purpose:'changed'});
  assert.equal(h.controller.state.task.task_revision,3);assert.equal(h.controller.state.suggestionError,'planner unavailable');assert.equal(attempts,1);
  await h.controller.refresh(7);assert.equal(attempts,1);await h.controller.retrySuggestion();assert.equal(attempts,2);h.controller.stop();
});

test('v1.0.2 catalog, configuration revisions and event updates obey frozen contract types',async()=>{
  const value={api_version:'1.0.2',catalog_fingerprint:'abc',inventory_snapshot_at:'2026-10-10T00:00:00Z',requirements:[{key:'fruit',title:'水果',unit_code:'piece',supplies:[{product_id:12,rule_id:1,units_supplied:2,verification_source:'包装'}]}],products:[{product_id:12,name:'苹果',price_cents:300,stock_quantity:9,purchase_profile:null,identity_notice:'人工核对'}],navigation_available:false,layout_revision:1,navigation_revision:0};
  const paths=[],client=core.createClient(async(path)=>{paths.push(path);return value;});
  assert.deepEqual((await client.catalog()).requirements,value.requirements);
  assert.equal(paths[0],'/api/shopping/task-catalog');
  await assert.rejects(core.createClient(async()=>({...value,requirements:[{...value.requirements[0],supplies:[{...value.requirements[0].supplies[0],units_supplied:'2'}]}]})).catalog(),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',rules:[],configuration_revision:'1'})).rules('supply'),e=>e.code==='INVALID_RESPONSE');
  const updates=core.createClient(async(path)=>{paths.push(path);return {api_version:'1.0.2',round:{id:8,task_id:7,status:'active',mode:'device',started_at:'now',closed_at:null,close_reason:null},events:[],next_cursor:0,next_update_cursor:0};});
  await updates.events(8,0,17);assert.equal(paths.at(-1),'/api/shopping/check-rounds/8/events?cursor=0&limit=50&update_cursor=17');
});
test('round history restore replaces decided events by update revision and ignores late previous-round replies',async()=>{
  const active={id:8,status:'active',mode:'device'},closed={id:6,status:'closed',mode:'manual'};let updates=0;
  const h=harness({rounds:async()=>response({rounds:[active,closed],next_cursor:null}),events:async(id,cursor,updateCursor)=>{updates++;return response({round:id===6?closed:active,events:[{id:30,status:updates===1?'pending':'confirmed',event_revision:updates,candidates:[]}],next_cursor:30,next_update_cursor:updates});}});
  await h.controller.refresh();await h.controller.rounds();assert.equal(h.controller.state.rounds.length,2);
  await h.controller.selectRound(6);assert.equal(h.controller.state.events[0].status,'pending');await h.controller.roundHistory();assert.equal(h.controller.state.events[0].status,'confirmed');h.controller.stop();
});

test('catalog selection preserves the exact verified requirement identity and never invents conversions',()=>{
  const row={key:'fruit_local',title:'本地水果',unit_code:'pack',supplies:[{product_id:12,units_supplied:6}]};
  const selected=core.catalogRequirement([row],'fruit_local|pack');assert.equal(selected.key,row.key);assert.equal(selected.title,row.title);assert.equal(selected.unit_code,'pack');assert.equal(selected.required_quantity,1);assert.deepEqual(selected.accepted_product_ids,[]);
  assert.throws(()=>core.catalogRequirement([row],'fruit_local|piece'),/核实需求/);
});
test('customer evidence text preserves historical verification and server reasons',()=>{
  assert.match(core.profileText({brand:'甲',specification:'6粒',verified:true,verification_source:'当时包装记录',unit_code:'pack',package_quantity:6}),/当时包装记录/);
  assert.match(core.profileText(null),/未知/);assert.match(core.profileText({brand:'甲',verified:false}),/未核实/);
  const texts=core.planDetails({inventory_snapshot_at:'server-time',changes:[{product_id:12,before_quantity:2,after_quantity:3,reason:'服务器库存与供给约束'}],diagnostics:[{code:'X',detail:'预算不足'}],substitution_suggestions:[{source_product_id:12,target_product_id:13,requirement_key:'fruit',units_supplied:2,unit_code:'piece',verification_source:'替代核实'}]});
  assert.ok(texts.some(t=>t.includes('2 → 3')&&t.includes('服务器库存与供给约束')));assert.ok(texts.some(t=>t.includes('预算不足')));assert.ok(texts.some(t=>t.includes('替代核实')));
});

test('demo technical version follows the adapted core rather than a stale hardcoded version',()=>{
  const source=require('node:fs').readFileSync(require('node:path').join(__dirname,'../frontend/src/features/store/TaskDemo.vue'),'utf8');assert.match(source,/api_version:taskCore.VERSION/);
});

test('round replay keeps latest revision once and stale history cannot overwrite a refreshed round',async()=>{
  const round={id:8,status:'closed',mode:'device'},late=defer();let count=0;
  const h=harness({rounds:async()=>response({rounds:[round],next_cursor:null}),events:async()=>++count===1?response({round,events:[{id:30,event_revision:3,status:'confirmed',candidates:[]},{id:30,event_revision:1,status:'pending',candidates:[]}],next_cursor:30,next_update_cursor:3}):late.promise});
  await h.controller.refresh();await h.controller.selectRound(8);assert.equal(h.controller.state.events.length,1);assert.equal(h.controller.state.events[0].status,'confirmed');
  const reading=h.controller.roundHistory();await h.controller.refresh(7);late.resolve(response({round,events:[{id:31,status:'expired',candidates:[]}],next_cursor:31}));await reading;assert.equal(h.controller.state.events.length,0);h.controller.stop();
});
test('restoring stale accepted preference plan requests one suggestion for unchanged inputs',async()=>{
  let calls=0;const stale={...task(),accepted_plan_id:20,plan_stale:true,needs_replan:true,plan:{id:20,objective:'preference'}};
  const h=harness({detail:async()=>response({task:stale}),plan:async(id,body,replan)=>{calls++;assert.equal(body.objective,'preference');assert.equal(replan,true);return response({plan:{id:21,objective:'preference'}});}});
  await h.controller.refresh(7);await h.controller.refresh(7);assert.equal(calls,1);assert.equal(h.controller.state.plans[0].id,21);h.controller.stop();
});

test('reconciliation explains actual surplus and accepted-plan differences without asserting physical replacement',()=>{
  const rows=core.reconciliationDetails({requirements:[{title:'水果',unit_code:'piece',surplus_quantity:2}],budget_difference_cents:300,plan_quantity_changes:[{product_id:12,before_quantity:2,after_quantity:3}]});
  assert.ok(rows.some(t=>t.includes('供给过量 2 piece')&&t.includes('不等同浪费')));assert.ok(rows.some(t=>t.includes('已接受方案')&&t.includes('+¥3.00')));assert.ok(rows.some(t=>t.includes('2 → 3')&&t.includes('实际购物车')));
  assert.ok(core.reconciliationDetails({requirements:[],budget_difference_cents:null,plan_quantity_changes:[]}).some(t=>t.includes('未提供可比较')));
});
test('unknown automatic plan retains explicit retry instead of implying an executable suggestion',async()=>{
  const h=harness({edit:async()=>response({task:{...task(),task_revision:3}}),plan:async()=>response({plan:{id:22,solver_status:'UNKNOWN',diagnostics:[{detail:'缺少当前导航'}]}})});await h.controller.refresh();await h.controller.edit({purpose:'changed'});assert.match(h.controller.state.suggestionError,/缺少当前导航/);h.controller.stop();
});

test('v1.0.2 rejects malformed nested plan, profile, rule and reconciliation values',async()=>{
  const plan={id:21,solver_status:'FEASIBLE',items:[],allocations:[],created_at:null,inventory_snapshot_at:null,stock_snapshot:[],changes:[],diagnostics:[],substitution_suggestions:[],walking_route:null,walking_search:null};
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',plan:{...plan,items:[{product_id:12,name:'苹果',quantity:'2',price_cents:300}]}})).plan(7,{}),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',configuration_revision:1,profile:{brand:12,specification:null,package_quantity:null,unit_code:null,verified:true,verification_source:null}})).profile(12),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',configuration_revision:1,rules:[{product_id:12,requirement_key:'fruit',title:'水果',unit_code:'piece',units_supplied:'1',verified:true,verification_source:'包装'}]})).rules('supply'),e=>e.code==='INVALID_RESPONSE');
  const reconciliation={token:'r',complete:true,total_cents:300,requirements:[{key:'fruit',title:'水果',unit_code:'piece',required_quantity:3,covered_quantity:3,missing_quantity:0,mandatory:true,surplus_quantity:'2'}],budget_difference_cents:null,plan_quantity_changes:[],extras:[],allocations:[],stock_conflicts:[],excluded_product_ids:[],pending_event_count:0,over_budget:false};
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',reconciliation})).reconcile(7,{}),e=>e.code==='INVALID_RESPONSE');
});
test('demo evidence includes actual inputs, configuration and reconciliation snapshots',()=>{
  const source=require('node:fs').readFileSync(require('node:path').join(__dirname,'../frontend/src/features/store/TaskDemo.vue'),'utf8');
  for(const key of ['input_snapshot','catalog_fingerprint','layout_revision','navigation_revision','reconciliation'])assert.ok(source.includes(key),key+' evidence missing');
});

test('restored walking objective requires a new user origin without reusing a historical route or changing objective',async()=>{
  let calls=0;const stale={...task(),accepted_plan_id:20,plan_stale:true,needs_replan:true,plan:{id:20,objective:'less_walking',walking_route:{points:[{floor_id:'f1',x:1,z:2}]}}};
  const h=harness({detail:async()=>response({task:stale}),plan:async()=>{calls++;throw new Error('server start missing');}});await h.controller.refresh(7);
  assert.equal(calls,0);assert.match(h.controller.state.suggestionError,/少走路.*重新确认起点/);assert.equal(h.controller.state.suggestionObjective,'less_walking');h.controller.stop();
});

test('late previous-round failures cannot overwrite a restored task',async()=>{
  const late=defer(),round={id:8,status:'closed'};const h=harness({events:()=>late.promise});await h.controller.refresh();h.controller.state.round=round;
  const read=h.controller.roundHistory();await h.controller.refresh(7);late.reject(new Error('obsolete event request'));await read;assert.equal(h.controller.state.error,'');h.controller.stop();
});

test('v1.0.2 rejects invalid history, activity, event and navigation structures before rendering',async()=>{
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',tasks:[{id:'7'}],next_cursor:null})).history(),e=>e.code==='INVALID_RESPONSE');
  const full={...task(),purpose:'采购',budget_cents:null,excluded_product_ids:[],accepted_plan_id:null,catalog_fingerprint:'hash',plan_stale:false,needs_replan:false,replan_basis_plan_id:null,activities:[{id:1,kind:'patch',payload:{},revision_after:2,created_at:'now',summary:{text:'invalid'}}]};
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',task:full})).detail(7),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',event:{id:30,candidates:'wrong'}})).decision(30,{}),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',configuration_revision:0,navigation:{layout_revision:1,verified:'true',fixture_rules:[],pickup_points:[],connections:[]}})).navigation(),e=>e.code==='INVALID_RESPONSE');
});

test('incremental event streams still require typed update cursors and event revisions',async()=>{
  const round={id:8,task_id:7,status:'active',mode:'device',started_at:'now',closed_at:null,close_reason:null},event={id:30,status:'pending',received_at:'now',candidates:[]};
  const response={api_version:'1.0.2',round,events:[event],next_cursor:30};
  await assert.rejects(core.createClient(async()=>response).events(8,0,0),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({...response,next_update_cursor:1})).events(8,0,0),e=>e.code==='INVALID_RESPONSE');
  await assert.rejects(core.createClient(async()=>({...response,next_update_cursor:1,events:[{...event,event_revision:'1'}]})).events(8,0,0),e=>e.code==='INVALID_RESPONSE');
});

test('verified configuration still rejects missing or empty verification evidence',async()=>{
  for(const verification_source of [null,'','   ',12]){
    const rule={product_id:12,requirement_key:'fruit',title:'水果',unit_code:'piece',units_supplied:1,verified:true,verification_source};
    await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',configuration_revision:1,rules:[rule]})).rules('supply'),e=>e.code==='INVALID_RESPONSE');
    const navigation={layout_revision:1,verified:true,verification_source,clearance_m:.2,grid_size_m:.25,fixture_rules:[],pickup_points:[],connections:[]};
    await assert.rejects(core.createClient(async()=>({api_version:'1.0.2',configuration_revision:1,navigation})).navigation(),e=>e.code==='INVALID_RESPONSE');
  }
});
