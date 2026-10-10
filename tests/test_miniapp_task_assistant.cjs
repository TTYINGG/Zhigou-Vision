// Explicit contract Mock: no backend or hardware result is asserted here.
const {test}=require('node:test'),assert=require('node:assert/strict');
const storage={},timers=new Map();let nextTimer=0,definition;
global.setTimeout=fn=>{const n=++nextTimer;timers.set(n,fn);return n;};global.clearTimeout=n=>timers.delete(n);
global.wx={getStorageSync:k=>storage[k]||'',setStorageSync:(k,v)=>storage[k]=v,removeStorageSync:k=>delete storage[k],showModal:o=>{global.modal=o;},showToast(){},navigateTo:o=>{global.navigation=o.url;},switchTab(){},stopPullDownRefresh(){}};
global.getApp=()=>({globalData:{}});global.Page=p=>{definition=p;};
const api=require('../wxapp/utils/api');require('../wxapp/pages/task-assistant/index');
api.toUserMessage=e=>e.message;
const fixture=()=>({id:7,user_id:4,purpose:'采购水果',status:'active',task_revision:2,cart_revision:0,budget_cents:1500,excluded_product_ids:[],accepted_plan_id:null,picked:{},active_round:null,order:null,plan:null,activities:[],requirements:[{key:'fruit',title:'水果',required_quantity:3,unit_code:'piece',mandatory:true,accepted_product_ids:[],preferred_product_ids:[],locked_product_id:null,planned_quantity:0,user_picked_quantity:0,confirmed_allocated_quantity:0,ordered_allocated_quantity:0,paid_allocated_quantity:0}]});
const version=data=>({api_version:'1.0.0',...data});
function page(){const p={...definition,data:JSON.parse(JSON.stringify(definition.data)),setData(update){for(const [path,v] of Object.entries(update)){const parts=path.replace(/\[(\d+)\]/g,'.$1').split('.');let target=this.data;for(const key of parts.slice(0,-1))target=target[key]??(target[key]={});target[parts.at(-1)]=v;}}};p.onLoad({});return p;}
const event=(dataset,value)=>({currentTarget:{dataset},detail:{value}});
const flush=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
test('native task restores server quantities, confirms absolute manual writes, and resumes after leaving',async()=>{
  api.setBaseUrl('http://contract-mock.invalid');api.setAuthToken('A');let task=fixture(),writes=[];
  api.request=async(path,options={})=>{
    if(path==='/api/member/summary')return {user:{id:4}};
    if(path==='/api/products')return {products:[{id:12,name:'苹果',price_cents:300}]};
    if(path==='/api/store-map')throw new Error('没有地图');
    if(path==='/api/state')return {device:{},cart:{items:[],total_cents:0}};
    if(path.endsWith('/reconcile'))return version({reconciliation:{token:'mock',task_revision:3,cart_revision:1,complete:false,total_cents:600,requirements:[{key:'fruit',required_quantity:3,covered_quantity:2,missing_quantity:1,mandatory:true}],extras:[],allocations:[],pending_event_count:0,over_budget:false,stock_conflicts:[],excluded_product_ids:[]}});
    if(path.includes('/cart-items')){writes.push(options.data);task={...task,task_revision:3,cart_revision:1};return version({task,cart:{items:[{product_id:12,quantity:2}],total_cents:600}});}
    if(path.startsWith('/api/shopping/tasks?'))return version({tasks:[task],next_cursor:null});
    return version({task});
  };
  const p=page();await p.onShow();assert.equal(p.data.error,'');assert.equal(p.data.task.requirements[0].required_quantity,3);assert.equal(p.data.budgetText,'¥15.00');
  p.manualProduct(event({},0));p.manualInput(event({field:'quantity'},'2'));const write=p.manualConfirm();modal.success({confirm:true});await write;assert.equal(writes.length,1);assert.equal(writes[0].quantity,2);assert.equal(writes[0].expected_task_revision,2);assert.equal(p.data.task.task_revision,3);
  await p.changeStage(event({stage:'diff'}));assert.equal(p.data.reconciliation.totalText,'¥6.00','entering differences automatically obtains server reconciliation');
  const delayed=p.manualConfirm();p.onHide();modal.success({confirm:true});await delayed;assert.equal(writes.length,1,'stale modal cannot submit');
  await p.onShow();assert.equal(p.data.task.task_revision,3);p.onUnload();assert.equal(timers.size,0);
});
test('native account switch clears sensitive task and stale membership response',async()=>{
  api.setAuthToken('A');let resolveSummary;api.request=path=>path==='/api/member/summary'?new Promise(r=>resolveSummary=r):Promise.resolve(version({task:fixture(),tasks:[]}));
  const p=page(),loading=p.onShow();p.onHide();api.clearAuthToken();api.setAuthToken('B');resolveSummary({user:{id:4}});await loading;assert.equal(p.data.task,null);assert.equal(p.identity,null);p.onUnload();
});
test('unique candidate still requires explicit SKU choice, and stale close modal cannot POST',async()=>{
  const p=page();p.visible=true;p.generation=1;p.controller={state:{events:[{id:30,candidates:[{product_id:12}]}]},decision(){throw new Error('should not submit');},closeRound(){throw new Error('stale close');},stop(){}};
  await p.decide(event({id:30}));assert.match(p.data.localError,/主动选择/);const closed=p.closeRound();p.onHide();modal.success({confirm:true});await closed;p.onUnload();
});

test('native catalog selection copies actual unit and exposes frozen evidence details',()=>{
  const p=page();p.setData({catalog:{requirements:[{key:'real_fruit',title:'本地核实水果',unit_code:'pack',supplies:[]}]},draft:{requirements:[{}],excluded_product_ids:[]},products:[]});
  p.catalogRequirement(event({index:0},0));assert.equal(p.data.draft.requirements[0].unit_code,'pack');assert.equal(p.data.draft.requirements[0].key,'real_fruit');
});

test('loading active-round history while polling is pending keeps polling alive',async()=>{
  const core=require('../wxapp/utils/shopping-task-core'),round={id:8,status:'active',mode:'device'};let count=0,resolvePoll;
  const task={...fixture(),active_round:round};const controller=core.createController({client:{current:async()=>version({task}),detail:async()=>version({task}),events:async()=>++count===2?new Promise(resolve=>resolvePoll=resolve):version({round,events:[],next_cursor:0,next_update_cursor:0})},request:async path=>path.endsWith('/products')?{products:[]}:path.endsWith('/store-map')?{layout:{floors:[]},revision:1}:{cart:{items:[]}},context:()=> 'poll-test',identity:()=>4,newId:()=> 'key',changed:()=>{}});
  await controller.refresh();const timer=Array.from(timers.values()).at(-1),poll=timer();await flush();await controller.roundHistory();resolvePoll(version({round,events:[],next_cursor:0,next_update_cursor:0}));await poll;assert.equal(timers.size,1);controller.stop();assert.equal(timers.size,0);
});
