import { test, expect } from "@playwright/test";
import { fileURLToPath } from 'node:url';
import { readFileSync } from 'node:fs';
import { pagesFor, homeFor } from "../src/app/navigation.js";
async function login(page, role) {
  await page.goto("/login");
  await page.getByLabel("账号或手机号").fill("e2e_" + role);
  await page.getByLabel("密码", { exact: true }).fill("e2e-password-123");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(homeFor(role));
}
for (const role of ["user", "merchant", "admin"])
  test(`${role}: every role menu loads and survives refresh`, async ({
    page,
  }) => {
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await login(page, role);
    await expect(page.locator(".metrics strong").first()).not.toHaveText(
      "加载中…",
    );
    await page.screenshot({
      path: `../work/vue-${role}-home.png`,
      fullPage: true,
    });
    const expected = pagesFor(role);
    await expect(page.locator("nav a")).toHaveCount(expected.length);
    for (const entry of expected) {
      await page
        .locator("nav")
        .getByRole("link", { name: entry.title, exact: true })
        .click();
      await expect(page.locator("h1")).toHaveText(entry.title);
      await expect(
        page.getByText(/^(正在加载|加载中|正在读取|加载订单)/),
      ).toHaveCount(0);
      if (["TaskAssistant","TaskDemo","TaskManage"].includes(entry.view) && await page.locator('.error-message').count()) {
        // The task backend is a separately delivered dependency. Only its
        // explicit unavailable state is accepted here, never arbitrary errors.
        await expect(page.locator('.error-message')).toContainText('未联调');
      } else await expect(page.locator(".error-message")).toHaveCount(0);
    }
    if (role !== "user") {
      await page.goto("/manage/device");
      await expect(page.getByAltText("智能购物车设备示意图")).toBeVisible();
    }
    await page.goto(
      role === "user"
        ? "/system/users"
        : role === "merchant"
          ? "/system/users"
          : "/system/users",
    );
    await expect(page).toHaveURL(
      role === "admin" ? "/system/users" : homeFor(role),
    );
    await page.reload();
    await expect(page.locator("h1")).toBeVisible();
    expect(errors).toEqual([]);
  });

