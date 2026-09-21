"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const SMART_CART_URL = process.env.SMART_CART_URL || "http://127.0.0.1:5000";
const CHROME_EXECUTABLE = process.env.CHROME_EXECUTABLE || undefined;
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR ? path.resolve(process.env.SCREENSHOT_DIR) : null;
const VIEWPORTS = [
  { width: 1440, height: 900 },
  { width: 1024, height: 768 },
  { width: 390, height: 844 },
];

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

async function postJson(page, path, body) {
  const url = new URL(path, `${SMART_CART_URL}/`).toString();
  const result = await page.evaluate(
    async ({ requestUrl, requestBody }) => {
      const response = await fetch(requestUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
      });
      return { ok: response.ok, status: response.status, text: await response.text() };
    },
    { requestUrl: url, requestBody: body },
  );
  assert(result.ok, `POST ${path} failed with ${result.status}: ${result.text}`);
}

async function resetRuntime(page) {
  await postJson(page, "/api/cart/clear", {});
  await postJson(page, "/api/snapshot", { items: {} });
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForFunction(() => document.querySelectorAll("#product-simulator .product-row").length === 32);
}

async function verifyUnknownLabelVisibility(page) {
  try {
    await postJson(page, "/api/snapshot", { items: { person: 1 } });
    await page.reload({ waitUntil: "networkidle" });
    const statusMessage = page.locator("#status-message");
    await statusMessage.waitFor({ state: "visible" });
    await page.waitForFunction(
      () => {
        const status = document.querySelector("#status-message");
        return Boolean(status && status.offsetParent !== null && status.textContent.includes("person"));
      },
      undefined,
      { timeout: 4000 },
    );
    const statusText = await statusMessage.textContent();
    assert(
      statusText.includes("person"),
      `Unknown label was not visible in #status-message: ${JSON.stringify(statusText)}`,
    );
  } finally {
    await resetRuntime(page);
  }
}

async function verifyCameraSequenceSync(page) {
  const cameraFixture = fs.readFileSync(
    path.join(__dirname, "..", "static", "images", "smart-cart-device.png"),
  );
  let sequence = 1;
  const requestedSequences = [];

  const stateRoute = async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.camera = {
      available: true,
      sequence,
      received_at: "2026-07-27T12:00:00",
      byte_size: cameraFixture.length,
      error: null,
    };
    await route.fulfill({
      status: response.status(),
      headers: response.headers(),
      contentType: "application/json",
      body: JSON.stringify(payload),
    });
  };
  const frameRoute = (route) => {
    requestedSequences.push(
      new URL(route.request().url()).searchParams.get("sequence"),
    );
    return route.fulfill({
      status: 200,
      contentType: "image/png",
      body: cameraFixture,
    });
  };

  await page.route("**/api/state", stateRoute);
  await page.route("**/api/camera/frame?sequence=*", frameRoute);
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForFunction(() => document.querySelector("#camera-frame").src.startsWith("blob:"));
  const firstFrameUrl = await page.locator("#camera-frame").getAttribute("src");
  assert(requestedSequences.includes("1"), `Sequence 1 was not requested: ${JSON.stringify(requestedSequences)}`);

  sequence = 2;
  await page.waitForFunction(
    (previousUrl) => {
      const frame = document.querySelector("#camera-frame");
      return frame.src.startsWith("blob:") && frame.src !== previousUrl;
    },
    firstFrameUrl,
  );
  assert(requestedSequences.includes("2"), `Sequence 2 was not requested: ${JSON.stringify(requestedSequences)}`);
  const cameraStatus = await page.locator("#camera-status").textContent();
  assert(cameraStatus.includes("实时画面"), `Unexpected camera status: ${cameraStatus}`);

  await page.unroute("**/api/state", stateRoute);
  await page.unroute("**/api/camera/frame?sequence=*", frameRoute);
}

