import { test,expect } from '@playwright/test';
import { mkdirSync,writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
test('REAL BACKEND: task API reports its actual availability without a mock fallback',async({page},testInfo)=>{
  await page.goto('/login');await page.getByLabel('账号或手机号').fill('e2e_user');await page.getByLabel('密码',{exact:true}).fill('e2e-password-123');await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page).toHaveURL('/shop/home');
  const requested=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/shopping/tasks/current');await page.goto('/shop/task');const response=await requested,body=await response.json();
  const evidenceDirectory=fileURLToPath(new URL('../../docs/innovation/',import.meta.url));mkdirSync(evidenceDirectory,{recursive:true});
  writeFileSync(evidenceDirectory+'/shopping-task-real-api-evidence.json',JSON.stringify({captured_at:new Date().toISOString(),source:'真实 FastAPI 临时 SQLite，未使用任务 Mock',backend_base:'09f001a8fb2a9b816d91158e9b4eab46e4042d3e',request:{method:'GET',path:'/api/shopping/tasks/current'},status:response.status(),response:body,taskEndToEndVerified:false},null,2)+'\n');
  await testInfo.attach('real-task-api-availability.json',{body:JSON.stringify({source:'真实 FastAPI 临时数据库，未拦截任务接口',request:'GET /api/shopping/tasks/current',status:response.status(),response:body,taskEndToEndVerified:false},null,2),contentType:'application/json'});
  if(response.status()===404){await expect(page.getByRole('alert')).toContainText('未联调');await expect(page.getByRole('button',{name:'用户确认创建任务'})).toBeDisabled();await expect(page.getByRole('link',{name:'手动浏览商品'})).toBeVisible();}
  else {expect(response.ok()).toBe(true);expect(body.api_version).toBe('1.0.0');}
});
