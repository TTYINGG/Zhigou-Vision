import { test, expect } from '@playwright/test';
import { createRequire } from 'node:module';
import { randomUUID } from 'node:crypto';
const core=createRequire(import.meta.url)('../../wxapp/utils/shopping-task-core.js');

async function login(page,identifier){
  await page.goto('/login');
  await page.getByLabel('账号或手机号').fill(identifier);
  await page.getByLabel('密码',{exact:true}).fill('e2e-password-123');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await expect(page).toHaveURL(identifier==='e2e_merchant'?'/manage/home':'/shop/home');
}
async function configPut(request,path,token,data){
  const headers={'X-User-Token':token},current=await (await request.get(path,{headers})).json();
  return request.put(path,{headers,data:{...data,expected_configuration_revision:current.configuration_revision}});
}
async function prepare(request){
  const suffix=randomUUID().replaceAll('-','').slice(0,12),username='task_'+suffix,key='fruit_'+suffix;
  const account=await request.post('/api/auth/register',{data:{username,nickname:'真实联调临时顾客',password:'e2e-password-123'}});
  expect(account.ok()).toBe(true);
  const customer=await account.json();
  const merchantResponse=await request.post('/api/auth/login',{data:{identifier:'e2e_merchant',password:'e2e-password-123'}});
  expect(merchantResponse.ok()).toBe(true);
  const merchant=await merchantResponse.json();
  const catalog=await (await request.get('/api/products')).json();
  const product=catalog.products.find(p=>p.recognition_label==='apple');
  expect(product).toBeTruthy();
  const saved=await configPut(request,'/api/admin/shopping/supply-rules',merchant.token,{rules:[{
    product_id:product.id,requirement_key:key,title:'联调水果',unit_code:'piece',units_supplied:1,
    verified:true,verification_source:'临时测试资料：每销售单位一件，非实物包装核实'
  }]});
  expect(saved.ok()).toBe(true);
  return {username,key,product,customer,merchant};
}
async function create(page,fixture){
  await page.goto('/shop/task');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await page.getByLabel('采购目的',{exact:true}).fill('采购3个联调水果');
  await page.getByRole('button',{name:'解析为可编辑草稿'}).click();
  await expect(page.getByLabel('需求数量',{exact:true})).toHaveValue('3');
  await page.getByLabel('采购预算',{exact:true}).fill('100');
  await page.getByLabel('允许商品').selectOption([String(fixture.product.id)]);
  await page.getByRole('button',{name:'用户确认创建任务'}).click();
  await expect(page.locator('.task-heading')).toContainText('执行中');
  await page.getByRole('button',{name:'计算省钱方案'}).click();
  await expect(page.getByText('已证明所选目标最优',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'接受此方案（不会自动入车）'}).click();
  await expect(page.getByRole('button',{name:'当前已接受'})).toBeDisabled();
}
async function quantity(page,fixture,value){
  await page.getByRole('tab',{name:'固定终端核验',exact:true}).click();
  await page.getByLabel('人工确认商品').selectOption(String(fixture.product.id));
  await page.getByLabel('人工确认数量').fill(String(value));
  await page.getByRole('button',{name:'确认后写入数量'}).click();
  await page.getByRole('button',{name:'确认继续',exact:true}).click();
  await page.getByRole('tab',{name:'差异与结算',exact:true}).click();
  await expect(page.getByText(`联调水果：要求 3，覆盖 ${Math.min(3,value)}，缺少 ${Math.max(0,3-value)}。`)).toBeVisible();
}
async function checkout(page){
  await page.getByRole('button',{name:'结算前重新核对并确认下单'}).click();
  await page.getByRole('button',{name:'确认创建订单',exact:true}).click();
  await expect(page).toHaveURL(/\/shop\/orders\/[^/?]+\?taskId=\d+/);
  await expect(page.getByRole('heading',{name:'等待支付'})).toBeVisible();
}
async function pay(page){
  await page.getByRole('button',{name:'模拟支付',exact:true}).click();
  await page.getByRole('button',{name:'确认支付',exact:true}).click();
  await expect(page.getByRole('heading',{name:'支付已完成'})).toBeVisible();
  await page.getByRole('link',{name:'← 返回采购任务与支付结果'}).click();
  await page.getByRole('tab',{name:'结果与历史',exact:true}).click();
}