async function verifyLatestOnlyCameraFrame(page) {
  const cameraFixture = fs.readFileSync(
    path.join(__dirname, "..", "static", "images", "smart-cart-device.png"),
  );
  let stateRequestCount = 0;
  let cameraAvailable = true;
  const requestedSequences = [];
  const firstFrameStarted = deferred();
  const sequenceTwoPublished = deferred();
  const releaseFirstFrame = deferred();

  await page.addInitScript(() => {
    window.__cameraObjectUrls = [];
    window.__cameraRevokedObjectUrls = [];
    const createObjectUrl = URL.createObjectURL.bind(URL);
    const revokeObjectUrl = URL.revokeObjectURL.bind(URL);
    URL.createObjectURL = (blob) => {
      const objectUrl = createObjectUrl(blob);
      window.__cameraObjectUrls.push(objectUrl);
      return objectUrl;
    };
    URL.revokeObjectURL = (objectUrl) => {
      window.__cameraRevokedObjectUrls.push(objectUrl);
      return revokeObjectUrl(objectUrl);
    };
  });

  const stateRoute = async (route) => {
    stateRequestCount += 1;
    const response = await route.fetch();
    const payload = await response.json();
    const sequence = stateRequestCount === 1 ? 1 : 2;
    if (sequence === 2) sequenceTwoPublished.resolve();
    payload.camera = {
      available: cameraAvailable,
      sequence,
      received_at: "2026-07-27T12:00:00",
      byte_size: cameraFixture.length,
      error: null,
    };
    await route.fulfill({
      status: response.status(),
      headers: response.headers(),
      contentType: "application/json",
      body: JSON.stringify(payload),
    });
  };
  const frameRoute = async (route) => {
    const sequence = new URL(route.request().url()).searchParams.get("sequence");
    requestedSequences.push(sequence);
    if (sequence === "1") {
      firstFrameStarted.resolve();
      await releaseFirstFrame.promise;
    }
    await route.fulfill({
      status: 200,
      contentType: "image/png",
      body: cameraFixture,
    });
  };

  await page.route("**/api/state", stateRoute);
  await page.route("**/api/camera/frame?sequence=*", frameRoute);
  await page.reload({ waitUntil: "domcontentloaded" });
  await firstFrameStarted.promise;
  await sequenceTwoPublished.promise;
  assert(requestedSequences.length === 1, `Expected one in-flight camera request, observed ${JSON.stringify(requestedSequences)}`);

  releaseFirstFrame.resolve();
  await page.waitForFunction(
    () => window.__cameraObjectUrls && window.__cameraObjectUrls.length === 2,
    undefined,
    { timeout: 4000 },
  );
  const frameResult = await page.evaluate(() => ({
    src: document.querySelector("#camera-frame").src,
    objectUrls: window.__cameraObjectUrls,
    revokedObjectUrls: window.__cameraRevokedObjectUrls,
  }));
  assert(
    requestedSequences.join(",") === "1,2",
    `Expected latest-only sequence requests 1,2, observed ${JSON.stringify(requestedSequences)}`,
  );
  assert(
    frameResult.src === frameResult.objectUrls[1],
    `Stale sequence 1 replaced the latest frame: ${JSON.stringify(frameResult)}`,
  );
  assert(
    frameResult.revokedObjectUrls.includes(frameResult.objectUrls[0]),
    `Previous object URL was not revoked: ${JSON.stringify(frameResult)}`,
  );

  cameraAvailable = false;
  await page.waitForFunction(
    (currentUrl) => {
      const frame = document.querySelector("#camera-frame");
      return (
        window.__cameraRevokedObjectUrls.includes(currentUrl) &&
        !frame.src.startsWith("blob:")
      );
    },
    frameResult.objectUrls[1],
  );

  await page.unroute("**/api/state", stateRoute);
  await page.unroute("**/api/camera/frame?sequence=*", frameRoute);
}

async function verifyCameraFailureRetry(page) {
  const cameraFixture = fs.readFileSync(
    path.join(__dirname, "..", "static", "images", "smart-cart-device.png"),
  );
  let frameRequestCount = 0;
  const requestedSequences = [];
  const firstFrameAttempt = deferred();

  const stateRoute = async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.camera = {
      available: true,
      sequence: 1,
      received_at: "2026-07-27T12:00:00",
      byte_size: cameraFixture.length,
      error: null,
    };
    await route.fulfill({
      status: response.status(),
      headers: response.headers(),
      contentType: "application/json",
      body: JSON.stringify(payload),
    });
  };
  const frameRoute = async (route) => {
    frameRequestCount += 1;
    requestedSequences.push(new URL(route.request().url()).searchParams.get("sequence"));
    if (frameRequestCount === 1) {
      firstFrameAttempt.resolve();
      await route.fulfill({
        status: 200,
        contentType: "text/plain",
        body: "not an image",
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "image/png",
      body: cameraFixture,
    });
  };

  await page.route("**/api/state", stateRoute);
  await page.route("**/api/camera/frame?sequence=*", frameRoute);
  await page.reload({ waitUntil: "networkidle" });
  await firstFrameAttempt.promise;

  const placeholderUrl = await page.evaluate(
    () => new URL(document.querySelector("#camera-frame").dataset.placeholderSrc, window.location.href).href,
  );
  const baselineDevice = await page.evaluate(() => ({
    status: document.querySelector("#device-status").textContent,
    port: document.querySelector("#device-port").textContent,
  }));

  await page.waitForFunction(
    ({ expectedPlaceholder }) => {
      const frame = document.querySelector("#camera-frame");
      const status = document.querySelector("#camera-status");
      return (
        frame.src === expectedPlaceholder &&
        status.classList.contains("camera-error")
      );
    },
    { expectedPlaceholder: placeholderUrl },
  );

  const failedDevice = await page.evaluate(() => ({
    status: document.querySelector("#device-status").textContent,
    port: document.querySelector("#device-port").textContent,
  }));
  assert(
    failedDevice.status === baselineDevice.status && failedDevice.port === baselineDevice.port,
    `Device status changed during camera failure: ${JSON.stringify({ baselineDevice, failedDevice })}`,
  );

  await page.waitForFunction(
    () => {
      const frame = document.querySelector("#camera-frame");
      const status = document.querySelector("#camera-status");
      return (
        frame.src.startsWith("blob:") &&
        frame.complete &&
        frame.naturalWidth > 0 &&
        status.classList.contains("camera-live")
      );
    },
    undefined,
    { timeout: 5000 },
  );

  const recoveredDevice = await page.evaluate(() => ({
    status: document.querySelector("#device-status").textContent,
    port: document.querySelector("#device-port").textContent,
  }));
  assert(
    recoveredDevice.status === baselineDevice.status && recoveredDevice.port === baselineDevice.port,
    `Device status changed after camera retry: ${JSON.stringify({ baselineDevice, recoveredDevice })}`,
  );

  await page.waitForTimeout(1200);
  assert(frameRequestCount === 2, `Expected one failed fetch and one retry, observed ${frameRequestCount}`);
  assert(
    requestedSequences.length >= 2 &&
      requestedSequences[0] === "1" &&
      requestedSequences[1] === "1",
    `Expected retry of sequence=1, observed ${JSON.stringify(requestedSequences)}`,
  );

  await page.unroute("**/api/state", stateRoute);
  await page.unroute("**/api/camera/frame?sequence=*", frameRoute);
}