test("shopping cart shows USB preview only for the account holding the device", async ({ page }) => {
  await login(page, "user");
  let binding = "mine";
  await page.route("**/api/state", (route) => route.fulfill({ json: {
    device: { connected: true, port: "COM5", cart_binding: binding },
    camera: { available: true, stale: false, sequence: 7 },
    video: { available: false, connected: false, stage: "disconnected" },
    cart: { items: [], item_count: 0, total_cents: 0 },
  } }));
  await page.route("**/api/camera/frame*", (route) => route.fulfill({
    contentType: "image/webp",
    body: readFileSync(fileURLToPath(new URL("../public/images/products/product_1.webp", import.meta.url))),
  }));
  await page.goto("/shop/cart");
  const preview = page.getByAltText("购物车设备画面");
  await expect(preview).toBeVisible();
  await expect.poll(() => preview.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  binding = "busy";
  await page.reload();
  await expect(preview).toHaveCount(0);
  await expect(page.getByText("设备正在其他端使用")).toBeVisible();
});

test("device monitor switches from stale WiFi frame to live USB frame", async ({ page }) => {
  await login(page, "merchant");
  await page.route("**/api/admin/device", (route) => route.fulfill({ json: {
    terminal: { online: true }, video: { available: true, connected: false, stale: true, stage: "disconnected" },
    performance: {}, controls: { target_fps_values: [10, 11, 12] }, alerts: [],
  } }));
  await page.route("**/api/state", (route) => route.fulfill({ json: {
    device: { connected: true, cart_binding: "unbound" },
    server: { serial_reader: { enabled: true, active_port: "COM5" } },
    camera: { available: true, stale: false, sequence: 7 },
  } }));
  await page.route("**/api/camera/frame*", (route) => route.fulfill({
    contentType: "image/webp",
    body: readFileSync(fileURLToPath(new URL("../public/images/products/product_1.webp", import.meta.url))),
  }));
  await page.goto("/manage/device");
  const preview = page.getByAltText("设备实时画面");
  await expect(preview).toBeVisible();
  await expect(preview).toHaveAttribute("src", /\/api\/camera\/frame/);
  await expect.poll(() => preview.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
});
test("customer catalog → cart → checkout → payment → points, plus order ownership", async ({
  page,
}) => {
  await login(page, "user");
  await page.goto("/shop/catalog");
  await expect(page.locator(".product-card").first()).toBeVisible();
  await expect.poll(() => page.locator(".product-card img").first().evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page
    .locator(".product-card")
    .first()
    .getByRole("button", { name: "加购", exact: true })
    .click();
  await expect(page.getByRole("status")).toHaveText("已加入购物车");
  await page.getByRole("link", { name: "前往购物车" }).click();
  await expect(page.locator(".cart-item").first()).toContainText("移除");
  const left = await page.locator(".device-column").boundingBox();
  const middle = await page.locator(".cart-column").boundingBox();
  const right = await page.locator(".catalog-column").boundingBox();
  expect(left.x + left.width).toBeLessThan(middle.x);
  expect(middle.x + middle.width).toBeLessThan(right.x);
  await page.getByLabel("搜索可加购商品").fill("苹果");
  await page.getByRole("button", { name: "加购苹果", exact: true }).click();
  await expect(page.locator(".cart-item").filter({ hasText: "苹果" })).toContainText("2");
  await page.screenshot({ path: "../work/web-cart-three-columns.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("button", { name: "确认结算" }).click();
  await page.locator(".operation-page").getByRole("button", { name: "确认结算", exact: true }).click();
  await expect(page).toHaveURL(/\/shop\/orders\/[^/]+$/);
  const orderURL = page.url();
  await expect(page.getByRole("heading", { name: "等待支付" })).toBeVisible();
  await page.getByRole("button", { name: "模拟支付", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "确认支付", exact: true }).click();
  await expect(page.getByRole("heading", { name: "支付已完成" })).toBeVisible();
  await page.screenshot({ path: "../work/vue-payment.png", fullPage: true });
  await page.getByRole("link", { name: "前往积分商城" }).click();
  await expect(page.locator("h1")).toHaveText("积分与兑换");
  await expect.poll(() => page.locator(".reward-image").first().evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page.getByRole("button", { name: "退出", exact: true }).click();
  await expect(page).toHaveURL("/login");
  await page.goto(orderURL);
  await expect(page).toHaveURL(/\/login\?next=/);
});

test("map editing, layout templates and RAG comparison persist", async ({
  page,
}) => {
  const parentFile=fileURLToPath(new URL('../../README.md',import.meta.url)).replaceAll('\\','/');
  expect((await page.request.get('/@fs/'+parentFile)).status()).toBe(403);
  await login(page, "merchant");
  await page.goto("/manage/map");
  await expect(page.locator("canvas")).toBeVisible();
  await page.getByLabel("楼层名称", { exact: true }).fill("验收一楼");
  await page.getByRole("button", { name: "保存地图修改", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "地图已保存", exact: true }),
  ).toBeDisabled();
  await page.reload();
  await expect(page.getByLabel("楼层名称", { exact: true })).toHaveValue(
    "验收一楼",
  );
  await page.getByLabel("布局模板名称").fill("标准门店模板");
  await page.getByRole("button", { name: "保存为模板", exact: true }).click();
  await page.getByRole("button", { name: "保存地图修改", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "地图已保存", exact: true }),
  ).toBeDisabled();
  await page.reload();
  await expect(page.getByLabel("选择布局模板").locator("option")).toContainText(
    ["选择已保存的布局模板", "标准门店模板"],
  );
  await page.getByLabel("选择布局模板").selectOption({ label: "标准门店模板" });
  await page.getByRole("button", { name: "从模板创建楼层" }).click();
  await page.getByRole("button", { name: "保存地图修改", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "地图已保存", exact: true }),
  ).toBeDisabled();
  await page.screenshot({ path: "../work/vue-map.png", fullPage: true });
  await page.goto("/manage/rag");
  await page.getByLabel("输入问题").fill("早餐");
  await page.getByRole("button", { name: "生成建议" }).click();
  await expect(
    page.getByRole("heading", { name: "未使用知识库时的推荐" }),
  ).toBeVisible();
  await expect(page.locator(".toast.error")).toHaveCount(0);
});

test("merchant can place a product on a shelf and upload an optional picture", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/products");
  await page.getByRole("button", { name: "＋ 新增商品" }).click();
  const sku = `e2e-media-${Date.now()}`;
  await page.getByLabel("商品名称").fill("测试商品图");
  await page.getByLabel("SKU 编码").fill(sku);
  await page.getByLabel("识别标签").fill(sku);
  await page.getByLabel("价格（分）").fill("500");
  await page.getByLabel("地图货架").selectOption({ index: 1 });
  await page.locator('input[type="file"]').setInputFiles({
    name: "item.webp",
    mimeType: "image/webp",
    buffer: readFileSync(fileURLToPath(new URL("../public/images/products/product_1001.webp", import.meta.url))),
  });
  await page.getByRole("dialog").getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const row = page.locator("tbody tr").filter({ hasText: sku });
  await expect(row).toBeVisible();
  await row.locator("img").scrollIntoViewIfNeeded();
  await expect.poll(() => row.locator("img").evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page.goto("/manage/map");
  await page.getByPlaceholder("搜索商品，定位货架").fill("测试商品图");
  await expect(page.getByText("测试商品图").first()).toBeVisible();
  await page.getByRole("button", { name: /收银台/ }).first().click();
  await page.getByRole("button", { name: "保存地图修改", exact: true }).click();
  await page.reload();
  await page.getByLabel("地图视图").selectOption("2d");
  const checkout = page.locator("svg").getByRole("button", { name: /^收银台\d+$/ });
  await expect(checkout).toBeVisible();
  await expect(checkout.locator("text")).toHaveCount(0);
  await checkout.click();
  await expect(page.locator(".map-location")).toContainText("收银台");
});

test("shopping assistant asks before clearing a cart", async ({ page }) => {
  await login(page, "user");
  await page.goto("/shop/catalog");
  await page
    .locator(".product-card")
    .first()
    .getByRole("button", { name: "加购", exact: true })
    .click();
  await expect(page.getByRole("status")).toHaveText("已加入购物车");
  await page.goto("/shop/cart");
  await page.getByLabel("购物助手问题").fill("清空购物车");
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "取消", exact: true }).click();
  await expect(page.locator(".prose")).toContainText("已取消");
  await expect(page.locator(".cart-items")).toContainText("移除");
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "确认继续", exact: true }).click();
  await expect(page.locator(".cart-items")).toContainText("购物车还是空的");
});

