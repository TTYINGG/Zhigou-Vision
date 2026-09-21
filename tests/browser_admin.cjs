"use strict";

const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const BASE_URL = process.env.SMART_CART_URL || "http://127.0.0.1:5000";
const CHROME_EXECUTABLE = process.env.CHROME_EXECUTABLE || undefined;

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

async function main() {
  const launchOptions = { headless: true };
  if (CHROME_EXECUTABLE) launchOptions.executablePath = CHROME_EXECUTABLE;
  const browser = await chromium.launch(launchOptions);
  try {
    for (const viewport of [
      { width: 1440, height: 900 },
      { width: 390, height: 844 },
    ]) {
      const page = await browser.newPage({ viewport });
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      await page.goto(`${BASE_URL}/admin`, { waitUntil: "networkidle" });
      await page.waitForSelector(".metric-card");
      assert(await page.locator(".metric-card").count() === 6, `${viewport.width}: 概览指标数量不正确`);
      assert(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
        `${viewport.width}: 后台出现横向溢出`,
      );

      await page.locator('[data-module="analytics"]').click();
      await page.waitForSelector("#analytics-insights .insight-row");
      assert(await page.locator("#analytics-insights .insight-row").count() > 0, `${viewport.width}: 经营提示未渲染`);

      await page.locator('[data-module="users"]').click();
      await page.waitForSelector('[data-user-detail]');
      await page.locator('[data-user-detail]').first().click();
      await page.waitForSelector("#user-detail-dialog[open]");
      await page.locator("#user-detail-content").getByRole("heading", { name: "积分流水" }).waitFor();
      assert(await page.locator("#user-detail-content").innerText().then((text) => text.includes("积分流水")), `${viewport.width}: 用户资料详情缺少积分流水`);
      await page.locator('[data-close-user-dialog]').first().click();
      assert(!(await page.locator("#user-detail-dialog").evaluate((node) => node.open)), `${viewport.width}: 用户资料弹窗未关闭`);
      assert(errors.length === 0, `${viewport.width}: 页面脚本错误：${errors.join(" | ")}`);
      await page.close();
    }
    console.log(JSON.stringify({ status: "passed", viewports: ["1440x900", "390x844"] }));
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(`browser_admin.cjs failed: ${error.stack || error.message}`);
  process.exitCode = 1;
});