async function verifyVoiceCommandPanel(page) {
  const voiceRoute = async (route) => {
    const payload = route.request().postDataJSON();
    if (payload.text === "帮我结算") {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          intent: "checkout",
          action: "checkout",
          text: "购物车为空，无法下单。",
          state: {
            mode: "shopping",
            device: {
              connected: true,
              port: "COM3",
              last_snapshot: {},
              last_snapshot_source: "serial",
              error: null,
            },
            message: "Cart updated from the latest snapshot.",
            unknown_labels: [],
            cart: { items: [], item_count: 0, total_cents: 0, total_display: "¥0.00" },
            orders: [],
            ignored: false,
            camera: {
              available: false,
              sequence: 0,
              received_at: null,
              byte_size: 0,
              width: null,
              height: null,
              resolution: null,
              error: null,
            },
          },
        }),
      });
      return;
    }

    assert(payload.text === "当前设备状态", `Unexpected voice payload: ${JSON.stringify(payload)}`);
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        intent: "device_status",
        action: "none",
        text: "设备在线，端口 COM3。",
        state: {
          mode: "shopping",
          device: {
            connected: true,
            port: "COM3",
            last_snapshot: {},
            last_snapshot_source: "serial",
            error: null,
          },
          message: "Cart updated from the latest snapshot.",
          unknown_labels: [],
          cart: { items: [], item_count: 0, total_cents: 0, total_display: "¥0.00" },
          orders: [],
          ignored: false,
          camera: {
            available: false,
            sequence: 0,
            received_at: null,
            byte_size: 0,
            width: null,
            height: null,
            resolution: null,
            error: null,
          },
        },
      }),
    });
  };

  await page.route("**/api/voice/command", voiceRoute);
  await page.fill("#voice-input", "当前设备状态");
  await page.click("#voice-send");
  await page.waitForFunction(() => document.querySelector("#voice-response").textContent.includes("设备在线"));

  await page.fill("#voice-input", "帮我结算");
  await page.click("#voice-send");
  await page.waitForFunction(() => document.querySelector("#voice-response").textContent.includes("无法下单"));
  await page.unroute("**/api/voice/command", voiceRoute);
}

async function verifyBrokenSpeechRecognitionStillAllowsTypedFallback(browser) {
  const context = await browser.newContext({ viewport: VIEWPORTS[0] });
  await context.addInitScript(() => {
    window.SpeechRecognition = function BrokenSpeechRecognition() {
      throw new Error("recognition constructor failed");
    };
    window.webkitSpeechRecognition = undefined;
  });

  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const voiceRoute = async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        intent: "device_status",
        action: "none",
        text: "设备在线，端口 COM3。",
        state: {
          mode: "shopping",
          device: {
            connected: true,
            port: "COM3",
            last_snapshot: {},
            last_snapshot_source: "serial",
            error: null,
          },
          message: "Cart updated from the latest snapshot.",
          unknown_labels: [],
          cart: { items: [], item_count: 0, total_cents: 0, total_display: "¥0.00" },
          orders: [],
          ignored: false,
          camera: {
            available: false,
            sequence: 0,
            received_at: null,
            byte_size: 0,
            width: null,
            height: null,
            resolution: null,
            error: null,
          },
        },
      }),
    });
  };

  try {
    await page.route("**/api/voice/command", voiceRoute);
    await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
    await page.fill("#voice-input", "当前设备状态");
    await page.click("#voice-send");
    await page.waitForFunction(
      () => document.querySelector("#voice-response").textContent.includes("设备在线"),
      undefined,
      { timeout: 2500 },
    );
    assert(pageErrors.length === 0, `Speech recognition setup leaked page errors: ${pageErrors.join(" | ")}`);
  } finally {
    await context.close();
  }
}

async function verifySpeechPlaybackFailureDoesNotHideReply(browser) {
  const context = await browser.newContext({ viewport: VIEWPORTS[0] });
  await context.addInitScript(() => {
    window.SpeechSynthesisUtterance = function BrokenUtterance() {
      throw new Error("tts unavailable");
    };
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        cancel() {},
        speak() {},
      },
    });
  });

  const page = await context.newPage();
  const voiceRoute = async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        intent: "device_status",
        action: "none",
        text: "设备在线，端口 COM3。",
        state: {
          mode: "shopping",
          device: {
            connected: true,
            port: "COM3",
            last_snapshot: {},
            last_snapshot_source: "serial",
            error: null,
          },
          message: "Cart updated from the latest snapshot.",
          unknown_labels: [],
          cart: { items: [], item_count: 0, total_cents: 0, total_display: "¥0.00" },
          orders: [],
          ignored: false,
          camera: {
            available: false,
            sequence: 0,
            received_at: null,
            byte_size: 0,
            width: null,
            height: null,
            resolution: null,
            error: null,
          },
        },
      }),
    });
  };

  try {
    await page.route("**/api/voice/command", voiceRoute);
    await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
    await page.fill("#voice-input", "当前设备状态");
    await page.click("#voice-send");
    await page.waitForTimeout(100);
    const reply = await page.locator("#voice-response").textContent();
    assert(reply.includes("设备在线"), `TTS failure hid the command reply: ${JSON.stringify(reply)}`);
  } finally {
    await context.close();
  }
}

async function verifyDeviceStatusSemantics(browser) {
  const context = await browser.newContext({ viewport: VIEWPORTS[0] });
  const page = await context.newPage();
  const stateRoute = async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.device = {
      ...payload.device,
      connected: false,
      responsive: false,
      port: null,
      last_snapshot_source: "http",
    };
    await route.fulfill({
      status: response.status(),
      headers: response.headers(),
      contentType: "application/json",
      body: JSON.stringify(payload),
    });
  };

  try {
    await page.route("**/api/state", stateRoute);
    await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
    await page.waitForFunction(() => document.querySelector("#device-status").textContent === "模拟运行");
    const status = await page.evaluate(() => ({
      deviceText: document.querySelector("#device-status").textContent,
      deviceClass: document.querySelector("#device-status").className,
      qrControls: document.querySelectorAll("#qr-status, #qr-last, .cart-remove-qr").length,
    }));
    assert(status.deviceClass.includes("status-simulator"), `Simulator status class missing: ${JSON.stringify(status)}`);
    assert(status.qrControls === 0, `QR controls should be hidden: ${JSON.stringify(status)}`);
  } finally {
    await context.close();
  }
}

