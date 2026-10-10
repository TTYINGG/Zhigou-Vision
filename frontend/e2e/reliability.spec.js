import { test, expect } from "@playwright/test";

async function login(page, role) {
  await page.goto("/login");
  await page.getByLabel("账号或手机号").fill(`e2e_${role}`);
  await page.getByLabel("密码", { exact: true }).fill("e2e-password-123");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(role === "user" ? "/shop/home" : "/manage/home");
}

test("checkout works when LAN HTTP has no randomUUID", async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(crypto, "randomUUID", { value: undefined }));
  await login(page, "user");
  await page.goto("/shop/cart");
  await page.getByRole("button", { name: "加购苹果", exact: true }).click();
  await expect(page.locator(".cart-item")).not.toHaveCount(0);
  await page.getByRole("button", { name: "确认结算 →", exact: true }).click();
  await page.locator(".operation-page").getByRole("button", { name: "确认结算", exact: true }).click();
  await expect(page).toHaveURL(/\/shop\/orders\/[^/]+$/);
});

test("slow map save locks edits and persists exactly the submitted draft", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/map");
  const name = page.getByLabel("楼层名称", { exact: true });
  await name.fill("慢保存回归楼层");
  let release, submitted;
  const held = new Promise(resolve => { release = resolve; });
  await page.route("**/api/admin/store-layout", async route => {
    submitted = route.request().postDataJSON();
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  });
  await page.getByRole("button", { name: "保存地图修改", exact: true }).click();
  try {
    await expect.poll(() => Boolean(submitted)).toBe(true);
    await expect(name).toBeDisabled();
    await expect(page.getByRole("button", { name: "新增楼层", exact: true })).toBeDisabled();
    await expect(page.getByRole("button", { name: "重新载入", exact: true })).toBeDisabled();
  } finally { release(); }
  await expect(page.getByRole("button", { name: "地图已保存", exact: true })).toBeDisabled();
  await expect(name).toHaveValue(submitted.layout.floors[0].name);
  await page.reload();
  await expect(name).toHaveValue("慢保存回归楼层");
});

test("failed map save retains editable draft", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/map");
  const name = page.getByLabel("楼层名称", { exact: true });
  await name.fill("保存失败仍保留的草稿");
  await page.route("**/api/admin/store-layout", route => route.fulfill({
    status: 409, contentType: "application/json",
    body: JSON.stringify({ error: "布局已被其他人修改，请重新载入", error_code: "LAYOUT_CONFLICT" }),
  }));
  await page.getByRole("button", { name: "保存地图修改", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("布局已被其他人修改");
  await expect(name).toBeEnabled();
  await expect(name).toHaveValue("保存失败仍保留的草稿");
  await expect(page.getByRole("button", { name: "保存地图修改", exact: true })).toBeEnabled();
});

test("HTML from a proxy is shown as a load failure", async ({ page }) => {
  await login(page, "user");
  await page.route("**/api/orders*", route => route.fulfill({
    status: 200, contentType: "text/html", body: "<!DOCTYPE html><html>proxy fallback</html>",
  }));
  await page.goto("/shop/orders");
  await expect(page.locator(".error-message")).toBeVisible();
});

test("management draft close can be cancelled without losing edits", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/products");
  await page.locator("tbody tr").first().getByRole("button", { name: "编辑", exact: true }).click();
  const description = page.getByLabel("商品描述", { exact: true });
  await description.fill("需要保留的商品编辑草稿");
  await page.getByRole("dialog", { name: "编辑商品", exact: true }).getByRole("button", { name: "取消", exact: true }).click();
  await expect(page.locator(".confirmation-dialog")).toBeVisible();
  await page.locator(".confirmation-dialog").getByRole("button", { name: "取消", exact: true }).click();
  await expect(description).toHaveValue("需要保留的商品编辑草稿");
});

test("logout can leave a map page with an unsaved draft", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/map");
  await page.getByLabel("楼层名称", { exact: true }).fill("退出时应清除的地图草稿");
  await page.getByRole("button", { name: "退出", exact: true }).click();
  await expect(page).toHaveURL("/login");
  await expect(page.getByLabel("楼层名称", { exact: true })).toHaveCount(0);
});

