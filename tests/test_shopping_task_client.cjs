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
  for(const api_version of ['1.0.2','1.1.0','2.0.0','1.0','1.0.1-beta',null])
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