async function verifyProductCatalogRetry(browser) {
  const context = await browser.newContext({ viewport: VIEWPORTS[0] });
  const page = await context.newPage();
  let productRequests = 0;
  const cartItem = {
    product_id: 1,
    sku: "1001",
    recognition_label: "apple",
    recognition_mode: "vision",
    name: "苹果",
    unit_price_cents: 350,
    unit_price_display: "¥3.50",
    quantity: 1,
    vision_quantity: 1,
    qr_quantity: 0,
    subtotal_cents: 350,
    subtotal_display: "¥3.50",
  };

  try {
    await page.route("**/api/state", async (route) => {
      const response = await route.fetch();
      const payload = await response.json();
      payload.cart = {
        items: [cartItem],
        item_count: 1,
        total_cents: 350,
        total_display: "¥3.50",
      };
      await route.fulfill({
        status: response.status(),
        headers: response.headers(),
        contentType: "application/json",
        body: JSON.stringify(payload),
      });
    });
    await page.route("**/api/products", async (route) => {
      productRequests += 1;
      if (productRequests === 1) {
        await route.fulfill({
          status: 503,
          contentType: "application/json",
          body: JSON.stringify({ error: "temporary catalog failure" }),
        });
        return;
      }
      await route.continue();
    });
    await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
    await page.waitForFunction(
      () => document.querySelectorAll("#product-simulator .product-row").length > 0,
      undefined,
      { timeout: 5000 },
    );
    const appleSimulatorQuantity = await page
      .locator("#product-simulator .product-row", { hasText: "apple /" })
      .locator(".quantity-value")
      .textContent();
    assert(productRequests >= 2, `Product catalog was not retried: ${productRequests}`);
    assert(
      appleSimulatorQuantity === "1",
      `Retried product catalog did not sync the existing cart quantity: ${appleSimulatorQuantity}`,
    );
  } finally {
    await context.close();
  }
}

function productRow(page, label) {
  return page.locator("#product-simulator .product-row").filter({ hasText: `${label} /` });
}

function plusButton(page, label) {
  return productRow(page, label).locator(".tool-button").last();
}

function minusButton(page, label) {
  return productRow(page, label).locator(".tool-button").first();
}

function qrDemoState(qrQuantity) {
  const items = [
    {
      product_id: 1,
      sku: "1001",
      recognition_label: "apple",
      recognition_mode: "vision",
      name: "苹果",
      unit_price_cents: 350,
      unit_price_display: "¥3.50",
      quantity: 1,
      vision_quantity: 1,
      qr_quantity: 0,
      subtotal_cents: 350,
      subtotal_display: "¥3.50",
    },
  ];
  if (qrQuantity > 0) {
    items.push({
      product_id: 33,
      sku: "9001",
      recognition_label: "tablet",
      recognition_mode: "qr",
      name: "平板电脑",
      unit_price_cents: 249900,
      unit_price_display: "¥2499.00",
      quantity: qrQuantity,
      vision_quantity: 0,
      qr_quantity: qrQuantity,
      subtotal_cents: 249900 * qrQuantity,
      subtotal_display: `¥${(2499 * qrQuantity).toFixed(2)}`,
    });
  }
  const itemCount = items.reduce((total, item) => total + item.quantity, 0);
  const totalCents = items.reduce((total, item) => total + item.subtotal_cents, 0);
  return {
    mode: "shopping",
    device: {
      connected: true,
      port: "COM3",
      responsive: true,
      inference_ok: true,
      last_snapshot: { apple: 1 },
      last_snapshot_source: "serial",
      error: null,
    },
    qr: {
      available: true,
      last_sku: "9001",
      last_result: "平板电脑",
      error: null,
    },
    message: "已扫码加入平板电脑。",
    unknown_labels: [],
    cart: {
      items,
      item_count: itemCount,
      total_cents: totalCents,
      total_display: `¥${(totalCents / 100).toFixed(2)}`,
    },
    orders: [],
    ignored: false,
    camera: {
      available: false,
      sequence: 0,
      received_at: null,
      byte_size: 0,
      width: null,
      height: null,
      resolution: null,
      fps: 0,
      frame_interval_ms: null,
      stale: false,
      error: null,
    },
  };
}

function mixedSourceDemoState() {
  const state = qrDemoState(0);
  const item = state.cart.items[0];
  item.quantity = 2;
  item.qr_quantity = 1;
  item.subtotal_cents = item.unit_price_cents * item.quantity;
  item.subtotal_display = `¥${(item.subtotal_cents / 100).toFixed(2)}`;
  state.cart.item_count = 2;
  state.cart.total_cents = item.subtotal_cents;
  state.cart.total_display = item.subtotal_display;
  return state;
}

