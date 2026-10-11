import { test,expect } from '@playwright/test';
test('REAL BACKEND: food RAG supports recipes and catalog manual purchase without a demo module',async({page})=>{
  await page.goto('/login');await page.getByLabel('账号或手机号').fill('e2e_user');await page.getByLabel('密码',{exact:true}).fill('e2e-password-123');await page.getByRole('button',{name:'登录',exact:true}).click();await expect(page).toHaveURL('/shop/home');
  await expect(page.locator('nav').getByRole('link',{name:'任务竞赛演示',exact:true})).toHaveCount(0);
  await page.goto('/shop/guide');await page.getByRole('button',{name:'番茄炒蛋买什么',exact:true}).click();await page.getByRole('button',{name:'生成建议 →',exact:true}).click();
  await expect(page.getByRole('cell',{name:'番茄',exact:true})).toBeVisible();await expect(page.getByRole('cell',{name:'鸡蛋',exact:true})).toBeVisible();
  await page.getByText(/查看检索依据/).click();await expect(page.getByRole('heading',{name:'番茄炒蛋食材清单',exact:true})).toBeVisible();
  await page.goto('/shop/catalog');await page.getByLabel('搜索商品').fill('番茄');const card=page.locator('.product-card').filter({has:page.getByRole('heading',{name:'番茄',exact:true})});await expect(card).toBeVisible();await card.getByRole('button',{name:'加购',exact:true}).click();
  await page.goto('/shop/cart');await expect(page.locator('.cart-item').filter({hasText:'番茄'})).toBeVisible();
});