function tokenTransport(request,token){
  return async(path,options={})=>{
    const response=await request.fetch(path,{method:options.method||'GET',headers:{'X-User-Token':token},data:options.body});
    const body=await response.json();
    if(!response.ok())throw Object.assign(new Error(body.error),{status:response.status(),code:body.error_code,data:body});
    return body;
  };
}
async function serialController(request){
  const fixture=await prepare(request),transport=tokenTransport(request,fixture.customer.token),client=core.createClient(transport),saved=new Map();
  const admin=await (await request.post('/api/auth/login',{data:{identifier:'e2e_admin',password:'e2e-password-123'}})).json();
  await client.create({idempotency_key:randomUUID(),purpose:'合成串口输入的真实API回归',requirements:[{key:fixture.key,title:'联调水果',unit_code:'piece',required_quantity:3,mandatory:true,accepted_product_ids:[fixture.product.id],preferred_product_ids:[],locked_product_id:null}],budget_cents:null,excluded_product_ids:[]});
  const controller=core.createController({client,request:transport,context:()=>fixture.username,identity:()=>fixture.customer.user.id,newId:randomUUID,storage:{get:k=>saved.get(k),set:(k,v)=>saved.set(k,v),remove:k=>saved.delete(k)},changed:()=>{}});
  await controller.refresh();
  const inject=async(label)=>{
    const response=await request.post('/api/__e2e/serial-fixture',{headers:{'X-User-Token':admin.token,'X-Fixture-User-Token':fixture.customer.token},data:label?{label,event_id:randomUUID()}:{}});
    const body=await response.json();expect(response.ok(),JSON.stringify(body)).toBe(true);expect(body.source).toContain('synthetic serial fixture');
  };
  await inject();await controller.beginRound('device');expect(controller.state.error).toBe('');
  await inject(fixture.product.recognition_label);await controller.refresh();
  expect(controller.state.events).toHaveLength(1);expect(controller.state.events[0].source).toBe('serial');
  const cleanup=async()=>{controller.stop();await request.post('/api/cart/device/release',{headers:{'X-User-Token':fixture.customer.token},data:{}});};
  return {fixture,client,controller,inject,cleanup};
}

test('REAL API + SYNTHETIC SERIAL: confirm and ignore succeed without retaining write intents',async({request})=>{
  const {fixture,client,controller,inject,cleanup}=await serialController(request);
  try{
    await controller.decision(controller.state.events[0],fixture.product.id,1);
    expect(controller.state.error).toBe('');expect(controller.state.pendingWrites).toHaveLength(0);expect(controller.state.events[0].status).toBe('confirmed');
    await inject(fixture.product.recognition_label);await controller.refresh();
    const pending=controller.state.events.find(e=>e.status==='pending');expect(pending).toBeTruthy();
    await controller.decision(pending,null,0,true);
    expect(controller.state.error).toBe('');expect(controller.state.pendingWrites).toHaveLength(0);expect(controller.state.events.find(e=>e.id===pending.id).status).toBe('ignored');
    expect((await client.detail(controller.state.task.id)).task.cart_revision).toBe(1);
  }finally{await cleanup();}
});

test('REAL API + SYNTHETIC SERIAL: closing expires pending events and restores accurate source without error',async({request})=>{
  const {controller,cleanup}=await serialController(request);
  try{
    await controller.closeRound();expect(controller.state.error).toBe('');expect(controller.state.round.status).toBe('closed');
    expect(controller.state.events).toHaveLength(1);expect(controller.state.events[0].status).toBe('expired');expect(controller.state.events[0].source).toBe('serial');
  }finally{await cleanup();}
});

test('REAL API + SYNTHETIC SERIAL: legacy ID event pagination remains readable',async({request})=>{
  const {client,controller,cleanup}=await serialController(request);
  try{const data=await client.events(controller.state.round.id,0);expect(data.events[0].source).toBe('serial');expect(data.next_cursor).toBe(data.events[0].id);}
  finally{await cleanup();}
});