async function qrCartRowLayout(page, rowLabel) {
  return page.locator("#cart-items .cart-row", { hasText: rowLabel }).evaluate((row) => {
    const rect = (element) => {
      const value = element.getBoundingClientRect();
      return { left: value.left, right: value.right, top: value.top, bottom: value.bottom };
    };
    const rowRect = rect(row);
    const children = [...row.children].map((element) => ({
      className: element.className,
      rect: rect(element),
    }));
    const overlaps = [];
    for (let index = 0; index < children.length; index += 1) {
      for (let otherIndex = index + 1; otherIndex < children.length; otherIndex += 1) {
        const first = children[index].rect;
        const second = children[otherIndex].rect;
        const horizontal = Math.min(first.right, second.right) - Math.max(first.left, second.left);
        const vertical = Math.min(first.bottom, second.bottom) - Math.max(first.top, second.top);
        if (horizontal > 1 && vertical > 1) overlaps.push([index, otherIndex]);
      }
    }
    const button = row.querySelector(".cart-remove-qr");
    const buttonRect = rect(button);
    return {
      row: rowRect,
      scrollWidth: row.scrollWidth,
      clientWidth: row.clientWidth,
      gridColumns: getComputedStyle(row).gridTemplateColumns.split(" ").filter(Boolean).length,
      overlaps,
      children,
      button: { width: buttonRect.right - buttonRect.left, height: buttonRect.bottom - buttonRect.top },
    };
  });
}

async function verifyQrCartResponsiveLayout(browser) {
  for (const viewport of [VIEWPORTS[1], VIEWPORTS[2]]) {
    const fixtures = [
      { description: "QR-only", rowLabel: "平板电脑", state: qrDemoState(1) },
      { description: "mixed-source", rowLabel: "苹果", state: mixedSourceDemoState() },
    ];
    for (const fixture of fixtures) {
      const context = await browser.newContext({ viewport });
      const page = await context.newPage();
      try {
        await page.route("**/api/state", async (route) => {
          await route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify(fixture.state),
          });
        });
        await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
        await page.waitForFunction(() => document.querySelectorAll(".cart-remove-qr").length === 1);
        const layout = await qrCartRowLayout(page, fixture.rowLabel);
        const label = `${viewport.width}x${viewport.height} ${fixture.description}`;
        assert(
          layout.scrollWidth <= layout.clientWidth,
          `${label}: QR cart row overflows horizontally: ${JSON.stringify(layout)}`,
        );
        assert(layout.overlaps.length === 0, `${label}: QR cart row overlaps: ${JSON.stringify(layout)}`);
        assert(
          layout.children.every(
            (child) =>
              child.rect.left >= layout.row.left - 1 &&
              child.rect.right <= layout.row.right + 1 &&
              child.rect.top >= layout.row.top - 1 &&
              child.rect.bottom <= layout.row.bottom + 1,
          ),
          `${label}: QR cart content leaves its row: ${JSON.stringify(layout)}`,
        );
        assert(
          layout.button.width >= 32 && layout.button.height >= 32,
          `${label}: QR removal target is too small: ${JSON.stringify(layout.button)}`,
        );
        assert(
          layout.gridColumns === (viewport.width <= 600 ? 3 : 4),
          `${label}: QR cart grid changed unexpectedly: ${JSON.stringify(layout)}`,
        );
      } finally {
        await context.close();
      }
    }
  }
}

async function verifyQrCartControls(browser) {
  const context = await browser.newContext({ viewport: VIEWPORTS[0] });
  const page = await context.newPage();
  let removalRequests = 0;
  let state = qrDemoState(1);
  const removalStarted = deferred();
  const releaseRemoval = deferred();

  try {
    await page.route("**/api/state", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(state),
      });
    });
    await page.route("**/api/cart/items/33/remove-qr", async (route) => {
      removalRequests += 1;
      removalStarted.resolve();
      assert(route.request().method() === "POST", "QR removal did not use POST");
      assert(
        JSON.stringify(route.request().postDataJSON()) === JSON.stringify({ quantity: 1 }),
        "QR removal payload was not quantity=1",
      );
      await releaseRemoval.promise;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(qrDemoState(0)),
      });
    });

    await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
    await page.waitForFunction(() => document.querySelector("#qr-status").textContent === "扫码可用");
    await page.waitForFunction(() => document.querySelector("#cart-items").textContent.includes("二维码 1"));
    assert(
      await page.locator("#cart-items .cart-row", { hasText: "苹果" }).locator(".cart-remove-qr").count() === 0,
      "Visual-only cart item exposed a QR removal control",
    );

    await page.locator(".cart-remove-qr").click();
    await removalStarted.promise;
    assert(
      await page.locator(".cart-remove-qr").isDisabled(),
      "QR removal control remained enabled while the request was pending",
    );
    releaseRemoval.resolve();
    await page.waitForFunction(() => document.querySelectorAll(".cart-remove-qr").length === 0);
    assert(removalRequests === 1, `Expected one QR removal request, observed ${removalRequests}`);

    state = mixedSourceDemoState();
    await page.reload({ waitUntil: "networkidle" });
    const sourceText = await page.locator("#cart-items .cart-source").textContent();
    assert(
      sourceText === "视觉识别 1 / 二维码 1",
      `Mixed cart source label was not rendered correctly: ${JSON.stringify(sourceText)}`,
    );
    assert(
      await page.locator("#cart-items .cart-row .cart-remove-qr").count() === 1,
      "Mixed-source cart item did not expose its QR removal control",
    );
  } finally {
    await context.close();
  }
}

async function waitForCart(page, itemCount, total) {
  await page.waitForFunction(
    ({ expectedCount, expectedTotal }) => {
      const count = Number(document.querySelector("#item-count").textContent);
      const money = Number(document.querySelector("#total-amount").textContent.replace(/[^0-9.]/g, ""));
      return count === expectedCount && money === expectedTotal && !document.querySelector("#clear-button").disabled;
    },
    { expectedCount: itemCount, expectedTotal: total },
  );
}

async function assertMutationControlsDisabled(page) {
  const controls = await page.evaluate(() => {
    const selectors = [
      "#checkout-button",
      "#clear-button",
      "#send-empty-snapshot",
      "#voice-toggle",
      "#voice-input",
      "#voice-send",
      ".quantity-control button",
    ];
    return selectors.flatMap((selector) =>
      [...document.querySelectorAll(selector)].map((button) => ({
        label: button.id || button.getAttribute("aria-label") || selector,
        disabled: button.disabled,
      })),
    );
  });
  const enabled = controls.filter((control) => !control.disabled).map((control) => control.label);
  assert(enabled.length === 0, `Mutation controls remained enabled during request: ${enabled.join(", ")}`);
}

