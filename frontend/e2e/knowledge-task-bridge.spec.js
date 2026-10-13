import {test,expect} from '@playwright/test';import {randomUUID} from 'node:crypto';
test('REAL API knowledge bridge: unknown unit blocks; explicit verified quantity confirms with frozen evidence',async({page,request})=>{
 const suffix=randomUUID().replaceAll('-','').slice(0,10),username='bridge_'+suffix,key='bridge_'+suffix;
 const merchant=await (await request.post('/api/auth/login',{data:{identifier:'e2e_merchant',password:'e2e-password-123'}})).json(),headers={'X-User-Token':merchant.token};
 const account=await request.post('/api/auth/register',{data:{username,nickname:'知识桥接测试',password:'e2e-password-123'}});expect(account.ok()).toBeTruthy();
 const docs=await (await request.get('/api/admin/knowledge',{headers})).json();
 const current=await (await request.get('/api/admin/knowledge/scenarios',{headers})).json();
 const scenario={id:key,title:'桥接测试场景',triggers:[key],document_ids:(docs.documents||[]).slice(0,1).map(d=>d.id),active:true,ingredients:[{key,title:'测试食材',aliases:['苹果'],role:'required',groups:[]}]};
 const saved=await request.put('/api/admin/knowledge/scenarios',{headers,data:{expected_configuration_revision:current.configuration_revision,scenarios:[...current.scenarios,scenario]}});expect(saved.ok()).toBeTruthy();
 await page.goto('/login');await page.getByLabel('账号或手机号').fill(username);await page.getByLabel('密码',{exact:true}).fill('e2e-password-123');await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page).toHaveURL('/shop/home');
 await page.goto('/shop/guide');await page.getByLabel('输入问题').fill(key+'预算30元，家里有盐');await page.getByRole('button',{name:'转为采购需求'}).click();await expect(page).toHaveURL(/task-draft\?id=/);await expect(page.getByRole('button',{name:'确认创建采购任务'})).toBeDisabled();await expect(page.getByText('单位未知，暂不能确认；请商家维护供给规则，或使用商品目录。')).toBeVisible();
 const products=await (await request.get('/api/products')).json(),product=products.products.find(p=>p.recognition_label==='apple');const rules=await (await request.get('/api/admin/shopping/supply-rules',{headers})).json();
 const supply=await request.put('/api/admin/shopping/supply-rules',{headers,data:{expected_configuration_revision:rules.configuration_revision,rules:[...rules.rules,{product_id:product.id,requirement_key:key,title:'测试食材',unit_code:'piece',units_supplied:1,verified:true,verification_source:'临时API测试单位，不代表实物核实'}]}});expect(supply.ok()).toBeTruthy();
 await page.goto('/shop/guide');await page.getByLabel('输入问题').fill(key+'预算30元');await page.getByRole('button',{name:'转为采购需求'}).click();await expect(page.getByLabel('数量',{exact:true})).toHaveValue('');await page.getByLabel('已核实需求单位').selectOption(JSON.stringify([key,'piece']));await page.getByLabel('数量',{exact:true}).fill('2');await page.getByLabel('我已逐项核对数量与需求单位，确认创建采购任务').check();
 const submitted=[];let failOnce=true;
 await page.route('**/api/shopping/task-drafts/*/confirm',async route=>{
   submitted.push(route.request().postDataJSON());
   if(failOnce){failOnce=false;await route.fulfill({status:429,contentType:'application/json',body:JSON.stringify({error:'暂时限流',error_code:'RATE_LIMITED'})});}
   else await route.continue();
 });
 await page.getByRole('button',{name:'确认创建采购任务'}).click();
 await expect(page.getByText('已保存待提交请求；重试将使用同一确认内容。')).toBeVisible();
 await page.reload();
 await expect(page.getByLabel('数量',{exact:true})).toHaveValue('2');
 await page.getByRole('button',{name:'重试原确认'}).click();
 await expect(page).toHaveURL(/\/shop\/task\?taskId=\d+/);
 expect(submitted).toHaveLength(2);expect(submitted[1]).toEqual(submitted[0]);
 await expect(page.getByRole('heading',{name:'采购知识来源快照'})).toBeVisible();await page.reload();await expect(page.getByRole('heading',{name:'采购知识来源快照'})).toBeVisible();
});