test("simple actions use a compact dialog without navigation on desktop and mobile", async ({ page }) => {
  const nativeDialogs = [];
  page.on("dialog", async (dialog) => { nativeDialogs.push(dialog.type()); await dialog.dismiss(); });
  await login(page, "user");
  await page.goto("/shop/cart");
  await page.getByRole("button", { name: "加购苹果", exact: true }).click();
  await expect(page.locator(".cart-item").first()).toBeVisible();
  const clear = page.getByRole("button", { name: "清空购物车", exact: true });
  const modal = page.getByRole("dialog");
  await clear.click();
  await expect(modal.getByRole("heading")).toHaveText("清空购物车");
  await expect(page).toHaveURL(/\/shop\/cart$/);
  await expect(modal.getByRole("button", { name: "取消", exact: true })).toBeFocused();
  await expect(page.locator(".app-shell")).toBeVisible();
  await expect(page.locator(".operation-page")).toHaveCount(0);
  for (let i = 0; i < 5; i++) {
    await page.keyboard.press('Tab');
    expect(await modal.evaluate(el => el.contains(document.activeElement))).toBeTruthy();
  }
  await page.keyboard.press("Escape");
  await expect(modal).not.toBeVisible();
  await expect(page).toHaveURL(/\/shop\/cart$/);
  await expect(page.locator(".cart-item").first()).toBeVisible();
  await clear.click();
  await modal.getByRole("button", { name: "取消", exact: true }).click();
  await expect(page.locator(".cart-item").first()).toBeVisible();
  await expect(clear).toBeFocused();
  await page.setViewportSize({ width: 390, height: 844 });
  await clear.click();
  const bounds = await modal.boundingBox();
  expect(bounds.x).toBeGreaterThanOrEqual(0);
  expect(bounds.x + bounds.width).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "../work/cart-confirmation-mobile.png" });
  await modal.getByRole("button", { name: "确认清空", exact: true }).click();
  await expect(page.locator(".cart-items")).toContainText("购物车还是空的");
  expect(nativeDialogs).toEqual([]);
});

