import {test,expect} from '@playwright/test';
import {createRequire} from 'node:module';
import {randomUUID} from 'node:crypto';
const require=createRequire(import.meta.url);

for(const actual of [4,1])test(`REAL API native page logic ↔ Web: quantity ${actual}, reconcile, order and demo payment`,async({page,request})=>{
 const name='soft_'+randomUUID().replaceAll('-','').slice(0,12),password='e2e-password-123';
 const account=await (await request.post('/api/auth/register',{data:{username:name,nickname:'纯软件联通',password}})).json();
 const merchant=await (await request.post('/api/auth/login',{data:{identifier:'e2e_merchant',password}})).json();
 const catalog=await (await request.get('/api/products')).json(),product=catalog.products.find(p=>p.name==='苹果');
 const staff={'X-User-Token':merchant.token},headers={'X-User-Token':account.token};
 const cfg=await (await request.get('/api/admin/shopping/supply-rules',{headers:staff})).json();
 expect((await request.put('/api/admin/shopping/supply-rules',{headers:staff,data:{expected_configuration_revision:cfg.configuration_revision,rules:[{product_id:product.id,requirement_key:name,title:'测试水果需求',unit_code:'piece',units_supplied:1,verified:true,verification_source:'隔离软件测试定义，非实物核实'}]}})).ok()).toBeTruthy();
 // Execute the native page's handlers against real API transport. This is not WeChat rendering or a physical-phone test.
 const api=require('../../wxapp/utils/api.js'),original={...api},stored=new Map(),calls=[];let definition,navigation='';
 global.wx={getStorageSync:k=>stored.get(k),setStorageSync:(k,v)=>stored.set(k,v),removeStorageSync:k=>stored.delete(k),navigateTo:o=>navigation=o.url,showModal:o=>o.success({confirm:true}),showToast(){},stopPullDownRefresh(){}};
 global.Page=p=>definition=p;
 Object.assign(api,{getSessionContext:()=>name,isSessionCurrent:c=>c===name,subscribeSession:()=>()=>{},getBaseUrl:()=> 'http://127.0.0.1:18000',getAuthToken:()=>account.token,
  request:async(path,options={})=>{calls.push(path);const response=await request.fetch(path,{method:options.method||'GET',headers,data:options.data});const body=await response.json();if(!response.ok())throw Object.assign(new Error(body.error),{statusCode:response.status(),status:response.status(),code:body.error_code});return body;}});
 delete require.cache[require.resolve('../../wxapp/pages/task-assistant/index.js')];require('../../wxapp/pages/task-assistant/index.js');
 const native={...definition,data:structuredClone(definition.data),setData(patch){for(const [path,value] of Object.entries(patch)){const parts=path.replace(/\[(\d+)\]/g,'.$1').split('.');let object=this.data;for(const key of parts.slice(0,-1))object=object[key]??(object[key]={});object[parts.at(-1)]=value;}}};
 try{
  native.onLoad({});await native.onShow();expect(native.data.error).toBe('');
  native.setData({draft:{purpose:'按目标采购水果',budget:'20',requirements:[{key:name,title:'测试水果需求',unit_code:'piece',required_quantity:3,mandatory:true,accepted_product_ids:[product.id],preferred_product_ids:[],locked_product_id:null}],excluded_product_ids:[]}});
  await native.save();expect(native.data.task.id).toBeTruthy();
  native.edit();native.data.draft.budget='30';native.data.draft.requirements[0].required_quantity=4;await native.save();
  expect(native.data.task.budget_cents).toBe(3000);expect(native.data.task.requirements[0].required_quantity).toBe(4);
  await native.plan({currentTarget:{dataset:{objective:'save_money'}}});expect(native.data.error).toBe('');
  await native.controller.accept(native.controller.state.plans[0]);
  await native.beginRound();expect(native.data.round.mode).toBe('manual');
  native.manualProduct({detail:{value:native.data.products.findIndex(p=>p.id===product.id)}});native.data.manual.quantity=actual;await native.manualConfirm();
  expect(native.data.cart.items[0].quantity).toBe(actual);await native.closeRound();
  await page.goto('/login');await page.getByLabel('账号或手机号').fill(name);await page.getByLabel('密码',{exact:true}).fill(password);await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page).toHaveURL('/shop/home');
  await page.goto('/shop/task');await page.getByRole('tab',{name:'差异与结算',exact:true}).click();await expect(page.getByText(`测试水果需求：要求 4，覆盖 ${actual}，缺少 ${4-actual}。`)).toBeVisible();
  await native.checkout();expect(navigation).toContain('/pages/payment/index?orderNumber=');
  const task=(await (await request.get('/api/shopping/tasks/current',{headers})).json()).task;
  await page.goto('/shop/orders/'+task.order.order_number+'?taskId='+task.id);await page.getByRole('button',{name:'模拟支付',exact:true}).click();await page.getByRole('button',{name:'确认支付',exact:true}).click();await expect(page.getByRole('heading',{name:'支付已完成'})).toBeVisible();
  await native.reload();expect(native.data.task.status).toBe(actual===4?'completed':'partial');expect(native.data.task.requirements[0].paid_allocated_quantity).toBe(actual);
  expect(calls.some(p=>/camera|video|cart\/device|scan-event|snapshot/.test(p))).toBe(false);
 }finally{native.onUnload();Object.assign(api,original);delete global.Page;delete global.wx;}
});