for(const type of ['supply','substitution','navigation'])test(`REAL BACKEND: unverified ${type} with null source saves and reloads through client`,async({request})=>{
  const fixture=await prepare(request),client=core.createClient(tokenTransport(request,fixture.merchant.token));
  let payload,current,put,get;
  if(type==='navigation'){
    const map=await (await request.get('/api/store-map')).json();
    payload={navigation:{layout_revision:map.revision,verified:false,verification_source:null,clearance_m:.2,grid_size_m:.25,fixture_rules:[],pickup_points:[],connections:[]}};
    current=await client.navigation();put=body=>client.navigation(body);get=()=>client.navigation();
  }else{
    const rule={requirement_key:fixture.key,unit_code:'piece',units_supplied:1,verified:false,verification_source:null};
    if(type==='supply')Object.assign(rule,{product_id:fixture.product.id,title:'未核实草稿'});
    else{const catalog=await (await request.get('/api/products')).json();Object.assign(rule,{source_product_id:fixture.product.id,target_product_id:catalog.products.find(p=>p.id!==fixture.product.id).id});}
    payload={rules:[rule]};current=await client.rules(type);put=body=>client.rules(type,body);get=()=>client.rules(type);
  }
  const saved=await put({...payload,expected_configuration_revision:current.configuration_revision}),read=await get();
  expect(read.configuration_revision).toBe(saved.configuration_revision);
  const value=type==='navigation'?read.navigation:read.rules[0];expect(value.verified).toBe(false);expect(value.verification_source).toBeNull();
});

test('REAL BACKEND v1.0.2: directory selects units, editing suggests without accepting, closed rounds restore',async({page,request})=>{
  const fixture=await prepare(request);await login(page,fixture.username);await page.goto('/shop/task');
  await page.getByLabel('采购目的',{exact:true}).fill('直接选择真实需求');
  await page.getByRole('button',{name:'添加具体需求'}).click();
  await page.getByLabel('选择已核实需求').selectOption(fixture.key+'|piece');
  await expect(page.getByLabel('门店需求类别')).toHaveValue(fixture.key);await expect(page.getByLabel('核实单位')).toHaveValue('piece');
  await page.getByLabel('需求数量',{exact:true}).fill('3');await page.getByRole('button',{name:'用户确认创建任务'}).click();
  await page.getByRole('button',{name:'计算省钱方案'}).click();await expect(page.getByText('库存输入时间：',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'接受此方案（不会自动入车）'}).click();
  await page.getByRole('tab',{name:'需求确认'}).click();await page.getByRole('button',{name:'修改数量、预算或锁定条件'}).click();
  await page.getByLabel('需求数量',{exact:true}).fill('4');await page.getByRole('button',{name:'用户确认修改任务'}).click();
  await expect(page.getByText('库存输入时间：',{exact:false}).first()).toBeVisible();await expect(page.getByText('旧方案已失效，请核对新建议并主动接受',{exact:false})).toBeVisible();
  await expect(page.getByRole('button',{name:'接受此方案（不会自动入车）'}).first()).toBeEnabled();
  const state=await (await request.get('/api/state',{headers:{'X-User-Token':fixture.customer.token}})).json();expect(state.cart.items).toHaveLength(0);
  await page.getByRole('tab',{name:'固定终端核验',exact:true}).click();await page.getByRole('button',{name:'无设备，全手动轮次'}).click();await page.getByRole('button',{name:'确认继续',exact:true}).click();
  await page.getByRole('button',{name:'明确结束本轮'}).click();await page.getByRole('button',{name:'确认继续',exact:true}).click();
  await page.reload();await page.getByRole('tab',{name:'固定终端核验',exact:true}).click();await page.getByRole('button',{name:'恢复本轮记录'}).first().click();await expect(page.getByText('已结束 · 全手动轮次',{exact:false})).toBeVisible();
});