test("unsaved map navigation uses custom confirmation", async ({ page }) => {
  await login(page, "merchant");
  await page.goto("/manage/map");
  await page.getByLabel("楼层名称", { exact: true }).fill("尚未保存的楼层");
  await page.locator('nav a[href="/manage/home"]').click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByRole("heading")).toHaveText("离开地图编辑");
  await modal.getByRole("button", { name: "取消", exact: true }).click();
  await expect(page).toHaveURL(/\/manage\/map$/);
  await page.locator('nav a[href="/manage/home"]').click();
  await modal.getByRole("button", { name: "放弃修改并离开", exact: true }).click();
  await expect(page).toHaveURL(/\/manage\/home$/);
});

test("reloading an operation never executes it and required fields use project feedback", async ({ page }) => {
  await page.goto('/login');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('请填写此项');
  await expect(page.getByLabel('账号或手机号')).toBeFocused();
  await login(page, 'user');
  await page.goto('/shop/cart');
  await page.getByRole('button', { name: '加购苹果', exact: true }).click();
  await expect(page.locator('.cart-item').first()).toBeVisible();
  await page.getByRole('button', { name: '确认结算 →', exact: true }).click();
  await expect(page).toHaveURL(/operation=/);
  await page.reload();
  await expect(page.locator('.operation-page')).toContainText('操作已失效');
  await expect(page.locator('.operation-page').getByRole('button', { name: '确认结算', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: '返回原页面', exact: true }).click();
  await expect(page.locator('.cart-item').first()).toBeVisible();
});

test("business assistant renders findings as readable content", async ({
  page,
}) => {
  await login(page, "merchant");
  await page.goto("/manage/assistant");
  await page.getByLabel("输入问题").fill("今日经营概况");
  await page.getByRole("button", { name: "生成建议" }).click();
  await expect(
    page.getByRole("heading", { name: "经营情况", exact: true }),
  ).toBeVisible();
  await expect(page.locator("main")).not.toContainText('"response_type"');
});
test("merchant can edit a product and knowledge but has no account administration", async ({
  page,
}) => {
  await login(page, "merchant");
  await page.goto("/manage/products");
  await expect(page.locator("thead")).toContainText("图片");
  await expect.poll(() => page.locator("tbody .table-thumbnail").first().evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page
    .locator("tbody tr")
    .first()
    .getByRole("button", { name: "编辑", exact: true })
    .click();
  await page
    .getByLabel("商品描述", { exact: true })
    .fill("Vue 3 浏览器集成测试描述");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page
    .locator("tbody tr")
    .first()
    .getByRole("button", { name: "编辑", exact: true })
    .click();
  await expect(page.getByLabel("商品描述", { exact: true })).toHaveValue(
    "Vue 3 浏览器集成测试描述",
  );
  await page.getByRole("button", { name: "取消", exact: true }).click();
  await page.goto("/manage/knowledge");
  await page.getByRole("button", { name: "新增知识资料" }).click();
  await page.getByLabel("资料标题").fill("浏览器验收资料");
  await page.getByLabel("资料来源").fill("本地测试");
  await page.getByLabel("资料正文").fill("早餐可以选择苹果和香蕉。");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByLabel("搜索知识资料").fill("浏览器验收资料");
  await expect(page.locator("tbody")).toContainText("浏览器验收资料");
  await expect(page.locator("nav")).not.toContainText("账号与角色");
});
test("administrator creates merchant; new account gets merchant homepage", async ({
  page,
}) => {
  await login(page, "admin");
  await page.goto("/system/users");
  await page.getByRole("button", { name: "新增账号" }).click();
  await page.getByLabel("登录账号").fill("browser_new_merchant");
  await page.getByLabel("昵称", { exact: true }).fill("浏览器新商家");
  await page.getByLabel("初始密码").fill("browser-password-123");
  await page.getByLabel("账号角色").selectOption("merchant");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "退出", exact: true }).click();
  await page.getByLabel("账号或手机号").fill("browser_new_merchant");
  await page.getByLabel("密码", { exact: true }).fill("browser-password-123");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL("/manage/home");
});
test("mobile navigation and page search are usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "user");
  await page.getByRole("button", { name: "打开导航" }).click();
  await page
    .locator("nav")
    .getByRole("link", { name: "商品目录", exact: true })
    .click();
  await expect(page.locator("h1")).toHaveText("商品目录");
  await expect(page.locator(".scrim")).toHaveCount(0);
  await page.getByLabel("搜索功能页面").fill("订单");
  await page.locator(".search-results").getByRole("button").click();
  await expect(page).toHaveURL("/shop/orders");
  await page.screenshot({ path: "../work/vue-mobile.png", fullPage: true });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
});