async function verifyShoppingFlow(page) {
  let delayFirstSnapshot = true;
  const delayedSnapshotSeen = deferred();
  const snapshotRoute = async (route) => {
    if (delayFirstSnapshot) {
      delayFirstSnapshot = false;
      delayedSnapshotSeen.resolve();
      await delay(500);
    }
    await route.continue();
  };
  await page.route("**/api/snapshot", snapshotRoute);

  const firstAdd = plusButton(page, "apple").click();
  await delayedSnapshotSeen.promise;
  await page.waitForFunction(() => document.querySelector("#clear-button").disabled);
  await assertMutationControlsDisabled(page);
  await firstAdd;
  await waitForCart(page, 1, 3.5);

  await plusButton(page, "apple").click();
  await waitForCart(page, 2, 7.0);
  await plusButton(page, "banana").click();
  await waitForCart(page, 3, 9.5);

  await minusButton(page, "banana").click();
  await waitForCart(page, 2, 7.0);
  await minusButton(page, "apple").click();
  await waitForCart(page, 1, 3.5);

  let checkoutRequestCount = 0;
  const checkoutSeen = deferred();
  const releaseCheckout = deferred();
  const checkoutRoute = async (route) => {
    checkoutRequestCount += 1;
    checkoutSeen.resolve();
    await releaseCheckout.promise;
    await route.continue();
  };
  await page.route("**/api/checkout", checkoutRoute);

  const checkoutButton = page.locator("#checkout-button");
  const checkoutClick = checkoutButton.click();
  await checkoutSeen.promise;
  await page.waitForFunction(() => document.querySelector("#checkout-button").disabled);
  await checkoutButton.evaluate((button) => {
    button.click();
    button.click();
  });
  await page.waitForTimeout(100);
  assert(await checkoutButton.isDisabled(), "Checkout button re-enabled while checkout was pending");
  assert(
    checkoutRequestCount === 1,
    `Expected one checkout request while blocked, observed ${checkoutRequestCount}`,
  );

  releaseCheckout.resolve();
  await checkoutClick;
  await page.waitForFunction(() => document.querySelector("#runtime-mode").textContent === "等待清空");
  await page.locator("#payment-close-button").click();
  await page.unroute("**/api/checkout", checkoutRoute);
  const awaitingClear = await page.evaluate(() => ({
    checkoutDisabled: document.querySelector("#checkout-button").disabled,
    emptySnapshotEnabled: !document.querySelector("#send-empty-snapshot").disabled,
    quantityControlsDisabled: [...document.querySelectorAll(".quantity-control button")].every(
      (button) => button.disabled,
    ),
  }));
  assert(awaitingClear.checkoutDisabled, "Checkout remained enabled in awaiting_clear mode");
  assert(awaitingClear.emptySnapshotEnabled, "Empty snapshot button was disabled in awaiting_clear mode");
  assert(awaitingClear.quantityControlsDisabled, "Quantity controls remained enabled in awaiting_clear mode");

  await page.locator("#send-empty-snapshot").click();
  await page.waitForFunction(() => document.querySelector("#runtime-mode").textContent === "购物中");
  const resumed = await page.evaluate(() => ({
    checkoutDisabled: document.querySelector("#checkout-button").disabled,
    quantityControlsEnabled: [...document.querySelectorAll(".quantity-control button")].every(
      (button) => !button.disabled,
    ),
  }));
  assert(resumed.checkoutDisabled, "Checkout became enabled after an empty snapshot unlocked an empty cart");
  assert(resumed.quantityControlsEnabled, "Quantity controls did not unlock after the empty snapshot");

  await page.unroute("**/api/snapshot", snapshotRoute);
}

async function verifyDemoPaymentFlow(page) {
  await postJson(page, "/api/snapshot", { items: { apple: 1 } });
  await page.reload({ waitUntil: "networkidle" });
  await waitForCart(page, 1, 3.5);

  await page.locator("#checkout-button").click();
  await page.waitForFunction(() => document.querySelector("#payment-dialog").open);
  const paymentSummary = await page.evaluate(() => ({
    total: document.querySelector("#payment-order-total").textContent,
    disclaimer: document.querySelector(".payment-disclaimer").textContent,
  }));
  assert(
    paymentSummary.total === "¥3.50",
    "Payment total was not server-backed: " + JSON.stringify(paymentSummary),
  );
  assert(
    paymentSummary.disclaimer.includes("演示支付") && paymentSummary.disclaimer.includes("不会产生真实扣款"),
    "Payment disclaimer was missing: " + JSON.stringify(paymentSummary),
  );

  await page.locator('[data-payment-method="alipay_demo"]').click();
  await page.locator("#payment-confirm-button").click();
  await page.waitForFunction(
    () => document.querySelector("#payment-status").textContent.includes("已支付"),
  );
  const paymentResult = await page.evaluate(() => ({
    status: document.querySelector("#payment-status").textContent,
    confirmDisabled: document.querySelector("#payment-confirm-button").disabled,
  }));
  assert(
    paymentResult.status.includes("支付宝"),
    "Payment method was not shown: " + JSON.stringify(paymentResult),
  );
  assert(paymentResult.confirmDisabled, "Payment confirm button remained enabled after payment");

  await page.locator("#payment-close-button").click();
  await resetRuntime(page);
}

