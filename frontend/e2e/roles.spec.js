import { test, expect } from "@playwright/test";
import { fileURLToPath } from 'node:url';
import { pagesFor, homeFor } from "../src/navigation.js";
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
      await expect(page.locator(".error-message")).toHaveCount(0);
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
test("customer catalog → cart → checkout → payment → points, plus order ownership", async ({
  page,
}) => {
  await login(page, "user");
  await page.goto("/shop/catalog");
  await expect(page.locator(".product-card").first()).toBeVisible();
  await page
    .locator(".product-card")
    .first()
    .getByRole("button", { name: "加购", exact: true })
    .click();
  await expect(page.getByRole("status")).toHaveText("已加入购物车");
  await page.getByRole("link", { name: "前往购物车" }).click();
  await expect(page.locator("tbody tr").first()).toContainText("移除");
  page.on("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "确认结算" }).click();
  await expect(page).toHaveURL(/\/shop\/orders\/[^/]+$/);
  const orderURL = page.url();
  await expect(page.getByRole("heading", { name: "等待支付" })).toBeVisible();
  await page.getByRole("button", { name: "模拟支付", exact: true }).click();
  await expect(page.getByRole("heading", { name: "支付已完成" })).toBeVisible();
  await page.screenshot({ path: "../work/vue-payment.png", fullPage: true });
  await page.getByRole("link", { name: "前往积分商城" }).click();
  await expect(page.locator("h1")).toHaveText("积分与兑换");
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
  page.once("dialog", (dialog) => dialog.dismiss());
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await expect(page.locator(".prose")).toContainText("已取消");
  await expect(page.locator("tbody")).toContainText("移除");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "发送", exact: true }).click();
  await expect(page.locator("tbody")).toContainText("购物车还是空的");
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
