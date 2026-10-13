import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';

test('REAL API saved draft restores in a fresh client; CAS, archive, history and cleanup remain authoritative',async({page,request,browser})=>{
 const key='recovery_'+randomUUID().replaceAll('-','').slice(0,12),password='e2e-password-123';
 const account=await (await request.post('/api/auth/register',{data:{username:key,nickname:'恢复测试',password}})).json();
 const staff=await (await request.post('/api/auth/login',{data:{identifier:'e2e_merchant',password}})).json();
 const headers={'X-User-Token':staff.token},userHeaders={'X-User-Token':account.token};
 const products=await (await request.get('/api/products')).json(),product=products.products.find(p=>p.recognition_label==='apple');
 const cfg=await (await request.get('/api/admin/knowledge/scenarios',{headers})).json();
 expect((await request.put('/api/admin/knowledge/scenarios',{headers,data:{expected_configuration_revision:cfg.configuration_revision,scenarios:[...cfg.scenarios,{id:key,title:'恢复场景',triggers:[key],document_ids:[],active:true,ingredients:[{key,title:'苹果',aliases:['苹果'],role:'required',groups:[]}]}]}})).ok()).toBeTruthy();
 const rules=await (await request.get('/api/admin/shopping/supply-rules',{headers})).json();
 expect((await request.put('/api/admin/shopping/supply-rules',{headers,data:{expected_configuration_revision:rules.configuration_revision,rules:[...rules.rules,{product_id:product.id,requirement_key:key,title:'苹果',unit_code:'piece',units_supplied:1,verified:true,verification_source:'测试配置，不代表实物验收'}]}})).ok()).toBeTruthy();
 const draft=await (await request.post('/api/shopping/task-drafts',{headers:userHeaders,data:{purpose:key}})).json();
 const id=draft.proposal.id;
 await page.goto('/login');await page.getByLabel('账号或手机号').fill(key);await page.getByLabel('密码',{exact:true}).fill(password);await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page).toHaveURL('/shop/home');
 await page.goto('/shop/task-draft');await expect(page.getByRole('heading',{name:key,exact:true})).toBeVisible();
 await page.getByLabel('已核实需求单位').selectOption(JSON.stringify([key,'piece']));await page.getByLabel('数量',{exact:true}).fill('3');await page.getByLabel('草稿预算').fill('42.50');
 await page.getByLabel('我已逐项核对数量与需求单位，确认创建采购任务').check();
 await page.getByRole('button',{name:'保存输入到服务器'}).click();await expect(page.getByRole('status')).toContainText('输入已保存到服务器');
 await expect(page.getByLabel('我已逐项核对数量与需求单位，确认创建采购任务')).not.toBeChecked();
 const fresh=await browser.newContext(),second=await fresh.newPage();
 try{
  await second.goto('http://127.0.0.1:15173/login');await second.getByLabel('账号或手机号').fill(key);await second.getByLabel('密码',{exact:true}).fill(password);await second.getByRole('button',{name:'登录',exact:true}).click();await expect(second).toHaveURL('http://127.0.0.1:15173/shop/home');
  await second.goto('http://127.0.0.1:15173/shop/task-draft');await expect(second.getByLabel('数量',{exact:true})).toHaveValue('3');await expect(second.getByLabel('草稿预算')).toHaveValue('42.50');
  await expect(second.getByRole('button',{name:'确认创建采购任务'})).toBeDisabled();
  const saved=await (await request.get('/api/shopping/task-drafts/'+id,{headers:userHeaders})).json();expect(saved.proposal.input.rows[0].quantity).toBe(3);
  const stale=await request.patch('/api/shopping/task-drafts/'+id+'/input',{headers:userHeaders,data:{expected_revision:1,input:saved.proposal.input}});expect(stale.status()).toBe(409);expect((await stale.json()).error_code).toBe('STALE_DRAFT');
  expect((await (await request.get('/api/shopping/tasks/current',{headers:userHeaders})).json()).task).toBeNull();
  await second.getByRole('button',{name:'归档草稿'}).click();await second.getByRole('button',{name:'确认继续'}).click();await expect(second.getByRole('button',{name:'永久清理未确认草稿'})).toBeVisible();
  await second.getByLabel('草稿历史筛选').selectOption('archived');await expect(second.getByText('服务器有保存输入')).toBeVisible();
  await second.getByRole('button',{name:'永久清理未确认草稿'}).click();await second.getByRole('button',{name:'确认继续'}).click();await expect(second.getByText('暂无未确认草稿', {exact:false})).toBeVisible();
  expect((await request.get('/api/shopping/task-drafts/'+id,{headers:userHeaders})).status()).toBe(404);
 }finally{
  await fresh.close();
  const latestRules=await (await request.get('/api/admin/shopping/supply-rules',{headers})).json();
  expect((await request.put('/api/admin/shopping/supply-rules',{headers,data:{expected_configuration_revision:latestRules.configuration_revision,rules:latestRules.rules.filter(r=>r.requirement_key!==key)}})).ok()).toBeTruthy();
  const latestCfg=await (await request.get('/api/admin/knowledge/scenarios',{headers})).json();
  expect((await request.put('/api/admin/knowledge/scenarios',{headers,data:{expected_configuration_revision:latestCfg.configuration_revision,scenarios:latestCfg.scenarios.filter(s=>s.id!==key)}})).ok()).toBeTruthy();
 }
});