async function verifyStalePollProtection(page) {
  const staleStateCaptured = deferred();
  const releaseStaleState = deferred();
  const staleStateFulfilled = deferred();
  let interceptNextState = true;

  const stateRoute = async (route) => {
    if (!interceptNextState) {
      await route.continue();
      return;
    }
    interceptNextState = false;
    try {
      const response = await route.fetch();
      const body = await response.body();
      const headers = response.headers();
      const status = response.status();
      staleStateCaptured.resolve();
      await releaseStaleState.promise;
      await route.fulfill({ status, headers, body });
      staleStateFulfilled.resolve();
    } catch (error) {
      staleStateCaptured.reject(error);
      staleStateFulfilled.reject(error);
      throw error;
    }
  };

  await page.route("**/api/state", stateRoute);
  await Promise.race([
    staleStateCaptured.promise,
    delay(4000).then(() => {
      throw new Error("Timed out waiting for the delayed /api/state poll");
    }),
  ]);

  await plusButton(page, "apple").click();
  await waitForCart(page, 1, 3.5);
  releaseStaleState.resolve();
  await staleStateFulfilled.promise;
  await page.waitForTimeout(50);

  const cartAfterStalePoll = await page.evaluate(() => ({
    itemCount: Number(document.querySelector("#item-count").textContent),
    total: Number(document.querySelector("#total-amount").textContent.replace(/[^0-9.]/g, "")),
  }));
  assert(
    cartAfterStalePoll.itemCount === 1 && cartAfterStalePoll.total === 3.5,
    `Stale /api/state response overwrote the newer mutation: ${JSON.stringify(cartAfterStalePoll)}`,
  );
  await page.unroute("**/api/state", stateRoute);
}

async function verifyViewport(page, viewport) {
  await page.setViewportSize(viewport);
  await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.querySelectorAll("#product-simulator .product-row").length > 0);

  const layout = await page.evaluate(() => {
    const rectData = (element) => {
      const rect = element.getBoundingClientRect();
      return { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom };
    };
    const panels = [...document.querySelectorAll(".workspace > .panel")].map(rectData);
    const overlaps = [];
    for (let leftIndex = 0; leftIndex < panels.length; leftIndex += 1) {
      for (let rightIndex = leftIndex + 1; rightIndex < panels.length; rightIndex += 1) {
        const left = panels[leftIndex];
        const right = panels[rightIndex];
        const horizontal = Math.min(left.right, right.right) - Math.max(left.left, right.left);
        const vertical = Math.min(left.bottom, right.bottom) - Math.max(left.top, right.top);
        if (horizontal > 0.5 && vertical > 0.5) overlaps.push([leftIndex, rightIndex]);
      }
    }

    const containerSelectors = [
      ".status-strip",
      ".status-item",
      ".status-message",
      ".cart-panel",
      ".cart-list-wrap",
      ".cart-row",
      ".cart-summary",
      ".action-row",
      ".simulator-panel",
      ".product-list",
      ".product-row",
      ".quantity-control",
      ".orders-section",
      ".order-row",
    ];
    const containerOverflows = [];
    for (const selector of containerSelectors) {
      [...document.querySelectorAll(selector)].forEach((element, index) => {
        if (element.scrollWidth > element.clientWidth + 1) {
          containerOverflows.push({
            selector,
            index,
            scrollWidth: element.scrollWidth,
            clientWidth: element.clientWidth,
          });
        }
      });
    }

    const rowSelectors = [
      ".status-strip",
      ".cart-row",
      ".action-row",
      ".product-row",
      ".quantity-control",
      ".order-row",
    ];
    const childOutOfBounds = [];
    const siblingOverlaps = [];
    for (const selector of rowSelectors) {
      [...document.querySelectorAll(selector)].forEach((container, rowIndex) => {
        const parent = rectData(container);
        const children = [...container.children]
          .filter((child) => child.getClientRects().length > 0)
          .map((child, childIndex) => ({ childIndex, rect: rectData(child) }));

        for (const child of children) {
          const outside =
            child.rect.left < parent.left - 1 ||
            child.rect.right > parent.right + 1 ||
            child.rect.top < parent.top - 1 ||
            child.rect.bottom > parent.bottom + 1;
          if (outside) {
            childOutOfBounds.push({ selector, rowIndex, childIndex: child.childIndex, parent, child: child.rect });
          }
        }

        for (let leftIndex = 0; leftIndex < children.length; leftIndex += 1) {
          for (let rightIndex = leftIndex + 1; rightIndex < children.length; rightIndex += 1) {
            const left = children[leftIndex].rect;
            const right = children[rightIndex].rect;
            const horizontal = Math.min(left.right, right.right) - Math.max(left.left, right.left);
            const vertical = Math.min(left.bottom, right.bottom) - Math.max(left.top, right.top);
            if (horizontal > 1 && vertical > 1) {
              siblingOverlaps.push({ selector, rowIndex, siblings: [leftIndex, rightIndex] });
            }
          }
        }
      });
    }

    const clippedOrderValues = [...document.querySelectorAll(".order-value")]
      .map((element, index) => ({
        index,
        text: element.textContent,
        scrollWidth: element.scrollWidth,
        clientWidth: element.clientWidth,
        scrollHeight: element.scrollHeight,
        clientHeight: element.clientHeight,
      }))
      .filter(
        (value) =>
          value.scrollWidth > value.clientWidth + 1 || value.scrollHeight > value.clientHeight + 1,
      );

    const image = document.querySelector("#camera-frame");
    const cameraStage = document.querySelector(".camera-stage");
    const simulator = document.querySelector("#product-simulator");
    const cameraStageRect = cameraStage.getBoundingClientRect();
    const simulatorStyles = getComputedStyle(simulator);
    return {
      bodyScrollWidth: document.body.scrollWidth,
      documentScrollWidth: document.documentElement.scrollWidth,
      viewportWidth: window.innerWidth,
      gridColumns: getComputedStyle(document.querySelector(".workspace")).gridTemplateColumns
        .split(" ")
        .filter(Boolean).length,
      panels,
      overlaps,
      containerOverflows,
      childOutOfBounds,
      siblingOverlaps,
      clippedOrderValues,
      cameraStage: {
        width: cameraStageRect.width,
        height: cameraStageRect.height,
      },
      simulator: {
        maxHeight: simulatorStyles.maxHeight,
        overflowY: simulatorStyles.overflowY,
      },
      image: {
        complete: image.complete,
        naturalWidth: image.naturalWidth,
        naturalHeight: image.naturalHeight,
      },
    };
  });

  const label = `${viewport.width}x${viewport.height}`;
  if (SCREENSHOT_DIR) {
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, `dashboard-${label}.png`),
      fullPage: true,
    });
  }
  assert(layout.bodyScrollWidth <= layout.viewportWidth, `${label}: body overflows horizontally`);
  assert(layout.documentScrollWidth <= layout.viewportWidth, `${label}: document overflows horizontally`);
  assert(layout.overlaps.length === 0, `${label}: workspace panels overlap: ${JSON.stringify(layout.overlaps)}`);
  assert(
    layout.containerOverflows.length === 0,
    `${label}: internal containers overflow: ${JSON.stringify(layout.containerOverflows)}`,
  );
  assert(
    layout.childOutOfBounds.length === 0,
    `${label}: row children leave parent bounds: ${JSON.stringify(layout.childOutOfBounds)}`,
  );
  assert(
    layout.siblingOverlaps.length === 0,
    `${label}: row siblings overlap: ${JSON.stringify(layout.siblingOverlaps)}`,
  );
  assert(
    layout.clippedOrderValues.length === 0,
    `${label}: order values are clipped: ${JSON.stringify(layout.clippedOrderValues)}`,
  );
  assert(
    Math.abs(layout.cameraStage.width / layout.cameraStage.height - (4 / 3)) < 0.02,
    `${label}: camera stage ratio drifted from 4:3: ${JSON.stringify(layout.cameraStage)}`,
  );
  assert(layout.image.complete, `${label}: device image did not complete loading`);
  assert(
    layout.image.naturalWidth === 1200 && layout.image.naturalHeight === 675,
    `${label}: device image dimensions were ${layout.image.naturalWidth}x${layout.image.naturalHeight}`,
  );

  if (viewport.width >= 960) {
    assert(layout.gridColumns === 3, `${label}: expected three workspace columns, got ${layout.gridColumns}`);
    assert(layout.simulator.overflowY === "auto", `${label}: simulator list did not keep desktop scrolling`);
    assert(layout.simulator.maxHeight === "440px", `${label}: simulator max-height changed: ${layout.simulator.maxHeight}`);
    const topSpread = Math.max(...layout.panels.map((panel) => panel.top)) - Math.min(
      ...layout.panels.map((panel) => panel.top),
    );
    assert(topSpread <= 1, `${label}: desktop panels do not share a row`);
  } else {
    assert(layout.gridColumns === 1, `${label}: expected one workspace column, got ${layout.gridColumns}`);
    assert(layout.simulator.maxHeight === "none", `${label}: mobile simulator max-height should be none`);
    for (let index = 1; index < layout.panels.length; index += 1) {
      assert(
        layout.panels[index].top >= layout.panels[index - 1].bottom,
        `${label}: mobile panels are not vertically ordered`,
      );
    }
  }

  return {
    viewport: label,
    gridColumns: layout.gridColumns,
    image: `${layout.image.naturalWidth}x${layout.image.naturalHeight}`,
  };
}

