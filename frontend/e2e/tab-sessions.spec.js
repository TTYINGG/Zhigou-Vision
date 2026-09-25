import { test, expect } from "@playwright/test";

const homes = { user: "/shop/home", merchant: "/manage/home", admin: "/system/home" };
async function login(page, role) {
  await page.goto("/login");
  await page.getByLabel("账号或手机号").fill(`e2e_${role}`);
  await page.getByLabel("密码", { exact: true }).fill("e2e-password-123");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(homes[role]);
}

test("three ordinary tabs keep roles across refresh and isolate logout", async ({ context }) => {
  const tabs = {};
  for (const role of Object.keys(homes)) {
    tabs[role] = await context.newPage();
    await login(tabs[role], role);
  }
  for (const [role, page] of Object.entries(tabs)) {
    await page.reload();
    await expect(page).toHaveURL(homes[role]);
    await expect(page.locator(".session-identity")).toContainText(`e2e_${role}`);
  }
  await tabs.user.goto("/system/users");
  await expect(tabs.user).toHaveURL(homes.user);
  await tabs.merchant.getByRole("button", { name: "退出", exact: true }).click();
  await expect(tabs.merchant).toHaveURL("/login");
  for (const role of ["user", "admin"]) {
    await tabs[role].reload();
    await expect(tabs[role]).toHaveURL(homes[role]);
  }
  await login(tabs.merchant, "merchant");
  const cookies = (await context.cookies()).filter(c => c.name.startsWith("smartcart_tab_"));
  expect(cookies).toHaveLength(3);
  expect(cookies.every(c => c.httpOnly && c.sameSite === "Strict")).toBe(true);
  expect(await tabs.admin.evaluate(() => document.cookie)).not.toContain("smartcart_tab_");
});

test("a tab opened with an opener does not inherit the original login", async ({ page }) => {
  await login(page, "admin");
  const opened = page.waitForEvent("popup");
  await page.evaluate(() => window.open("/login", "_blank"));
  const child = await opened;
  await expect(child.getByRole("button", { name: "登录", exact: true })).toBeVisible();
  await login(child, "user");
  await page.reload();
  await expect(page).toHaveURL(homes.admin);
  await child.reload();
  await expect(child).toHaveURL(homes.user);
});
