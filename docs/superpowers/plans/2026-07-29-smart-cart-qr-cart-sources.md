# Smart Cart QR And Cart Sources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add QR-only products with stable SKUs while keeping YOLO snapshots authoritative only for visual quantities.

**Architecture:** Migrate the active cart to separate `vision_quantity` and `qr_quantity`, validate `SCART:<sku>` in a focused host module, and send deduplicated QR events from a throttled K230 scanner. The host merges sources for totals and orders; visual snapshots can never erase QR quantities.

**Tech Stack:** SQLite, Python 3, Flask, pyserial JSON Lines, CanMV `image.find_qrcodes()`, vanilla JavaScript/CSS, pytest, Playwright.

## Global Constraints

- This plan starts only after the preview transport hardware gate passes.
- Existing 32 COCO labels remain the complete `SHOPPING_LABELS`; do not add `tablet`, `milk`, `tissue`, `chips`, or `pen` to YOLO labels.
- QR payload is exactly `SCART:<four decimal digit SKU>`; names and prices always come from SQLite.
- QR runs no more than once per 1000 ms and sends no more than four new events per scan.
- A continuously visible payload adds once and unlocks only after two consecutive absent scans.
- Visual snapshots modify only `vision_quantity`; QR events and QR removal modify only `qr_quantity`.
- Historical `orders` and `order_items` must survive schema v2 migration unchanged.
- Device QR exceptions must not terminate YOLO, LCD, preview, or heartbeat.
- Preserve existing working-tree changes and stage only task files after reviewing diffs.

## File Structure

- Create `qr_codes.py`: payload parsing and host-side 1500 ms duplicate suppression.
- Create `tests/test_qr_codes.py`: pure QR protocol tests.
- Modify `database.py`: schema v2 migration, stable SKUs, recognition mode, source-aware cart methods.
- Modify `app.py`: QR serial messages, QR runtime state, remove-QR API, mode rules.
- Modify `device/canmv_smart_cart.py`: QR latch, channel-1 scanner, shared preview capture, isolated scheduler.
- Modify `static/app.js`, `templates/index.html`, and `static/style.css`: source labels, QR remove control, QR telemetry.
- Modify database, serial, Flask, device AST, and browser tests.
- Modify `README.md`: QR generation and demonstration instructions.

---

### Task 1: Schema V2 And Stable Product SKUs

**Files:**
- Modify: `database.py:5-310`
- Test: `tests/test_database.py`

**Interfaces:**
- Produces: schema v2 `products(sku, recognition_mode)` and `cart_items(vision_quantity, qr_quantity)`.
- Produces: `get_product_by_sku(sku)`, `add_qr_item(sku, quantity=1)`, and `remove_qr_item(product_id, quantity=1)`.
- Preserves: `sync_cart_snapshot(items)`, `get_cart()`, `checkout()`, `list_orders()`.

- [ ] **Step 1: Write migration, source merge, and order preservation tests**

