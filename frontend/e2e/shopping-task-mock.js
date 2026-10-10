// EXPLICIT v1.0.0 CONTRACT MOCK. Never imported by production code.
export async function shoppingTaskMock(page,options={}){
  await page.addInitScript(()=>document.addEventListener('DOMContentLoaded',()=>{
    const banner=document.createElement('div');banner.id='contract-mock-banner';banner.textContent='客户端契约 Mock 测试 · 非真实后端 · 非真实识别';banner.style.cssText='position:fixed;bottom:0;left:0;right:0;background:#7a4116;color:white;z-index:99999;text-align:center;padding:4px';document.body.appendChild(banner);
  }));
  const calls=[],products=[{id:12,name:'Mock 苹果',price_cents:300,stock_quantity:10,active:true,unit:'个',map_shelf_id:'s1',map_floor_id:'f1',map_level:2,location_display:'测试一层 · 水果架'},{id:13,name:'Mock 另一 SKU',price_cents:400,stock_quantity:10,active:true,unit:'个'}];
  const layout={width:10,depth:8,is_demo:true,floors:[{id:'f1',name:'测试一层',width:10,depth:8}],shelves:[{id:'s1',name:'水果架',floor_id:'f1',x:3,z:3,width:2,depth:1,height:2,levels:3,color:'#8fa799',rotation:0}],walls:[],fixtures:[],entrance:{floor_id:'f1',x:1,z:1},modules:[]};
  let task=null,plan=null,cart={items:[],item_count:0,total_cents:0},round=null,events=[],order=null,profile=null,bindings=[],rules=[],navigation=null,planId=20;
  const req=()=>({key:'fruit',title:'水果',required_quantity:3,unit_code:'piece',mandatory:true,accepted_product_ids:[],preferred_product_ids:[],locked_product_id:null});
  function update(){if(!task)return;task.cart_revision++;task.task_revision++;task.requirements=task.requirements.map(r=>({...r,confirmed_allocated_quantity:Math.min(r.required_quantity,cart.items.reduce((sum,i)=>sum+i.quantity,0))}));}
  function setQuantity(id,q){const p=products.find(p=>p.id===id);cart.items=cart.items.filter(i=>i.product_id!==id);if(q)cart.items.push({product_id:id,name:p.name,quantity:q,unit_price_cents:p.price_cents,subtotal_cents:p.price_cents*q});cart.item_count=cart.items.reduce((sum,i)=>sum+i.quantity,0);cart.total_cents=cart.items.reduce((sum,i)=>sum+i.subtotal_cents,0);update();}
  const state=()=>({cart,device:{cart_binding:'mine',connected:true},camera:{available:false}});
  async function respond(route,body,status=200,version=true){return route.fulfill({status,contentType:'application/json',body:JSON.stringify(version?{api_version:'1.0.0',configuration_revision:0,...body}:body)});}
  await page.route('**/api/products',route=>respond(route,{products},200,false));
  await page.route('**/api/state',route=>respond(route,state(),200,false));
  await page.route('**/api/store-map',route=>respond(route,{layout,products,revision:1},200,false));
  await page.route('**/api/cart/device/*',route=>respond(route,state(),200,false));
  await page.route('**/api/shopping/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname,method=request.method(),body=request.postDataJSON()||{};calls.push({path,method,body});
    if(path==='/api/shopping/task-catalog')return respond(route,{requirements:[{key:'fruit',title:'水果',unit_code:'piece',supplies:[]}],products:[]});
    if(path.endsWith('/preview'))return respond(route,{draft:{purpose:body.purpose,budget_cents:null,requirements:[req()],excluded_product_ids:[]},warnings:['Mock 草稿：默认数量建议须用户确认'],needs_confirmation:true,source:'local_rules'});
    if(path==='/api/shopping/tasks'&&method==='POST'){
      task={id:7,user_id:4,status:'active',task_revision:1,cart_revision:0,...body,requirements:body.requirements.map(r=>({...r,planned_quantity:0,user_picked_quantity:0,confirmed_allocated_quantity:0,ordered_allocated_quantity:0,paid_allocated_quantity:0})),accepted_plan_id:null,picked:{},active_round:null,order:null,plan:null,activities:[],created_at:'2026-10-10T02:00:00+00:00',updated_at:'2026-10-10T02:00:00+00:00'};
      return respond(route,{task},201);
    }
    if(path.endsWith('/current'))return respond(route,{task:task&&['active','awaiting_payment'].includes(task.status)?task:null});
    if(path==='/api/shopping/tasks')return respond(route,{tasks:task?[task]:[],next_cursor:null});
    if(path.endsWith('/result'))return respond(route,{task,order,allocation_snapshot:{source:'MOCK_CONTRACT'}});
    if(method==='PATCH'){const previous=task.requirements;Object.assign(task,body);task.requirements=body.requirements.map(r=>({...previous.find(p=>p.key===r.key),...r}));task.task_revision++;plan=null;task.plan=null;return respond(route,{task});}
    if(path.endsWith('/accept')){task.accepted_plan_id=plan.id;task.plan=plan;task.task_revision++;task.requirements.forEach(r=>r.planned_quantity=r.required_quantity);return respond(route,{task});}
    if(path.endsWith('/plans')||path.endsWith('/replan')){
      if(method==='GET')return respond(route,{plans:plan?[plan]:[],next_cursor:null});
      plan={id:++planId,task_id:7,task_revision:task.task_revision,cart_revision:task.cart_revision,catalog_fingerprint:'MOCK_ONLY',solver_status:options.solverStatus||'FEASIBLE',objective:body.objective,total_cents:task.requirements[0].required_quantity*300,items:[{product_id:12,name:'Mock 苹果',quantity:task.requirements[0].required_quantity,price_cents:300}],allocations:[{requirement_key:'fruit',product_id:12,sales_quantity:task.requirements[0].required_quantity,supplied_quantity:task.requirements[0].required_quantity,rule_id:5}],explanations:[{rule_id:5,product_ids:[12],outcome:'Mock 核实供给关系',source_revision:'MOCK_ONLY',evidence_refs:['测试数据，非实际包装核实']}],diagnostics:[],budget_counterfactual:null};return respond(route,{plan});
    }
    if(path.endsWith('/cart-items')){setQuantity(body.product_id,body.quantity);return respond(route,{task,cart});}
    if(path.endsWith('/picked')){task.task_revision++;task.picked[body.product_id]=body.quantity;task.requirements[0].user_picked_quantity=Math.min(task.requirements[0].required_quantity,body.quantity);return respond(route,{task});}
    if(path.endsWith('/check-rounds')&&method==='GET')return respond(route,{rounds:round?[round]:[],next_cursor:null});
    if(path.endsWith('/check-rounds')){round={id:8,task_id:7,status:'active',mode:body.mode,started_at:'2026-10-10T02:00:00+00:00',closed_at:null,close_reason:null};task.active_round=round;
      events=body.mode==='device'?[{id:30,round_id:8,device_event_id:'MOCK-1',class_label:'apple',source:'contract_fixture',received_at:'2026-10-10T02:00:00+00:00',status:'pending',candidates:products.map(p=>({product_id:p.id,name:p.name,price_cents:p.price_cents,stock_quantity:p.stock_quantity,excluded:false})),decision:null,confidence:null,image_alignment:'unavailable'}]:[];return respond(route,{round});}
    if(path.endsWith('/events')){const cursor=Number(new URL(request.url()).searchParams.get('cursor')||0);return respond(route,{round,events:events.filter(e=>e.id>cursor),next_cursor:events.at(-1)?.id||cursor});}
    if(path.endsWith('/decision')){const event=events[0];event.status=body.decision==='ignore'?'ignored':'confirmed';event.decision=body;if(body.decision==='confirm')setQuantity(body.product_id,(cart.items.find(i=>i.product_id===body.product_id)?.quantity||0)+body.quantity);return respond(route,{event,task,cart});}
    if(path.endsWith('/close')){round.status='closed';round.close_reason=body.reason;task.active_round=null;events.forEach(e=>{if(e.status==='pending')e.status='expired';});return respond(route,{round});}
    if(path.endsWith('/reconcile'))return respond(route,{reconciliation:{token:'MOCK-'+task.cart_revision,task_revision:task.task_revision,cart_revision:task.cart_revision,catalog_fingerprint:'MOCK_ONLY',solver_status:'OPTIMAL',complete:task.requirements[0].confirmed_allocated_quantity>=task.requirements[0].required_quantity,total_cents:cart.total_cents,over_budget:false,requirements:task.requirements.map(r=>({key:r.key,required_quantity:r.required_quantity,covered_quantity:r.confirmed_allocated_quantity,missing_quantity:r.required_quantity-r.confirmed_allocated_quantity,mandatory:r.mandatory})),allocations:[],extras:[],excluded_product_ids:[],pending_event_count:events.filter(e=>e.status==='pending').length,stock_conflicts:[]}});
    if(path.endsWith('/checkout')){
      if(options.staleCheckout)return respond(route,{error:'Mock 购物车版本过期，请重新核对',error_code:'STALE_CART'},409);
      order={order_number:'SC-MOCK-1',created_at:'2026-10-10T02:00:00+00:00',payment_status:'pending',order_status:'pending',total_cents:cart.total_cents,items:cart.items,points_awarded:0};task.status='awaiting_payment';task.order=order;task.requirements.forEach(r=>{r.ordered_allocated_quantity=r.confirmed_allocated_quantity;r.confirmed_allocated_quantity=0;});cart={items:[],item_count:0,total_cents:0};task.cart_revision++;return respond(route,{task,order},201);
    }
    if(path.endsWith('/route'))return respond(route,{route:{status:'available',floor_id:'f1',start_source:'user',points:[{floor_id:'f1',x:1,z:1},{floor_id:'f1',x:2,z:1},{floor_id:'f1',x:2,z:2}],pickup_points:[{product_id:12,floor_id:'f1',x:2,z:2}],distance_m:2,distance_unit:'m',unreachable:[],layout_revision:1,navigation_revision:2,warnings:['Mock 路线，仅验证坐标绘制']}});
    if(path.endsWith('/cancel')||path.endsWith('/archive')){task.status=path.endsWith('/cancel')?'cancelled':'archived';return respond(route,{task});}
    return respond(route,{task});
  });
  await page.route('**/api/orders/SC-MOCK-1**',async route=>{
    const path=new URL(route.request().url()).pathname;if(path.endsWith('/pay')){order.payment_status='paid';order.payment_method='wechat_demo';task.status=task.requirements.every(r=>r.ordered_allocated_quantity>=r.required_quantity)?'completed':'partial';task.requirements.forEach(r=>r.paid_allocated_quantity=r.ordered_allocated_quantity);}
    if(path.endsWith('/cancel')){order.order_status='cancelled';task.status='active';task.requirements.forEach(r=>r.ordered_allocated_quantity=0);}
    return respond(route,{order},200,false);
  });
  await page.route(/\/api\/admin\/(?:products\/\d+\/(?:purchase-profile|recognition-bindings)|shopping\/(?:supply|substitution)-rules|store-navigation)/,async route=>{
    const path=new URL(route.request().url()).pathname,method=route.request().method(),body=route.request().postDataJSON();calls.push({path,method,body});
    if(path.endsWith('/purchase-profile')){if(method==='PUT')profile=body.profile;return respond(route,{profile});}
    if(path.endsWith('/recognition-bindings')){if(method==='PUT')bindings=body.bindings;return respond(route,{bindings});}
    if(path.endsWith('/store-navigation')){if(method==='PUT')navigation=body.navigation;return respond(route,{navigation,navigation_revision:1});}
    if(method==='PUT')rules=body.rules;return respond(route,{rules});
  });
  return {calls,getTask:()=>task,getCart:()=>cart};
}