test("shopping cart uses live WiFi status, keeps its stream open and falls back to USB", async ({ page }) => {
  await login(page, "user");
  let wifi = true, busy = false, streamRequests = 0;
  await page.route("**/api/state", route => route.fulfill({ json: {
    device: { connected: true, cart_binding: busy ? "busy" : "mine" },
    camera: { available: true, stale: false, sequence: 7 },
    // /state provides configuration, not receiver status.
    video: { transport: "wifi", stream: "/api/video/stream", fallback: "/api/camera/frame" },
    cart: { items: [], item_count: 0, total_cents: 0 },
  } }));
  await page.route("**/api/video/status", route => route.fulfill({ json: {
    connected: wifi, available: true, stale: !wifi, stage: wifi ? "streaming" : "disconnected", sequence: 42,
  } }));
  const body = readFileSync(fileURLToPath(new URL("../public/images/products/product_1.webp", import.meta.url)));
  await page.route("**/api/video/stream*", route => { streamRequests++; return route.fulfill({ contentType: "image/webp", body }); });
  await page.route("**/api/camera/frame*", route => route.fulfill({ contentType: "image/webp", body }));
  await page.goto("/shop/cart");
  const preview = page.getByAltText("购物车设备画面");
  await expect(preview).toHaveAttribute("src", /\/api\/video\/stream/);
  await expect.poll(() => preview.evaluate(img => img.naturalWidth)).toBeGreaterThan(0);
  await page.waitForResponse(response => response.url().endsWith("/api/state"));
  expect(streamRequests).toBe(1);
  wifi = false;
  await expect(preview).toHaveAttribute("src", /\/api\/camera\/frame/, { timeout: 10000 });
  busy = true;
  await expect(preview).toHaveCount(0, { timeout: 10000 });
  await expect(page.getByText("设备正在其他端使用")).toBeVisible();
});