```python
import sqlite3


def create_legacy_database(path):
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE products (
                id INTEGER PRIMARY KEY,
                recognition_label TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                price_cents INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE cart_items (
                product_id INTEGER PRIMARY KEY REFERENCES products(id),
                quantity INTEGER NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                order_number TEXT NOT NULL UNIQUE,
                total_cents INTEGER NOT NULL,
                item_count INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE order_items (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                recognition_label TEXT NOT NULL,
                name TEXT NOT NULL,
                unit_price_cents INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                subtotal_cents INTEGER NOT NULL
            );
            INSERT INTO products(id, recognition_label, name, price_cents) VALUES (1, 'apple', '苹果', 350);
            INSERT INTO cart_items(product_id, quantity) VALUES (1, 2);
            INSERT INTO orders(id, order_number, total_cents, item_count) VALUES (1, 'SC-LEGACY', 350, 1);
            INSERT INTO order_items(order_id, product_id, recognition_label, name, unit_price_cents, quantity, subtotal_cents)
            VALUES (1, 1, 'apple', '苹果', 350, 1, 350);
        """)


def test_initialize_migrates_v1_cart_and_preserves_orders(tmp_path):
    path = tmp_path / "legacy.db"
    create_legacy_database(path)
    db = Database(path)
    db.initialize()

    cart = db.get_cart()
    assert cart["items"][0]["vision_quantity"] == 2
    assert cart["items"][0]["qr_quantity"] == 0
    assert db.list_orders(10)[0]["order_number"] == "SC-LEGACY"
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2


def test_visual_snapshot_does_not_delete_qr_quantity(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    tablet = db.add_qr_item("9001")
    assert tablet["cart"]["total_cents"] == 249900

    db.sync_cart_snapshot({"apple": 1})
    cart = db.get_cart()
    by_sku = {item["sku"]: item for item in cart["items"]}
    assert by_sku["9001"]["qr_quantity"] == 1
    assert by_sku["1001"]["vision_quantity"] == 1

    db.sync_cart_snapshot({})
    assert db.get_cart()["items"] == [by_sku["9001"]]


def test_qr_remove_cannot_remove_visual_quantity(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    apple = db.get_product_by_label("apple")
    with pytest.raises(ValueError, match="请将商品移出摄像头范围"):
        db.remove_qr_item(apple["id"], 1)


def test_catalog_keeps_32_visual_labels_and_adds_five_qr_products(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    products = db.list_products()
    assert len([item for item in products if item["recognition_mode"] == "vision"]) == 32
    assert len([item for item in products if item["recognition_mode"] == "qr"]) == 5
    tablet = db.get_product_by_sku("9001")
    assert tablet["recognition_label"] == "tablet"
    assert tablet["recognition_mode"] == "qr"
```

- [ ] **Step 2: Run database tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_database.py -q -p no:cacheprovider`

Expected: FAIL because SKU, recognition mode, source quantities, and migration helpers are absent.

- [ ] **Step 3: Define the stable catalog and schema version**

```python
SCHEMA_VERSION = 2
VISION_PRODUCTS = tuple(
    (str(1001 + index), label, name, price, "vision")
    for index, (label, name, price) in enumerate((
        ("apple", "苹果", 350),
        ("banana", "香蕉", 250),
        ("orange", "橙子", 400),
        ("bottle", "矿泉水/瓶装饮料", 500),
        ("cup", "杯装饮料", 450),
        ("sandwich", "三明治", 1200),
        ("pizza", "披萨", 1800),
        ("donut", "甜甜圈", 800),
        ("cake", "蛋糕", 2200),
        ("wine glass", "红酒杯", 1200),
        ("bowl", "碗", 800),
        ("broccoli", "西兰花", 650),
        ("carrot", "胡萝卜", 300),
        ("hot dog", "热狗", 1000),
        ("toothbrush", "牙刷", 600),
        ("book", "书本", 2800),
        ("cell phone", "手机", 299900),
        ("laptop", "笔记本电脑", 599900),
        ("mouse", "鼠标", 5900),
        ("keyboard", "键盘", 12900),
        ("remote", "遥控器", 3900),
        ("backpack", "双肩包", 8900),
        ("handbag", "手提包", 15900),
        ("umbrella", "雨伞", 3900),
        ("suitcase", "行李箱", 29900),
        ("fork", "叉子", 800),
        ("knife", "餐刀", 1200),
        ("spoon", "勺子", 800),
        ("scissors", "剪刀", 1500),
        ("clock", "时钟", 5900),
        ("sports ball", "运动球", 7900),
        ("teddy bear", "玩具熊", 6900),
    ))
)
QR_PRODUCTS = (
    ("9001", "tablet", "平板电脑", 249900, "qr"),
    ("9002", "boxed milk", "盒装牛奶", 550, "qr"),
    ("9003", "tissue", "纸巾", 450, "qr"),
    ("9004", "potato chips", "袋装薯片", 800, "qr"),
    ("9005", "gel pen", "中性笔", 250, "qr"),
)
DEFAULT_PRODUCTS = VISION_PRODUCTS + QR_PRODUCTS
```

- [ ] **Step 4: Implement transactional v1-to-v2 migration**

```python
def _schema_version(self, connection):
    return connection.execute("PRAGMA user_version").fetchone()[0]


def _table_exists(self, connection, name):
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone() is not None