test('REAL BACKEND v1.0.2: old configuration save is refused and draft survives',async({page,request})=>{
  const fixture=await prepare(request);await login(page,'e2e_merchant');await page.goto('/manage/task-data');await page.getByLabel('任务资料商品').selectOption(String(fixture.product.id));
  await page.getByLabel('核实品牌').fill('保留的本地草稿');
  const headers={'X-User-Token':fixture.merchant.token},current=await (await request.get(`/api/admin/products/${fixture.product.id}/purchase-profile`,{headers})).json();
  const changed=await request.put(`/api/admin/products/${fixture.product.id}/purchase-profile`,{headers,data:{profile:{...current.profile,brand:'另一端已保存'},expected_configuration_revision:current.configuration_revision}});expect(changed.ok()).toBe(true);
  await page.getByRole('button',{name:'保存并验证单位资料'}).click();await page.getByRole('button',{name:'确认保存',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('草稿已保留');await expect(page.getByLabel('核实品牌')).toHaveValue('保留的本地草稿');
  expect((await (await request.get(`/api/admin/products/${fixture.product.id}/purchase-profile`,{headers})).json()).profile.brand).toBe('另一端已保存');
});

test('REAL BACKEND v1.0.2: packaging surplus and cart differences are readable; demo exports actual inputs',async({page,request})=>{
  const fixture=await prepare(request);
  const configured=await configPut(request,'/api/admin/shopping/supply-rules',fixture.merchant.token,{rules:[{
    product_id:fixture.product.id,requirement_key:fixture.key,title:'联调水果',unit_code:'piece',units_supplied:2,verified:true,verification_source:'临时两件装测试资料，非实物核实'
  }]});expect(configured.ok()).toBe(true);
  await login(page,fixture.username);await create(page,fixture);await quantity(page,fixture,3);
  await expect(page.getByText('实际分配供给过量 1 piece',{exact:false})).toBeVisible();
  await expect(page.getByText(`实际购物车相对已接受方案金额变化：+${core.money(fixture.product.price_cents)}`,{exact:false})).toBeVisible();
  await expect(page.getByText('已接受方案 → 实际购物车 2 → 3',{exact:false})).toBeVisible();
  await page.goto('/shop/task-demo');await page.getByRole('button',{name:'开始观察记录',exact:true}).click();
  await page.getByRole('tab',{name:'差异与结算',exact:true}).click();await expect(page.getByText('实际分配供给过量 1 piece',{exact:false})).toBeVisible();
  await page.getByText('展开技术细节（仅演示端）',{exact:true}).click();await expect(page.locator('pre')).toContainText('"input_snapshot"');await expect(page.locator('pre')).toContainText('"navigation_revision"');
  const downloaded=page.waitForEvent('download');await page.getByRole('button',{name:'导出原始观察记录'}).click();
  const stream=await (await downloaded).createReadStream(),chunks=[];for await(const chunk of stream)chunks.push(chunk);
  const exported=JSON.parse(Buffer.concat(chunks).toString('utf8')),evidence=exported.records.at(-1).evidence;
  expect(evidence.api_version).toBe('1.0.2');expect(evidence.input_snapshot.requirements[0].key).toBe(fixture.key);expect(evidence.reconciliation.requirements[0].surplus_quantity).toBe(1);
  expect(JSON.stringify(exported)).not.toMatch(/"[^"\s]*(?:token|session|password|authorization)[^"\s]*"\s*:/i);
});

test('REAL BACKEND: Web cookie and token controller share tasks; stale reconciliation fails; complete payment closes task',async({page,request})=>{
  const fixture=await prepare(request);await login(page,fixture.username);await create(page,fixture);
  const transport=async(path,options={})=>{
    const response=await request.fetch(path,{method:options.method||'GET',headers:{'X-User-Token':fixture.customer.token},data:options.body});
    const body=await response.json();
    if(!response.ok())throw Object.assign(new Error(body.error),{status:response.status(),code:body.error_code,data:body});
    return body;
  };
  const client=core.createClient(transport),saved=new Map();
  const controller=core.createController({client,request:transport,context:()=>fixture.username,identity:()=>fixture.customer.user.id,
    newId:randomUUID,storage:{get:k=>saved.get(k),set:(k,v)=>saved.set(k,v),remove:k=>saved.delete(k)},changed:()=>{}});
  try{
    await controller.refresh();expect(controller.state.error).toBe('');expect(controller.state.task.accepted_plan_id).toBeTruthy();
    expect(controller.state.cart.items).toHaveLength(0); // Accepting a real plan never auto-adds.
    await controller.cart(fixture.product.id,1,'令牌端确认一件');expect(controller.state.error).toBe('');
    await page.reload();await page.getByRole('tab',{name:'差异与结算',exact:true}).click();
    await expect(page.getByText('联调水果：要求 3，覆盖 1，缺少 2。')).toBeVisible();
    const stale=await page.evaluate(async()=>{
      const {taskClient}=await import('/src/shared/shopping-task.js');const {task}=await taskClient.current();
      const revisions={expected_task_revision:task.task_revision,expected_cart_revision:task.cart_revision};
      const {reconciliation}=await taskClient.reconcile(task.id,revisions);return {id:task.id,...revisions,reconcile_token:reconciliation.token};
    });
    await controller.cart(fixture.product.id,3,'令牌端补足数量');expect(controller.state.error).toBe('');
    const conflict=await page.evaluate(async body=>{
      const {taskClient}=await import('/src/shared/shopping-task.js');
      try{await taskClient.checkout(body.id,{...body,allow_partial:true,checkout_token:crypto.randomUUID()});return 'unexpected_success';}
      catch(e){return e.code;}
    },stale);
    expect(conflict).toBe('STALE_TASK');
    expect((await client.detail(stale.id)).task.order).toBeNull();
    await page.reload();await page.getByRole('tab',{name:'差异与结算',exact:true}).click();
    await expect(page.getByText('联调水果：要求 3，覆盖 3，缺少 0。')).toBeVisible();
    await checkout(page);await pay(page);
    await expect(page.getByText('联调水果：目标 3 piece，已支付覆盖 3，缺少 0。')).toBeVisible();
    const result=await client.result(stale.id);expect(result.task.status).toBe('completed');expect(result.order.payment_status).toBe('paid');
    expect((await client.current()).task).toBeNull();
  }finally{controller.stop();}
});

test('REAL BACKEND: partial acknowledgement and demo payment preserve the actual missing quantity',async({page,request})=>{
  const fixture=await prepare(request);await login(page,fixture.username);await create(page,fixture);
  await quantity(page,fixture,2);await checkout(page);await pay(page);
  await expect(page.getByText('订单已支付，任务部分完成。支付不会消除原采购缺项。')).toBeVisible();
  await expect(page.getByText('联调水果：目标 3 piece，已支付覆盖 2，缺少 1。')).toBeVisible();
  await page.reload();await page.getByRole('tab',{name:'结果与历史',exact:true}).click();
  await expect(page.getByText('联调水果：目标 3 piece，已支付覆盖 2，缺少 1。')).toBeVisible();
});

test('REAL BACKEND: manual round closes and cancelled order resumes task without restoring cart',async({page,request})=>{
  const fixture=await prepare(request);await login(page,fixture.username);await create(page,fixture);
  await page.getByRole('tab',{name:'固定终端核验',exact:true}).click();
  await page.getByRole('button',{name:'无设备，全手动轮次'}).click();await page.getByRole('button',{name:'确认继续',exact:true}).click();
  await expect(page.getByText('本轮进行中 · 待确认 0')).toBeVisible();
  await page.getByRole('button',{name:'明确结束本轮'}).click();await page.getByRole('button',{name:'确认继续',exact:true}).click();
  await expect(page.getByText('当前没有进行中的轮次 · 待确认 0')).toBeVisible();
  await quantity(page,fixture,1);await checkout(page);
  await page.getByRole('button',{name:'取消订单',exact:true}).click();await page.getByRole('button',{name:'确认取消订单',exact:true}).click();
  await expect(page.getByRole('heading',{name:'订单已取消'})).toBeVisible();
  await page.getByRole('link',{name:'← 返回采购任务与支付结果'}).click();await page.getByRole('tab',{name:'结果与历史',exact:true}).click();
  await expect(page.getByText('订单已取消，任务可继续；原订单商品不会自动恢复购物车。')).toBeVisible();
  await expect(page.locator('.task-heading')).toContainText('执行中');
  await page.getByRole('tab',{name:'差异与结算',exact:true}).click();
  await expect(page.getByText('联调水果：要求 3，覆盖 0，缺少 3。')).toBeVisible();
});

test('REAL BACKEND: merchant saves profile and supply through UI and reloads persisted evidence',async({page,request})=>{
  const fixture=await prepare(request);await login(page,'e2e_merchant');await page.goto('/manage/task-data');
  await page.getByLabel('任务资料商品').selectOption(String(fixture.product.id));
  await page.getByLabel('核实品牌').fill('临时联调资料');await page.getByLabel('核实规格').fill('临时测试规格，非实物识别');
  await page.getByRole('button',{name:'保存并验证单位资料'}).click();await page.getByRole('button',{name:'确认保存',exact:true}).click();
  await expect(page.getByRole('status')).toHaveText('已保存并核对服务器持久化资料');
  await page.reload();await page.getByLabel('任务资料商品').selectOption(String(fixture.product.id));
  await expect(page.getByLabel('核实规格')).toHaveValue('临时测试规格，非实物识别');
  await page.getByRole('button',{name:'需求供给',exact:true}).click();
  await page.getByLabel('每销售单位供给量').fill('2');
  await page.getByRole('button',{name:'保存并验证完整集合',exact:true}).click();await page.getByRole('button',{name:'确认保存',exact:true}).click();
  await expect(page.getByRole('alert')).toHaveCount(0);await expect(page.getByRole('status')).toHaveText('已保存并核对服务器持久化资料');
  await page.reload();await page.getByRole('button',{name:'需求供给',exact:true}).click();
  await expect(page.getByLabel('每销售单位供给量')).toHaveValue('2');
});

test('REAL BACKEND: validated store route renders actual coordinates and unverified configuration degrades',async({page,request})=>{
  const fixture=await prepare(request);await login(page,fixture.username);await create(page,fixture);
  const map=await (await request.get('/api/store-map')).json();
  const location=map.products.find(p=>p.id===fixture.product.id);
  const shelf=map.layout.shelves.find(s=>s.id===location.map_shelf_id);
  expect(shelf).toBeTruthy();
  const {task}=await (await request.get('/api/shopping/tasks/current',{headers:{'X-User-Token':fixture.customer.token}})).json();
  const angle=(shelf.rotation||0)*Math.PI/180;
  const offsets=[[0,-shelf.depth/2-.6],[0,shelf.depth/2+.6],[-shelf.width/2-.6,0],[shelf.width/2+.6,0]];
  let config,start,expected;
  for(const [u,v] of offsets){
    const pickup={product_id:fixture.product.id,shelf_id:shelf.id,floor_id:shelf.floor_id,
      x:shelf.x+shelf.width/2+u*Math.cos(angle)-v*Math.sin(angle),z:shelf.z+shelf.depth/2+u*Math.sin(angle)+v*Math.cos(angle)};
    const candidate={layout_revision:map.revision,verified:true,verification_source:'临时几何测试配置，非实测门店',clearance_m:.2,grid_size_m:.25,
      fixture_rules:[],pickup_points:[pickup],connections:[]};
    const put=await configPut(request,'/api/admin/store-navigation',fixture.merchant.token,{navigation:candidate});
    if(!put.ok())continue;
    for(const [dx,dz] of [[1,0],[-1,0],[0,1],[0,-1]]){
      const origin={floor_id:pickup.floor_id,x:pickup.x+dx,z:pickup.z+dz};
      const response=await request.post(`/api/shopping/tasks/${task.id}/route`,{headers:{'X-User-Token':fixture.customer.token},data:{expected_layout_revision:map.revision,start:origin}});
      expect(response.ok()).toBe(true);const body=await response.json();
      if(body.route.status==='available'&&body.route.distance_m>0){config=candidate;start=origin;expected=body.route;break;}
    }
    if(expected)break;
  }
  expect(expected,'测试地图中必须存在经过后端几何校验的外侧取货点与起点').toBeTruthy();
  expect(expected.points[0]).toMatchObject(start);expect(expected.start_source).toBe('user');expect(expected.distance_unit).toBe('m');
  await page.getByRole('tab',{name:'方案比较',exact:true}).click();await page.getByRole('button',{name:'按已确认起点计算少走路方案'}).click();await expect(page.getByRole('alert')).toContainText('主动确认起点');
  await page.getByRole('tab',{name:'执行与取货',exact:true}).click();
  await page.getByLabel('起点楼层',{exact:true}).selectOption(start.floor_id);
  await page.getByLabel('起点 x',{exact:true}).fill(String(start.x));await page.getByLabel('起点 z',{exact:true}).fill(String(start.z));
  await page.getByRole('button',{name:'确认起点并请求路线'}).click();await expect(page.getByText('服务器提供可通行路径',{exact:false})).toBeVisible();
  await expect(page.locator('.plan-map canvas')).toBeVisible();await page.getByRole('button',{name:'向右旋转平面图'}).click();
  await page.getByRole('button',{name:'放大平面图'}).click();await expect(page.getByRole('alert')).toHaveCount(0);
  await page.screenshot({path:'../work/shopping-task-real-route.png',fullPage:true});
  await page.getByRole('tab',{name:'方案比较',exact:true}).click();await page.getByRole('button',{name:'按已确认起点计算少走路方案'}).click();
  await expect(page.getByText('未证明联合全局最优',{exact:false})).toBeVisible();await expect(page.locator('.plan-card').first()).toContainText('少走路方案');
  await page.getByRole('tab',{name:'执行与取货',exact:true}).click();
  const unverified=await configPut(request,'/api/admin/store-navigation',fixture.merchant.token,{navigation:{...config,verified:false}});
  expect(unverified.ok()).toBe(true);
  await page.getByRole('button',{name:'确认起点并请求路线'}).click();await expect(page.getByText('路线不可用，使用货架清单',{exact:false})).toBeVisible();
  await page.getByRole('tab',{name:'方案比较',exact:true}).click();await page.getByRole('button',{name:'按已确认起点计算少走路方案'}).click();
  await expect(page.locator('.plan-card').first()).toContainText('求解尚未确定');await expect(page.locator('.plan-card').first().getByRole('button',{name:'接受此方案（不会自动入车）'})).toBeDisabled();
});
