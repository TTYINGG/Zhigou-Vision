# Demo Payment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (\`- [ ]\`) syntax for tracking.

**Goal:** Add an idempotent, server-controlled demo payment flow to the smart-cart web dashboard and WeChat Mini Program without changing K230 firmware or video transport.

**Architecture:** SQLite remains the source of truth for immutable order snapshots and payment state. Checkout creates a \`pending\` order and clears the cart; a separate payment endpoint atomically changes it to \`paid\`. The browser presents a payment dialog and the Mini Program uses a dedicated payment page, while both clients refresh their UI from the server's returned order object.

**Tech Stack:** Python 3, Flask, SQLite, vanilla JavaScript, WeChat Mini Program JavaScript/WXML/WXSS, pytest, existing browser dashboard tests.

## Global Constraints

- This is a demo-only payment flow. Every payment UI must say that it does not create a real charge.
- Keep all monetary values as integer cents; the server owns total amount and payment status.
- Add no real payment SDK, merchant credential, API key, callback, HTTPS requirement, or third-party network dependency.
- Do not change \`device/canmv_smart_cart.py\`, K230 \`/sdcard/main.py\`, camera channels, serial protocol, or WiFi video transport.
- Preserve existing checkout payload fields, cart reset behavior, device \`awaiting_clear\` behavior, and historical order access.
- Use \`pending\` and \`paid\` as the only new payment states; migrated legacy orders must be \`paid\`.
- Web and Mini Program requests must be idempotent for a retry of the same checkout or payment operation.

---

## File Structure

| File | Responsibility |
| --- | --- |
| \`database.py\` | Schema version 3 migration, payment constants, idempotent order creation, atomic simulated payment, payment fields in order serializers. |
| \`app.py\` | Runtime methods and validated Flask endpoints for checkout tokens and simulated payment. |
| \`tests/test_database.py\` | Persistence, migration, snapshot and idempotency tests. |
| \`tests/test_app.py\` | Runtime and HTTP contract tests for checkout and payment errors. |
| \`templates/index.html\` | Accessible demo-payment dialog owned by the desktop dashboard. |
| \`static/app.js\` | Checkout token lifecycle, dialog control, payment request and pending-order actions. |
| \`static/style.css\` | Responsive dialog, payment method selector and payment status styles. |
| \`tests/browser_dashboard.cjs\` | Browser-level desktop checkout-to-paid regression coverage. |
| \`wxapp/app.json\` | Register the non-tab payment page. |
| \`wxapp/pages/cart/index.js\` | Generate one checkout token per attempt and navigate to payment page after checkout. |
| \`wxapp/pages/payment/*\` | Read server order, choose method, submit one payment request, then open order detail. |
| \`wxapp/pages/orders/*\` | Render payment-state badge for historical orders. |
| \`wxapp/pages/order-detail/*\` | Render payment facts and allow a pending order to open the payment page. |
| \`tests/test_wxapp.py\` | Assert Mini Program page tree, server-owned payment API usage and pending-order navigation. |

## Task 1: Persist Payment State and Idempotent Orders

**Files:**
- Modify: \`database.py:6-9\`, \`database.py:95-150\`, \`database.py:510-574\`, \`database.py:658-691\`
- Modify: \`tests/test_database.py\`

**Interfaces:**
- Consumes: existing \`Database.checkout()\` cart snapshot implementation and \`Database.get_order(order_number)\`.
- Produces: \`Database.checkout(checkout_token=None) -> dict\`, \`Database.pay_order(order_number, payment_method) -> dict\`, \`PAYMENT_METHODS\`, and order payload fields \`payment_status\`, \`payment_status_display\`, \`payment_method\`, \`payment_method_display\`, \`paid_at\`, and \`payment_number\`.

- [ ] **Step 1: Write failing database tests for new orders and duplicate checkout tokens**

\`\`\`python
def test_checkout_creates_pending_order_and_reuses_checkout_token(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})

    first = db.checkout("checkout-demo-001")
    retry = db.checkout("checkout-demo-001")

    assert first["payment_status"] == "pending"
    assert first["payment_status_display"] == "待支付"
    assert first["payment_method"] is None
    assert first["paid_at"] is None
    assert retry["order_number"] == first["order_number"]
    assert len(db.list_orders()) == 1


def test_checkout_token_is_looked_up_before_empty_cart_validation(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"banana": 1})
    created = db.checkout("checkout-demo-retry")

    assert db.get_cart()["items"] == []
    assert db.checkout("checkout-demo-retry")["order_number"] == created["order_number"]
\`\`\`

- [ ] **Step 2: Run test to verify it fails**

Run: \`pytest tests/test_database.py -k "pending_order or checkout_token" -v\`

Expected: FAIL because \`checkout()\` does not accept a token and does not expose payment fields.

- [ ] **Step 3: Write failing database tests for payment, snapshots, and legacy migration**

\`\`\`python
def test_pay_order_is_idempotent_and_keeps_order_snapshot(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 2})
    order = db.checkout("checkout-demo-pay")

    with db._connect() as connection:
        connection.execute(
            "UPDATE products SET price_cents = 99999 WHERE recognition_label = 'apple'"
        )

    paid = db.pay_order(order["order_number"], "wechat_demo")
    repeated = db.pay_order(order["order_number"], "alipay_demo")

    assert paid["payment_status"] == "paid"
    assert paid["payment_method"] == "wechat_demo"
    assert paid["payment_method_display"] == "微信支付（演示）"
    assert paid["payment_number"].startswith("PAY-")
    assert paid["total_cents"] == 700
    assert repeated["payment_number"] == paid["payment_number"]
    assert repeated["payment_method"] == "wechat_demo"


def test_initialize_migrates_legacy_orders_to_paid(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            order_number TEXT NOT NULL UNIQUE,
            total_cents INTEGER NOT NULL,
            item_count INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO orders(order_number, total_cents, item_count)
        VALUES ('SC-LEGACY-001', 500, 1);
    """)
    connection.close()

    db = Database(path)
    db.initialize()

    assert db.get_order("SC-LEGACY-001")["payment_status"] == "paid"
\`\`\`

- [ ] **Step 4: Run payment and migration tests to verify they fail**

Run: \`pytest tests/test_database.py -k "pay_order or migrates_legacy_orders" -v\`

Expected: FAIL because no payment persistence API or version-3 migration exists.

- [ ] **Step 5: Implement schema version 3 and payment serialization**

Raise \`SCHEMA_VERSION\` to \`3\`. Add these constants close to \`CHINA_TIMEZONE\`:

\`\`\`python
PAYMENT_METHODS = {
    "wechat_demo": "微信支付（演示）",
    "alipay_demo": "支付宝（演示）",
}
PAYMENT_STATUS_DISPLAY = {
    "pending": "待支付",
    "paid": "已支付",
}
\`\`\`

Add \`checkout_token\`, \`payment_status\`, \`payment_method\`, \`paid_at\`, and \`payment_number\` to new-schema \`orders\`. Add a v2-to-v3 incremental migration that only adds missing columns, sets every null historical status to \`paid\`, and creates unique partial indexes for non-null checkout tokens and payment numbers.

Every order query must select the payment columns. \`_get_order()\` must expose these exact values:

\`\`\`python
{
    "payment_status": order_row["payment_status"],
    "payment_status_display": PAYMENT_STATUS_DISPLAY[order_row["payment_status"]],
    "payment_method": order_row["payment_method"],
    "payment_method_display": PAYMENT_METHODS.get(order_row["payment_method"]),
    "paid_at": format_order_created_at(order_row["paid_at"]) if order_row["paid_at"] else None,
    "payment_number": order_row["payment_number"],
}
\`\`\`

- [ ] **Step 6: Implement idempotent checkout and atomic payment**

\`\`\`python
def checkout(self, checkout_token=None):
    token = str(checkout_token or "").strip() or None
    with self._connect() as connection:
        if token:
            existing = connection.execute(
                "SELECT id FROM orders WHERE checkout_token = ?", (token,)
            ).fetchone()
            if existing:
                return self._get_order(connection, existing["id"])
        cart = self._get_cart(connection)
        if not cart["items"]:
            raise ValueError("购物车为空，无法下单")
        order_number = datetime.now().strftime("SC-%Y%m%d-%H%M%S-%f")
        connection.execute(
            "INSERT INTO orders("
            "order_number, total_cents, item_count, checkout_token, payment_status, created_at"
            ") VALUES (?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)",
            (order_number, cart["total_cents"], cart["item_count"], token),
        )
        order_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
        for item in cart["items"]:
            connection.execute(
                "INSERT INTO order_items("
                "order_id, product_id, recognition_label, name, unit_price_cents, quantity, subtotal_cents"
                ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    order_id, item["product_id"], item["recognition_label"], item["name"],
                    item["unit_price_cents"], item["quantity"], item["subtotal_cents"],
                ),
            )
        connection.execute("DELETE FROM cart_items")
        return self._get_order(connection, order_id)

def pay_order(self, order_number, payment_method):
    if payment_method not in PAYMENT_METHODS:
        raise ValueError("invalid payment method")
    with self._connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT id, payment_status FROM orders WHERE order_number = ?",
            (order_number,),
        ).fetchone()
        if row is None:
            return None
        if row["payment_status"] == "pending":
            payment_number = datetime.now().strftime("PAY-%Y%m%d-%H%M%S-%f")
            connection.execute(
                "UPDATE orders SET payment_status = 'paid', payment_method = ?, "
                "paid_at = CURRENT_TIMESTAMP, payment_number = ? WHERE id = ?",
                (payment_method, payment_number, row["id"]),
            )
        return self._get_order(connection, row["id"])
\`\`\`

The token lookup occurs before the empty-cart check. The payment method never accepts client amount, client timestamp, or client status.

- [ ] **Step 7: Run tests to verify the persistence slice passes**

Run: \`pytest tests/test_database.py -v\`

Expected: PASS, including cart snapshots, migration, checkout retry, and payment retry tests.

- [ ] **Step 8: Commit**

\`\`\`bash
git add database.py tests/test_database.py
git commit -m "feat: persist demo payment state"


## Task 2: Expose Validated Checkout and Payment APIs

**Files:**
- Modify: \`app.py:583-595\`, \`app.py:1320-1326\`, \`app.py:1451-1470\`
- Modify: \`tests/test_app.py\`

**Interfaces:**
- Consumes: \`Database.checkout(checkout_token)\` and \`Database.pay_order(order_number, payment_method)\`.
- Produces: \`CartRuntime.checkout(checkout_token=None) -> dict\`, \`CartRuntime.pay_order(order_number, payment_method) -> dict\`, \`POST /api/checkout\`, and \`POST /api/orders/<order_number>/pay\`.

- [ ] **Step 1: Write failing Flask contract tests**

\`\`\`python
def test_checkout_creates_pending_order_and_retries_by_token(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})

    first = client.post("/api/checkout", json={"checkout_token": "api-token-001"})
    retry = client.post("/api/checkout", json={"checkout_token": "api-token-001"})

    assert first.status_code == 201
    assert first.get_json()["order"]["payment_status"] == "pending"
    assert retry.status_code == 201
    assert retry.get_json()["order"]["order_number"] == first.get_json()["order"]["order_number"]


def test_payment_endpoint_is_server_controlled_and_idempotent(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    order = client.post(
        "/api/checkout", json={"checkout_token": "api-token-002"}
    ).get_json()["order"]

    paid = client.post(
        f"/api/orders/{order['order_number']}/pay",
        json={"payment_method": "alipay_demo", "total_cents": 1},
    )
    repeated = client.post(
        f"/api/orders/{order['order_number']}/pay",
        json={"payment_method": "wechat_demo"},
    )

    assert paid.status_code == 200
    assert paid.get_json()["order"]["total_cents"] == 350
    assert paid.get_json()["order"]["payment_status"] == "paid"
    assert repeated.get_json()["order"]["payment_number"] == paid.get_json()["order"]["payment_number"]


def test_payment_endpoint_rejects_invalid_method_and_missing_order(client):
    invalid = client.post("/api/orders/SC-MISSING/pay", json={"payment_method": "cash"})
    missing = client.post(
        "/api/orders/SC-MISSING/pay", json={"payment_method": "wechat_demo"}
    )

    assert invalid.status_code == 400
    assert invalid.get_json()["error_code"] == "INVALID_PAYMENT_METHOD"
    assert missing.status_code == 404
    assert missing.get_json()["error_code"] == "ORDER_NOT_FOUND"
\`\`\`

- [ ] **Step 2: Run tests to verify they fail**

Run: \`pytest tests/test_app.py -k "payment_endpoint or pending_order" -v\`

Expected: FAIL because checkout ignores tokens and no payment route exists.

- [ ] **Step 3: Implement runtime methods under the existing runtime lock**

\`\`\`python
def checkout(self, checkout_token=None):
    with self.lock:
        if self.mode != "shopping":
            raise ValueError("checkout is only available in shopping mode")
        order = self.database.checkout(checkout_token)
        self.message = self._set_mode_after_cart_reset().replace(
            "Cart cleared.", "Order created. Complete demo payment.", 1
        )
        self.unknown_labels = []
        payload = self._state_payload()
        payload["order"] = order
        return payload

def pay_order(self, order_number, payment_method):
    with self.lock:
        order = self.database.pay_order(order_number, payment_method)
        if order is None:
            raise LookupError("order not found")
        self.message = "Demo payment completed."
        return {"order": order, "state": self._state_payload()}
\`\`\`

The runtime receives no client amount, client payment time, or client success flag.

- [ ] **Step 4: Implement Flask validation and routes**

Use \`request.get_json(silent=True)\` and the existing \`api_error()\` response shape. Checkout continues to accept \`{}\` for compatibility but validates any present token as a nonempty URL-safe string with at most 128 characters. Add this route and import \`PAYMENT_METHODS\` from \`database.py\` rather than duplicating values:

\`\`\`python
@app.post("/api/orders/<order_number>/pay")
def api_pay_order(order_number):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return api_error("request body must be an object", "INVALID_REQUEST", 400)
    payment_method = payload.get("payment_method")
    if payment_method not in PAYMENT_METHODS:
        return api_error("invalid payment method", "INVALID_PAYMENT_METHOD", 400)
    try:
        result = runtime.pay_order(order_number, payment_method)
    except LookupError:
        return api_error("order not found", "ORDER_NOT_FOUND", 404)
    return jsonify(add_server_identity(result))
\`\`\`

Update the existing text/voice checkout success text so it describes a pending order and directs the user to payment. It must not claim a real payment succeeded.

- [ ] **Step 5: Run focused API tests and host regressions**

Run: \`pytest tests/test_app.py -k "checkout or payment or orders" -v\`

Expected: PASS.

Run: \`pytest tests/test_app.py tests/test_database.py -v\`

Expected: PASS; existing video receiver, serial and checkout behavior remain green.

- [ ] **Step 6: Commit**

\`\`\`bash
git add app.py tests/test_app.py
git commit -m "feat: add demo payment APIs"


## Task 3: Add the Desktop Dashboard Payment Dialog

**Files:**
- Modify: \`templates/index.html:131-188\`
- Modify: \`static/app.js:234-266\`, \`static/app.js:442-453\`, \`static/app.js:697-704\`
- Modify: \`static/style.css\`
- Modify: \`tests/browser_dashboard.cjs\`

**Interfaces:**
- Consumes: \`POST /api/checkout\` with \`{ checkout_token }\`, \`POST /api/orders/<order_number>/pay\` with \`{ payment_method }\`, and payment fields returned in state orders.
- Produces: \`openPaymentDialog(order)\`, \`closePaymentDialog()\`, \`submitDemoPayment()\`, and a desktop UI that can resume a pending order.

- [ ] **Step 1: Add a failing browser-dashboard assertion for the payment flow**

Extend the existing dashboard flow after its normal cart setup:

\`\`\`javascript
await page.locator("#checkout-button").click();
await expect(page.locator("#payment-dialog")).toBeVisible();
await expect(page.locator("#payment-order-total")).toHaveText("￥3.50");
await page.locator('[data-payment-method="wechat_demo"]').click();
await page.locator("#payment-confirm-button").click();
await expect(page.locator("#payment-status")).toHaveText("已支付");
\`\`\`

- [ ] **Step 2: Run the dashboard test to verify it fails**

Run: \`node tests/browser_dashboard.cjs\`

Expected: FAIL because the dialog and payment controls do not exist.

- [ ] **Step 3: Add semantic and accessible dialog markup**

Place one native dialog before \`#toast-region\` in \`templates/index.html\`:

\`\`\`html
<dialog id="payment-dialog" class="payment-dialog" aria-labelledby="payment-title">
  <form method="dialog" class="payment-dialog-shell">
    <button id="payment-close-button" class="icon-button" value="cancel" aria-label="关闭付款窗口">×</button>
    <p class="eyebrow">DEMO PAYMENT</p>
    <h2 id="payment-title">模拟付款</h2>
    <p class="payment-disclaimer">演示支付，不会产生真实扣款。</p>
    <dl class="payment-summary">
      <div><dt>订单号</dt><dd id="payment-order-number"></dd></div>
      <div><dt>应付金额</dt><dd id="payment-order-total"></dd></div>
    </dl>
    <fieldset id="payment-methods" class="payment-methods">
      <legend>支付方式</legend>
      <button type="button" data-payment-method="wechat_demo">微信支付</button>
      <button type="button" data-payment-method="alipay_demo">支付宝</button>
    </fieldset>
    <p id="payment-status" class="payment-status" aria-live="polite"></p>
    <button id="payment-confirm-button" class="button button-primary" type="button">模拟支付成功</button>
  </form>
</dialog>
\`\`\`

The native dialog is the only new modal surface. Do not place payment controls in the video region or inside another card.

- [ ] **Step 4: Implement checkout retry and payment state**

At module scope keep one pending order and one checkout token:

\`\`\`javascript
let activePaymentOrder = null;
let checkoutToken = null;
let selectedPaymentMethod = "wechat_demo";
let paymentInFlight = false;

function createCheckoutToken() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return "checkout-" + Date.now() + "-" + Math.random().toString(16).slice(2);
}
\`\`\`

Change \`checkout()\` to create a token before its request, post it in the JSON body, retain it after a failed request, and call \`openPaymentDialog(state.order)\` only after receiving an order. Clear the token only once an order is received.

Implement \`submitDemoPayment()\` with this shape:

\`\`\`javascript
async function submitDemoPayment() {
  if (!activePaymentOrder || paymentInFlight || activePaymentOrder.payment_status === "paid") return;
  paymentInFlight = true;
  renderPaymentDialog();
  try {
    const result = await requestJson(
      "/api/orders/" + encodeURIComponent(activePaymentOrder.order_number) + "/pay",
      {
        method: "POST",
        body: JSON.stringify({ payment_method: selectedPaymentMethod }),
      },
    );
    activePaymentOrder = result.order;
    renderState(result.state);
    renderPaymentDialog();
  } catch (error) {
    byId("payment-status").textContent = error.message;
  } finally {
    paymentInFlight = false;
    renderPaymentDialog();
  }
}
\`\`\`

In \`renderOrders()\`, render \`payment_status_display\` and add exactly one \`继续付款\` command for an order whose \`payment_status\` is \`pending\`. The command calls \`openPaymentDialog(order)\`; a paid order cannot expose a new payment action.

- [ ] **Step 5: Add responsive styles and validate narrow layout**

\`\`\`css
.payment-dialog {
  width: min(440px, calc(100vw - 32px));
  max-height: calc(100vh - 32px);
  border: 1px solid #c7d0c8;
  border-radius: 8px;
}
.payment-dialog::backdrop { background: rgba(20, 30, 25, 0.42); }
.payment-dialog-shell { display: grid; gap: 16px; padding: 24px; }
.payment-methods { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.payment-methods button { min-height: 48px; }
.payment-methods button.is-selected {
  border-color: #087f5b;
  background: #e7f7f0;
  color: #075c43;
}
@media (max-width: 390px) {
  .payment-methods { grid-template-columns: 1fr; }
}
\`\`\`

At 375px width the dialog must remain within the viewport, scroll when needed, and keep the close control reachable.

- [ ] **Step 6: Run dashboard verification**

Run: \`node tests/browser_dashboard.cjs\`

Expected: PASS, including normal cart controls, dialog opening, successful payment, and payment result rendering.

- [ ] **Step 7: Commit**

\`\`\`bash
git add templates/index.html static/app.js static/style.css tests/browser_dashboard.cjs
git commit -m "feat: add dashboard demo payment"


## Task 4: Add Mini Program Payment Page and Payment Facts

**Files:**
- Modify: \`wxapp/app.json\`
- Modify: \`wxapp/pages/cart/index.js\`, \`wxapp/pages/cart/index.wxml\`
- Create: \`wxapp/pages/payment/index.js\`
- Create: \`wxapp/pages/payment/index.json\`
- Create: \`wxapp/pages/payment/index.wxml\`
- Create: \`wxapp/pages/payment/index.wxss\`
- Modify: \`wxapp/pages/orders/index.wxml\`, \`wxapp/pages/orders/index.wxss\`
- Modify: \`wxapp/pages/order-detail/index.js\`, \`wxapp/pages/order-detail/index.wxml\`, \`wxapp/pages/order-detail/index.wxss\`
- Modify: \`tests/test_wxapp.py\`

**Interfaces:**
- Consumes: \`api.request(path, { method, data })\`, \`orderCache.putOrder(order)\`, checkout state with \`order\`, and the pay API from Task 2.
- Produces: \`pages/payment/index\`, cart navigation to payment, status badges, and \`continuePayment()\` from order details.

- [ ] **Step 1: Write failing Mini Program static contract tests**

\`\`\`python
def test_mini_program_registers_demo_payment_page_and_checkout_navigation():
    config = json.loads(read("app.json"))
    assert "pages/payment/index" in config["pages"]
    source = read("pages/cart/index.js")
    assert "checkout_token" in source
    assert "pages/payment/index?orderNumber=" in source


def test_payment_page_reads_order_then_submits_server_controlled_payment():
    source = read("pages/payment/index.js")
    template = read("pages/payment/index.wxml")
    assert "/api/orders/" in source
    assert "/pay" in source
    assert "payment_method" in source
    assert "total_cents" not in source
    assert "演示支付，不会产生真实扣款" in template


def test_order_pages_expose_payment_status_and_pending_navigation():
    detail_source = read("pages/order-detail/index.js")
    detail_template = read("pages/order-detail/index.wxml")
    orders_template = read("pages/orders/index.wxml")
    assert "continuePayment" in detail_source
    assert "payment_status_display" in detail_template
    assert "payment_status_display" in orders_template
\`\`\`

- [ ] **Step 2: Run Mini Program tests to verify they fail**

Run: \`pytest tests/test_wxapp.py -k "payment" -v\`

Expected: FAIL because the payment page and payment-state UI do not exist.

- [ ] **Step 3: Register the page and route checkout to it**

Insert \`pages/payment/index\` after \`pages/cart/index\` in \`wxapp/app.json\`. Add a local token helper in the cart page and preserve its current mutation cleanup behavior:

\`\`\`javascript
checkout() {
  if (this.data.mutationBusy) return Promise.resolve();
  this.checkoutToken = this.checkoutToken
    || "checkout-" + Date.now() + "-" + Math.random().toString(16).slice(2);
  return api.request("/api/checkout", {
    method: "POST",
    data: { checkout_token: this.checkoutToken },
  }).then((payload) => {
    const order = payload.order;
    this.checkoutToken = null;
    orderCache.putOrder(order);
    wx.navigateTo({
      url: "/pages/payment/index?orderNumber=" + encodeURIComponent(order.order_number),
    });
  });
}
\`\`\`

Do not pass the amount or cart items through the route URL.

- [ ] **Step 4: Implement the payment page**

Create a page that reads only \`orderNumber\` from its route, fetches the latest order before rendering, and uses the server's amount. Its payment transition is:

\`\`\`javascript
submitPayment() {
  const order = this.data.order;
  if (!order || order.payment_status === "paid" || this.data.submitting) return;
  this.setData({ submitting: true, error: "" });
  api.request("/api/orders/" + encodeURIComponent(order.order_number) + "/pay", {
    method: "POST",
    data: { payment_method: this.data.selectedMethod },
  }).then((payload) => {
    const paidOrder = payload.order;
    orderCache.putOrder(paidOrder);
    this.setData({ order: paidOrder, success: true });
  }).catch((error) => {
    this.setData({ error: error.message || "付款请求失败，可重试" });
  }).finally(() => {
    this.setData({ submitting: false });
  });
}
\`\`\`

Render two payment method controls, server order number and amount, the demo-only statement, a retryable error message, and an action that opens order detail. Disable only while submitting or when the server reports the order already paid.

- [ ] **Step 5: Add payment status to orders and order detail**

In orders WXML render \`{{item.payment_status_display}}\` next to the total. In order detail render rows for payment status, method, payment time, and payment number only where the returned value is present. Add this method:

\`\`\`javascript
continuePayment() {
  const order = this.data.order;
  if (!order || order.payment_status !== "pending") return;
  wx.navigateTo({
    url: "/pages/payment/index?orderNumber=" + encodeURIComponent(order.order_number),
  });
}
\`\`\`

Render one \`继续付款\` command only when \`payment_status === 'pending'\`. Each successful load and payment response must call \`orderCache.putOrder(order)\` so history has the current server state.

- [ ] **Step 6: Run Mini Program tests**

Run: \`pytest tests/test_wxapp.py -v\`

Expected: PASS, including the page-tree test updated for the new payment page.

- [ ] **Step 7: Commit**

\`\`\`bash
git add wxapp tests/test_wxapp.py
git commit -m "feat: add mini program demo payment"
\`\`\`

## Task 5: Integrate, Verify, and Document the Demo Run

**Files:**
- Modify: \`README.md\` only if its feature list says all checkout orders immediately complete.
- Modify: \`docs/wechat-mini-program-setup.md\` only if it documents checkout without payment.
- Modify: \`tests/test_app.py\`, \`tests/test_database.py\`, \`tests/test_wxapp.py\`, and \`tests/browser_dashboard.cjs\` only for an integrated regression found in this task.

**Interfaces:**
- Consumes: all payment contracts from Tasks 1 through 4.
- Produces: verified operation instructions and a regression-tested local demo.

- [ ] **Step 1: Add a restart-persistence API regression test**

\`\`\`python
def test_paid_order_survives_restart_and_is_consistent_in_state_and_detail(tmp_path):
    database_path = tmp_path / "payment-restart.db"
    app = create_app({"TESTING": True, "DATABASE_PATH": database_path})
    client = app.test_client()
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    order = client.post(
        "/api/checkout", json={"checkout_token": "restart-token"}
    ).get_json()["order"]
    client.post(
        f"/api/orders/{order['order_number']}/pay",
        json={"payment_method": "wechat_demo"},
    )
    cleanup_app(app)

    restarted = create_app({"TESTING": True, "DATABASE_PATH": database_path})
    restarted_client = restarted.test_client()
    detail = restarted_client.get(
        f"/api/orders/{order['order_number']}"
    ).get_json()["order"]
    state_order = restarted_client.get("/api/state").get_json()["orders"][0]

    assert detail["payment_status"] == "paid"
    assert detail["payment_number"] == state_order["payment_number"]
    cleanup_app(restarted)
\`\`\`

- [ ] **Step 2: Run the restart test**

Run: \`pytest tests/test_app.py::test_paid_order_survives_restart_and_is_consistent_in_state_and_detail -v\`

Expected: PASS.

- [ ] **Step 3: Run full automated verification**

Run: \`pytest -q\`

Expected: PASS with no regression in serial, camera, video, QR, voice, database, Flask, or Mini Program tests.

Run: \`node tests/browser_dashboard.cjs\`

Expected: PASS with no console error and a completed desktop checkout-to-paid flow.

- [ ] **Step 4: Perform manual local acceptance**

1. Start the existing Flask command that serves \`http://127.0.0.1:5000\`.
2. Use normal K230 recognition or the existing HTTP simulator to add one product.
3. Verify video and device state are unchanged, then click \`确认下单\`.
4. Verify the dialog says it is a demo, uses the server total, and supports both payment choices.
5. Close the dialog, then continue payment from the pending order.
6. Complete payment and verify one payment number in dashboard history, \`/api/orders/<order_number>\`, and \`/api/state\`.
7. In WeChat Developer Tools, use the existing computer-server URL and repeat the cart-to-payment flow; verify the paid order detail matches the dashboard.

- [ ] **Step 5: Update documentation only where behavior changed**

Add the following competition demo explanation, and do not add credentials, hotspot details, or real-payment instructions:

\`\`\`markdown
付款功能为本地演示模拟支付：选择微信支付或支付宝并点击“模拟支付成功”仅更新本机 SQLite 中的订单状态，不会产生真实扣款，也不需要商户号或网络支付配置。
\`\`\`

- [ ] **Step 6: Commit final verification and documentation changes**

\`\`\`bash
git add README.md docs/wechat-mini-program-setup.md tests/test_app.py tests/test_database.py tests/test_wxapp.py tests/browser_dashboard.cjs
git commit -m "test: verify demo payment workflow"
\`\`\`

## Plan Self-Review

### Spec coverage

- Pending and paid order persistence, legacy migration, amount snapshots, and idempotency are in Task 1.
- Runtime locking, request validation, error codes, and voice checkout compatibility are in Task 2.
- The web payment dialog, pending-order continuation, demo disclaimer, and responsive layout are in Task 3.
- The Mini Program payment page, order details, cache updates, and status badges are in Task 4.
- Restart behavior, documentation, full automated regression, and manual competition run are in Task 5.

### Placeholder scan

No \`TBD\`, \`TODO\`, deferred implementation, generic error-handling directive, or unspecified test remains in this plan.

### Type consistency

- Checkout uses \`checkout_token\` from both clients through Flask runtime to \`Database.checkout(checkout_token)\`.
- Payment uses \`payment_method\` from both clients through Flask runtime to \`Database.pay_order(order_number, payment_method)\`.
- All clients consume the same server order fields and use \`payment_status\` as the state-machine value.
\`\`\`
\`\`\`
\`\`\`