def _create_schema_v2(self, connection):
    connection.executescript("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT NOT NULL UNIQUE,
            recognition_label TEXT NOT NULL UNIQUE,
            recognition_mode TEXT NOT NULL CHECK(recognition_mode IN ('vision', 'qr')),
            name TEXT NOT NULL,
            price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE cart_items (
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            vision_quantity INTEGER NOT NULL DEFAULT 0 CHECK(vision_quantity >= 0),
            qr_quantity INTEGER NOT NULL DEFAULT 0 CHECK(qr_quantity >= 0),
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK(vision_quantity + qr_quantity > 0)
        );
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            order_number TEXT NOT NULL UNIQUE,
            total_cents INTEGER NOT NULL,
            item_count INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL,
            recognition_label TEXT NOT NULL,
            name TEXT NOT NULL,
            unit_price_cents INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            subtotal_cents INTEGER NOT NULL
        );
    """)


def initialize(self):
    with self._connect() as connection:
        if not self._table_exists(connection, "products"):
            self._create_schema_v2(connection)
            connection.execute("PRAGMA user_version = 2")
        elif self._schema_version(connection) < 2:
            self._migrate_v1_to_v2(connection)
        connection.executemany("""
            INSERT OR IGNORE INTO products(
                sku, recognition_label, name, price_cents, recognition_mode
            ) VALUES (?, ?, ?, ?, ?)
        """, DEFAULT_PRODUCTS)


def _migrate_v1_to_v2(self, connection):
    connection.execute("PRAGMA foreign_keys = OFF")
    old_cart = connection.execute(
        "SELECT product_id, quantity, updated_at FROM cart_items"
    ).fetchall()
    old_products = connection.execute(
        "SELECT id, recognition_label, name, price_cents, active FROM products ORDER BY id"
    ).fetchall()
    sku_by_label = {label: sku for sku, label, _name, _price, _mode in DEFAULT_PRODUCTS}

    try:
        connection.executescript("""
            BEGIN IMMEDIATE;
            ALTER TABLE products RENAME TO products_v1;
            ALTER TABLE cart_items RENAME TO cart_items_v1;
            CREATE TABLE products (
                id INTEGER PRIMARY KEY,
                sku TEXT NOT NULL UNIQUE,
                recognition_label TEXT NOT NULL UNIQUE,
                recognition_mode TEXT NOT NULL CHECK(recognition_mode IN ('vision', 'qr')),
                name TEXT NOT NULL,
                price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE cart_items (
                product_id INTEGER PRIMARY KEY REFERENCES products(id),
                vision_quantity INTEGER NOT NULL DEFAULT 0 CHECK(vision_quantity >= 0),
                qr_quantity INTEGER NOT NULL DEFAULT 0 CHECK(qr_quantity >= 0),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CHECK(vision_quantity + qr_quantity > 0)
            );
        """)
        for row in old_products:
            sku = sku_by_label.get(row["recognition_label"], f"8{row['id']:03d}")
            connection.execute(
                "INSERT INTO products(id, sku, recognition_label, recognition_mode, name, price_cents, active) VALUES (?, ?, ?, 'vision', ?, ?, ?)",
                (row["id"], sku, row["recognition_label"], row["name"], row["price_cents"], row["active"]),
            )
        for row in old_cart:
            connection.execute(
                "INSERT INTO cart_items(product_id, vision_quantity, qr_quantity, updated_at) VALUES (?, ?, 0, ?)",
                (row["product_id"], row["quantity"], row["updated_at"]),
            )
        connection.execute("DROP TABLE cart_items_v1")
        connection.execute("DROP TABLE products_v1")
        connection.execute("PRAGMA user_version = 2")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")
```

Fresh databases create v2 directly. Insert every missing `DEFAULT_PRODUCTS` row by SKU without overwriting an operator-modified price on later starts.

- [ ] **Step 5: Implement source-aware cart writes and reads**

```python
def add_qr_item(self, sku, quantity=1):
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise ValueError("quantity must be a positive integer")
    with self._connect() as connection:
        product = connection.execute(
            "SELECT id FROM products WHERE sku = ? AND active = 1 AND recognition_mode = 'qr'",
            (str(sku),),
        ).fetchone()
        if product is None:
            raise ValueError("二维码商品不存在或未启用")
        connection.execute("""
            INSERT INTO cart_items(product_id, vision_quantity, qr_quantity, updated_at)
            VALUES (?, 0, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(product_id) DO UPDATE SET
                qr_quantity = cart_items.qr_quantity + excluded.qr_quantity,
                updated_at = CURRENT_TIMESTAMP
        """, (product["id"], quantity))
        return {"cart": self._get_cart(connection), "product": self._get_product(connection, product["id"])}


def remove_qr_item(self, product_id, quantity=1):
    with self._connect() as connection:
        row = connection.execute(
            "SELECT qr_quantity FROM cart_items WHERE product_id = ?", (product_id,)
        ).fetchone()
        if row is None or row["qr_quantity"] <= 0:
            raise ValueError("该商品由视觉识别，请将商品移出摄像头范围")
        connection.execute(
            "UPDATE cart_items SET qr_quantity = MAX(0, qr_quantity - ?), updated_at = CURRENT_TIMESTAMP WHERE product_id = ?",
            (quantity, product_id),
        )
        connection.execute(
            "DELETE FROM cart_items WHERE product_id = ? AND vision_quantity + qr_quantity = 0",
            (product_id,),
        )
        return self._get_cart(connection)


def get_product_by_sku(self, sku):
    with self._connect() as connection:
        row = connection.execute(
            "SELECT id, sku, recognition_label, recognition_mode, name, price_cents, active FROM products WHERE sku = ?",
            (str(sku),),
        ).fetchone()
        return self._product_dict(row) if row else None


def _get_product(self, connection, product_id):
    row = connection.execute(
        "SELECT id, sku, recognition_label, recognition_mode, name, price_cents, active FROM products WHERE id = ?",
        (product_id,),
    ).fetchone()
    return self._product_dict(row) if row else None
```

Build `product_by_label` only from active `recognition_mode='vision'` rows. Replace only visual quantities:

```python
connection.execute("UPDATE cart_items SET vision_quantity = 0, updated_at = CURRENT_TIMESTAMP")
for label, quantity in snapshot.items():
    if quantity <= 0:
        continue
    product = product_by_label[label]
    connection.execute("""
        INSERT INTO cart_items(product_id, vision_quantity, qr_quantity, updated_at)
        VALUES (?, ?, 0, CURRENT_TIMESTAMP)
        ON CONFLICT(product_id) DO UPDATE SET
            vision_quantity = excluded.vision_quantity,
            updated_at = CURRENT_TIMESTAMP
    """, (product["id"], quantity))
connection.execute("DELETE FROM cart_items WHERE vision_quantity + qr_quantity = 0")
```

Rewrite `_get_cart()` to select both source columns and calculate `quantity = vision_quantity + qr_quantity`; include `sku`, `vision_quantity`, and `qr_quantity` in every item dictionary.

- [ ] **Step 6: Run database regression tests and commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_database.py -q -p no:cacheprovider`

Expected: all database tests PASS, including old order preservation and checkout aggregation.

```powershell
git add database.py tests/test_database.py
git commit -m "feat: separate visual and QR cart quantities"
```

---

### Task 2: Host QR Protocol, Idempotency, And Runtime API

**Files:**
- Create: `qr_codes.py`
- Create: `tests/test_qr_codes.py`
- Modify: `app.py:37-187,284-357,422-619`
- Test: `tests/test_serial.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Produces: `parse_qr_payload(payload) -> str`, `RecentQrEvents.accept(port, payload) -> bool`.
- Produces: `CartRuntime.process_qr_event(payload, port) -> dict` and `remove_qr_item(product_id, quantity) -> dict`.
- Produces: `POST /api/cart/items/<product_id>/remove-qr` body `{"quantity":1}`.

- [ ] **Step 1: Write failing pure QR tests**

```python
@pytest.mark.parametrize("payload", ["", "SCART:", "SCART:ABC", "SCART:123", "scart:9001", "SCART:90010"])
def test_parse_qr_payload_rejects_invalid_values(payload):
    with pytest.raises(QrCodeError):
        parse_qr_payload(payload)


def test_recent_qr_events_suppresses_same_port_and_payload_for_1500_ms():
    clock = FakeClock()
    events = RecentQrEvents(clock=clock, ttl_seconds=1.5)
    assert events.accept("COM3", "SCART:9001") is True
    assert events.accept("COM3", "SCART:9001") is False
    assert events.accept("COM4", "SCART:9001") is True
    clock.advance(1.51)
    assert events.accept("COM3", "SCART:9001") is True
```

- [ ] **Step 2: Run tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_qr_codes.py -q -p no:cacheprovider`

Expected: FAIL because `qr_codes.py` does not exist.

- [ ] **Step 3: Implement the focused QR module**

```python
import re
import threading
import time

QR_PATTERN = re.compile(r"^SCART:(\d{4})$")


class QrCodeError(ValueError):
    pass


def parse_qr_payload(payload):
    if not isinstance(payload, str):
        raise QrCodeError("QR payload must be text")
    match = QR_PATTERN.fullmatch(payload.strip())
    if match is None:
        raise QrCodeError("QR payload must match SCART:<four digit SKU>")
    return match.group(1)


class RecentQrEvents:
    def __init__(self, clock=time.monotonic, ttl_seconds=1.5):
        self.clock = clock
        self.ttl_seconds = float(ttl_seconds)
        self._seen = {}
        self._lock = threading.Lock()

    def accept(self, port, payload):
        now = self.clock()
        key = (str(port or ""), payload)
        with self._lock:
            self._seen = {item: seen_at for item, seen_at in self._seen.items() if now - seen_at < self.ttl_seconds}
            if key in self._seen:
                return False
            self._seen[key] = now
            return True
```

- [ ] **Step 4: Add serial parsing and runtime behavior tests**

```python
def test_serial_reader_routes_qr_event_to_runtime():
    runtime = FakeRuntime()
    runtime.qr_events = []
    runtime.process_qr_event = lambda payload, port=None: runtime.qr_events.append((payload, port))
    line = b'{"type":"qr_event","payload":"SCART:9001"}\n'
    reader = SerialSnapshotReader(runtime, port="COM9", reconnect_delay=0.01)
    connection = ScriptedThenIdleConnection([line], reader.stop_event)
    reader.serial_factory = lambda *args, **kwargs: connection
    reader.start()
    assert wait_until(lambda: runtime.qr_events)
    reader.stop()
    assert runtime.qr_events == [("SCART:9001", "COM9")]


def test_runtime_suppresses_duplicate_qr_event(client):
    runtime = client.application.extensions["cart_runtime"]
    runtime.process_qr_event("SCART:9001", port="COM3")
    runtime.process_qr_event("SCART:9001", port="COM3")
    state = client.get("/api/state").get_json()
    assert state["cart"]["item_count"] == 1
    assert state["qr"]["last_sku"] == "9001"


def test_remove_qr_api_rejects_visual_only_product(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    apple_id = client.get("/api/products").get_json()["products"][0]["id"]
    response = client.post(f"/api/cart/items/{apple_id}/remove-qr", json={"quantity": 1})
    assert response.status_code == 409
    assert "移出摄像头" in response.get_json()["error"]
```

- [ ] **Step 5: Implement QR event routing and remove API**

```python
def parse_qr_event_line(line):
    text = line.decode("utf-8") if isinstance(line, bytes) else line
    payload = json.loads(text)
    if payload.get("type") != "qr_event" or not isinstance(payload.get("payload"), str):
        raise ValueError("invalid QR event")
    return payload["payload"]


def process_qr_event(self, payload, port=None):
    with self.lock:
        sku = parse_qr_payload(payload)
        if self.mode == "awaiting_clear":
            return self._state_payload(ignored=True)
        if not self.qr_events.accept(port, payload):
            return self._state_payload(ignored=True)
        result = self.database.add_qr_item(sku)
        self.qr.update({"available": True, "last_sku": sku, "last_result": result["product"]["name"], "error": None})
        self.message = f"已扫码加入{result['product']['name']}。"
        return self._state_payload()


def remove_qr_item(self, product_id, quantity=1):
    with self.lock:
        cart = self.database.remove_qr_item(product_id, quantity)
        self.message = "已移除二维码商品。"
        return self._state_payload(cart=cart)


def record_qr_error(self, message):
    with self.lock:
        self.qr.update({"available": False, "error": str(message)})
        return dict(self.qr)


@app.post("/api/cart/items/<int:product_id>/remove-qr")
def api_remove_qr_item(product_id):
    payload = request.get_json(silent=True) or {}
    quantity = payload.get("quantity", 1)
    try:
        result = runtime.remove_qr_item(product_id, quantity)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 409
    return jsonify(add_server_identity(result))
```

Allow `_state_payload(cart=None)` to use the supplied cart or call `database.get_cart()`. Initialize `runtime.qr`, include it in `_state_payload()`, route `message_type == "qr_event"` in `SerialSnapshotReader`, and call `record_qr_error()` for `qr_error` without altering `device.connected`. Update `clear_cart()` and `checkout()` so a non-empty `last_snapshot` enters `awaiting_clear`, while an already empty visual snapshot returns directly to `shopping`.

- [ ] **Step 6: Run host QR tests and commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_qr_codes.py tests\test_serial.py tests\test_app.py tests\test_database.py -q -p no:cacheprovider`

Expected: all selected tests PASS.

```powershell
git add qr_codes.py app.py tests/test_qr_codes.py tests/test_serial.py tests/test_app.py
git commit -m "feat: process idempotent QR product events"
```

---

### Task 3: K230 QR Latch And Isolated Low-Rate Scanner

**Files:**
- Modify: `device/canmv_smart_cart.py`
- Test: `tests/test_snapshot_stabilizer.py`

**Interfaces:**
- Produces: `QrVisibilityLatch.update(payloads) -> list[str]`, `decode_qr_payloads(preview) -> list[str]`.
- Consumes: channel-1 image shared with the due browser preview.

- [ ] **Step 1: Write failing pure QR latch tests**

```python
def load_device_qr_api():
    source = Path(__file__).parents[1].joinpath("device", "canmv_smart_cart.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    selected = []
    wanted = {"QR_SCAN_INTERVAL_MS", "QR_MAX_EVENTS_PER_SCAN", "QR_MISSING_SCANS"}
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in wanted for target in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "QrVisibilityLatch":
            selected.append(node)
    namespace = {}
    exec(compile(ast.Module(body=selected, type_ignores=[]), "canmv_smart_cart.py", "exec"), namespace)
    return namespace


def test_qr_latch_adds_once_and_rearms_after_two_absent_scans():
    latch = load_device_qr_api()["QrVisibilityLatch"](missing_scans=2, max_events=4)
    assert latch.update(["SCART:9001"]) == ["SCART:9001"]
    assert latch.update(["SCART:9001"]) == []
    assert latch.update([]) == []
    assert latch.update(["SCART:9001"]) == []
    assert latch.update([]) == []
    assert latch.update([]) == []
    assert latch.update(["SCART:9001"]) == ["SCART:9001"]


def test_qr_latch_caps_new_events_per_scan():
    latch = load_device_qr_api()["QrVisibilityLatch"](max_events=4)
    assert len(latch.update([f"SCART:900{index}" for index in range(1, 6)])) == 4
```

- [ ] **Step 2: Run device tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py -q -p no:cacheprovider`

Expected: FAIL because the QR latch and scanner do not exist.

- [ ] **Step 3: Implement the pure visibility latch**

```python
QR_SCAN_INTERVAL_MS = 1000
QR_MAX_EVENTS_PER_SCAN = 4
QR_MISSING_SCANS = 2


class QrVisibilityLatch:
    def __init__(self, missing_scans=2, max_events=4):
        self.missing_scans = missing_scans
        self.max_events = max_events
        self.locked = set()
        self.missing = {}

    def update(self, payloads):
        visible = {payload for payload in payloads if isinstance(payload, str) and payload}
        newly_visible = sorted(visible - self.locked)[:self.max_events]
        self.locked.update(visible)
        for payload in list(self.locked):
            if payload in visible:
                self.missing[payload] = 0
                continue
            missed = self.missing.get(payload, 0) + 1
            if missed >= self.missing_scans:
                self.locked.remove(payload)
                self.missing.pop(payload, None)
            else:
                self.missing[payload] = missed
        return newly_visible
```

- [ ] **Step 4: Add a non-fatal QR decoder and shared channel-1 capture**

```python
def decode_qr_payloads(preview):
    grayscale = preview.to_grayscale(copy=True)
    try:
        return [code.payload() for code in grayscale.find_qrcodes()]
    finally:
        del grayscale


def capture_preview_image(pipeline):
    return pipeline.sensor.snapshot(chn=CAM_CHN_ID_1)


def encode_camera_preview(preview, quality):
    return extract_jpeg_bytes(preview.compress(quality=quality))
```

The first CanMV IDE run must execute this exact path and capture the traceback. If the installed firmware rejects `to_grayscale(copy=True)`, stop before writing `/sdcard/main.py`; use the firmware's documented equivalent conversion signature and update the AST/behavior test in the same commit.

- [ ] **Step 5: Schedule QR and preview from one captured image**

```python
qr_latch = QrVisibilityLatch()
qr_ready = False
last_qr_scan_ms = time.ticks_add(time.ticks_ms(), -QR_SCAN_INTERVAL_MS)

now_ms = time.ticks_ms()
qr_due = time.ticks_diff(now_ms, last_qr_scan_ms) >= QR_SCAN_INTERVAL_MS
camera_due = time.ticks_diff(now_ms, last_camera_frame_ms) >= CAMERA_FRAME_INTERVAL_MS
if qr_due or camera_due:
    preview = None
    try:
        preview = capture_preview_image(pl)
    except Exception as preview_exc:
        print(ujson.dumps({"type": "camera_error", "message": str(preview_exc)}))
        flush_standard_output()
        if qr_due:
            qr_ready = False
            print(ujson.dumps({"type": "qr_error", "message": str(preview_exc)}))
            flush_standard_output()
    if preview is not None and qr_due:
        last_qr_scan_ms = now_ms
        try:
            payloads = decode_qr_payloads(preview)
            qr_ready = True
            for payload in qr_latch.update(payloads):
                print(ujson.dumps({"type": "qr_event", "payload": payload}))
                flush_standard_output()
        except Exception as qr_exc:
            qr_ready = False
            print(ujson.dumps({"type": "qr_error", "message": str(qr_exc)}))
            flush_standard_output()
    if preview is not None and camera_due:
        last_camera_frame_ms = now_ms
        started_ms = time.ticks_ms()
        try:
            jpeg_bytes = encode_camera_preview(preview, quality.value)
            if 4 <= len(jpeg_bytes) <= CAMERA_MAX_BYTES:
                write_camera_packet(jpeg_bytes)
            quality.update(time.ticks_diff(time.ticks_ms(), started_ms), len(jpeg_bytes))
        except Exception as camera_exc:
            print(ujson.dumps({"type": "camera_error", "message": str(camera_exc)}))
            flush_standard_output()
    if preview is not None:
        del preview
```

Keep the loop-level outer exception policy unchanged. Send heartbeat `qr_enabled: qr_ready`, so it becomes true only after a decoder scan succeeds.

- [ ] **Step 6: Run static tests, compile, and commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py tests\test_serial.py -q -p no:cacheprovider`

Run: `.venv\Scripts\python.exe -m compileall device\canmv_smart_cart.py`

Expected: tests PASS and compileall exits 0; physical image conversion remains gated by the IDE run.

```powershell
git add device/canmv_smart_cart.py tests/test_snapshot_stabilizer.py
git commit -m "feat: scan QR products on the K230"
```

---

### Task 4: QR Telemetry, Source Labels, And Removal Controls

**Files:**
- Modify: `templates/index.html`
- Modify: `static/app.js`
- Modify: `static/style.css`
- Test: `tests/test_app.py`
- Test: `tests/browser_dashboard.cjs`

**Interfaces:**
- Consumes: cart item `vision_quantity`, `qr_quantity`; state `qr`; remove-QR endpoint.
- Produces: `qr-status`, `qr-last`, source labels, and one accessible minus control for QR quantity.

- [ ] **Step 1: Write failing frontend contract tests**

```python
def test_dashboard_contains_qr_telemetry_and_remove_contract(client):
    html = client.get("/").get_data(as_text=True)
    assert 'id="qr-status"' in html
    assert 'id="qr-last"' in html
    source = Path("static/app.js").read_text(encoding="utf-8")
    assert "remove-qr" in source
    assert "qr_quantity" in source
    assert "视觉识别" in source
    assert "二维码" in source
```

- [ ] **Step 2: Run frontend tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q -p no:cacheprovider`

Expected: FAIL because QR status and source-aware controls are absent.

- [ ] **Step 3: Add QR telemetry markup**

```html
<div class="status-item">
  <span class="status-label">二维码</span>
  <strong id="qr-status" class="status-value">等待扫码</strong>
</div>
<p id="qr-last" class="status-message">暂无二维码记录</p>
```

- [ ] **Step 4: Render source labels and QR removal**

```javascript
async function removeQrItem(productId) {
  const state = await requestJson(`/api/cart/items/${productId}/remove-qr`, {
    method: "POST",
    body: JSON.stringify({ quantity: 1 }),
  });
  renderState(state);
}

products = (productList || []).filter((product) => product.recognition_mode === "vision");

function buildSourceText(item) {
  const sources = [];
  if (Number(item.vision_quantity) > 0) sources.push(`视觉识别 ${item.vision_quantity}`);
  if (Number(item.qr_quantity) > 0) sources.push(`二维码 ${item.qr_quantity}`);
  return sources.join(" / ");
}
```

Replace the existing first assignment inside `renderProducts` with the shown filtered assignment; its current row construction remains unchanged. In `renderCart`, put `buildSourceText(item)` in the secondary line. When `item.qr_quantity > 0`, append a fixed-size `button.tool-button` containing `−`, set the aria label with `` `移除一件${item.name}` ``, and call `removeQrItem(item.product_id)`. In `renderState`, show QR errors independently and never change device or camera classes from QR state.

- [ ] **Step 5: Add source-control styling and browser assertions**

```css
.cart-source {
  color: var(--muted);
  font-size: 12px;
}

.cart-remove-qr {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
}
```

Add Playwright checks that a QR item shows `二维码 1`, clicking its minus button removes it, and a visual-only row has no QR removal button.

- [ ] **Step 6: Run phase-two regression and commit**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-qr-phase -p no:cacheprovider`

Run: `node tests\browser_dashboard.cjs`

Expected: all tests PASS and no mobile/desktop overlap is reported.

```powershell
git add templates/index.html static/app.js static/style.css tests/test_app.py tests/browser_dashboard.cjs
git commit -m "feat: show and remove QR cart sources"
```

---

### Task 5: QR Documentation And Hardware Gate

**Files:**
- Modify: `README.md`

**Interfaces:**
- Produces: printable payload table and exact board acceptance procedure.

- [ ] **Step 1: Document QR payloads and boundaries**

```markdown
| Payload | 商品 | 价格 |
| --- | --- | --- |
| `SCART:9001` | 平板电脑 | ¥2499.00 |
| `SCART:9002` | 盒装牛奶 | ¥5.50 |
| `SCART:9003` | 纸巾 | ¥4.50 |
| `SCART:9004` | 袋装薯片 | ¥8.00 |
| `SCART:9005` | 中性笔 | ¥2.50 |

二维码只用于补充商品。矿泉水、书本、手机和笔记本电脑继续使用
`bottle`、`book`、`cell phone`、`laptop` 视觉标签。
```

- [ ] **Step 2: Run full desktop verification**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-qr-final -p no:cacheprovider`

Run: `.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py qr_codes.py voice.py`

Run: `git diff --check`

Expected: tests PASS; compileall and diff check exit 0.

- [ ] **Step 3: Perform the physical QR checkpoint**

```text
PASS only if: RGB preview and YOLO remain active; one visible QR adds exactly one item;
keeping it visible for ten seconds does not add more; two absent scan periods rearm it;
re-presenting adds one; an empty YOLO snapshot does not delete QR quantity; removing QR
quantity from the webpage works; invalid QR text never changes the cart.
```

If QR conversion raises an exception, retain phase one by setting `QR_ENABLED = False`; do not deploy a crashing script to `/sdcard/main.py`.

- [ ] **Step 4: Commit QR operator documentation**

```powershell
git add README.md
git commit -m "docs: add QR product demonstration guide"
```