test("expired session leaves an unsaved management form", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/products");
  await page.locator("tbody tr").first().getByRole("button", { name: "编辑", exact: true }).click();
  await page.getByLabel("商品描述", { exact: true }).fill("失效会话应清除的商品草稿");
  await page.route("**/api/admin/products/*", route => route.fulfill({
    status: 401, contentType: "application/json",
    body: JSON.stringify({ error: "请重新登录", error_code: "AUTH_REQUIRED" }),
  }));
  await page.getByRole("dialog", { name: "编辑商品", exact: true }).getByRole("button", { name: "保存", exact: true }).click();
  await expect(page).toHaveURL(/\/login\?next=/);
  await expect(page.getByLabel("商品描述", { exact: true })).toHaveCount(0);
});

test("map can add floors without randomUUID", async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(crypto, "randomUUID", { value: undefined }));
  await login(page, "merchant");
  await page.goto("/manage/map");
  await expect(page.getByLabel("楼层名称", { exact: true })).toBeVisible();
  const previous = await page.getByLabel("选择楼层", { exact: true }).locator("option").count();
  await page.getByRole("button", { name: "新增楼层", exact: true }).click();
  await expect(page.getByLabel("选择楼层", { exact: true }).locator("option")).toHaveCount(previous + 1);
});

test("old account 401 cannot log out a newly logged-in role", async ({ page }) => {
  await login(page, "user");
  let release, captured = false;
  const held = new Promise(resolve => { release = resolve; });
  await page.route("**/api/state", async route => {
    captured = true;
    await held;
    await route.fulfill({ status: 401, contentType: "application/json",
      body: JSON.stringify({ error: "登录已过期", error_code: "AUTH_REQUIRED" }) });
  });
  await page.getByRole("link", { name: "我的购物车", exact: true }).click();
  await expect.poll(() => captured).toBe(true);
  try {
    await page.getByRole("button", { name: "退出", exact: true }).click();
    await expect(page).toHaveURL("/login");
    await page.getByLabel("账号或手机号").fill("e2e_merchant");
    await page.getByLabel("密码", { exact: true }).fill("e2e-password-123");
    await page.getByRole("button", { name: "登录", exact: true }).click();
    await expect(page).toHaveURL("/manage/home");
    const response = page.waitForResponse(response => response.url().endsWith("/api/state") && response.status() === 401);
    release();
    await (await response).finished();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await expect(page).toHaveURL("/manage/home");
    await expect(page.locator(".session-identity")).toContainText("e2e_merchant");
  } finally { release(); }
});

test("customer can browse and search beyond the first ten orders", async ({ page }) => {
  await login(page, "user");
  const created = await page.evaluate(async () => {
    const { api, post } = await import("/src/shared/api.js");
    const apple = (await api("/products")).products.find(product => product.recognition_label === "apple");
    const numbers = [];
    for (let index = 0; index < 12; index++) {
      await post(`/cart/items/${apple.id}/add`);
      numbers.push((await post("/checkout", { checkout_token: crypto.randomUUID() })).order.order_number);
    }
    return numbers;
  });
  await page.getByRole("link", { name: "我的订单", exact: true }).click();
  await expect(page.locator("tbody tr")).toHaveCount(10);
  await page.getByRole("button", { name: "下一页", exact: true }).click();
  await expect(page.locator("tbody")).toContainText(created[0]);
  await expect(page.getByRole("button", { name: "上一页", exact: true })).toBeEnabled();
  await page.getByLabel("搜索订单", { exact: true }).fill(created[0]);
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await expect(page.locator("tbody")).toContainText(created[0]);
});

test("map reload clears selection from the previous draft", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/map");
  await page.getByLabel("地图视图", { exact: true }).selectOption("2d");
  await page.locator(".map-canvas svg g").filter({ has: page.locator("rect") }).first().click();
  await expect(page.getByLabel("名称", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "重新载入", exact: true }).click();
  await expect(page.getByLabel("名称", { exact: true })).toHaveCount(0);
});