async function main() {
  const launchOptions = { headless: true };
  if (CHROME_EXECUTABLE) launchOptions.executablePath = CHROME_EXECUTABLE;
  if (SCREENSHOT_DIR) fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

  const browser = await chromium.launch(launchOptions);
  const pageErrors = [];
  try {
    const context = await browser.newContext({ viewport: VIEWPORTS[0] });
    const page = await context.newPage();
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await page.goto(SMART_CART_URL, { waitUntil: "networkidle" });
    await page.waitForFunction(() => document.querySelectorAll("#product-simulator .product-row").length > 0);
    await verifyBrokenSpeechRecognitionStillAllowsTypedFallback(browser);
    await verifySpeechPlaybackFailureDoesNotHideReply(browser);
    await verifyCameraFailureRetry(page);
    await verifyDeviceStatusSemantics(browser);
    await verifyProductCatalogRetry(browser);
    await verifyCameraSequenceSync(page);
    await verifyLatestOnlyCameraFrame(page);
    await resetRuntime(page);
    await verifyDemoPaymentFlow(page);
    await verifyVoiceCommandPanel(page);
    await verifyUnknownLabelVisibility(page);
    await verifyShoppingFlow(page);
    await verifyStalePollProtection(page);

    const viewportResults = [];
    for (const viewport of VIEWPORTS) {
      viewportResults.push(await verifyViewport(page, viewport));
    }

    assert(pageErrors.length === 0, `Unhandled page errors: ${pageErrors.join(" | ")}`);
    console.log(
      JSON.stringify(
        {
          status: "passed",
          cameraFailureRetry: "passed",
          latestOnlyCameraFrame: "passed",
          demoPayment: "pending-to-paid idempotent flow passed",
          shoppingFlow: "add/remove totals, delayed mutation and checkout controls, single checkout, empty unlock",
          unknownLabelVisibility: "passed",
          stalePollProtection: "passed",
          screenshotDirectory: SCREENSHOT_DIR,
          viewports: viewportResults,
        },
        null,
        2,
      ),
    );
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(`browser_dashboard.cjs failed: ${error.stack || error.message}`);
  process.exitCode = 1;
});
