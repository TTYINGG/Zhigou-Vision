# Smart Cart Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个通过 USB 串口接收 CanMV 商品快照、实时计算购物车总价并保存订单的本地 Flask 购物系统。

**Architecture:** CanMV 对连续帧中的检测类别进行计数和稳定判断，然后以 JSON Lines 发送完整商品快照。`app.py` 的串口线程把快照交给运行时状态机，`database.py` 使用 SQLite 事务让购物车与快照一致；浏览器通过 Flask API 轮询并展示设备状态、购物车和订单。

**Tech Stack:** Python 3.10+、Flask、SQLite、pyserial、pytest、原生 HTML/CSS/JavaScript、CanMV MicroPython。

## Global Constraints

- 金额始终使用整数“分”，API 额外提供格式化后的人民币字符串。
- 单机单购物车运行，不实现登录、支付、库存、云端和商品遮挡跟踪。
- COCO `recognition_label` 是商品查询的唯一外部标识。
- 相同完整识别快照连续 5 帧后才由 CanMV 发送。
- 下单后进入 `awaiting_clear`，收到稳定空快照后才恢复 `shopping`。
- Flask 测试不得启动真实串口线程；串口逻辑通过注入和纯函数测试。
- 所有前端资源本地提供，比赛运行不依赖互联网。

---

## File Map

- `database.py`: SQLite 建表、商品种子、购物车快照事务、订单事务和查询。
- `app.py`: Flask 应用工厂、运行时状态机、串口解析与重连线程、HTTP API。
- `templates/index.html`: 浏览器工作台语义结构。
- `static/style.css`: 响应式视觉系统与组件样式。
- `static/app.js`: API 调用、轮询、模拟快照、下单和渲染。
- `static/images/smart-cart-device.png`: 本地设备视觉资源，用于设备状态空白区。
- `device/canmv_smart_cart.py`: 在用户 YOLOv8 程序上增加稳定快照和 USB JSON 输出。
- `tests/test_database.py`: 数据库行为测试。
- `tests/test_app.py`: 状态机和 Flask API 测试。
- `tests/test_serial.py`: 串口行解析和端口选择测试。
- `requirements.txt`: 运行和测试依赖。
- `README.md`: Windows/CanMV 接线、启动和比赛演示步骤。

---

### Task 1: 商品数据库与目录查询

**Files:**
- Create: `database.py`
- Create: `tests/test_database.py`
- Create: `requirements.txt`

**Interfaces:**
- Produces: `Database(path)`, `Database.initialize()`, `Database.list_products()`, `Database.get_product_by_label(label)`。
- Produces: 商品字典字段 `id`, `recognition_label`, `name`, `price_cents`, `price_display`, `active`。

- [ ] **Step 1: 写商品初始化和查询的失败测试**

```python
from database import Database


def test_initialize_seeds_queryable_products(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    apple = db.get_product_by_label("apple")
    assert apple == {
        "id": apple["id"],
        "recognition_label": "apple",
        "name": "苹果",
        "price_cents": 350,
        "price_display": "¥3.50",
        "active": True,
    }
    assert db.get_product_by_label("person") is None
    assert "banana" in {item["recognition_label"] for item in db.list_products()}
```

- [ ] **Step 2: 运行测试并确认因模块缺失而失败**

Run: `python -m pytest tests/test_database.py::test_initialize_seeds_queryable_products -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'database'`。

- [ ] **Step 3: 实现连接、建表、种子和查询**

在 `database.py` 中定义：

```python
import sqlite3
from pathlib import Path

DEFAULT_PRODUCTS = (
    ("apple", "苹果", 350),
    ("banana", "香蕉", 250),
    ("orange", "橙子", 400),
    ("bottle", "瓶装饮料", 500),
    ("cup", "杯装饮料", 450),
    ("sandwich", "三明治", 1200),
    ("pizza", "披萨", 1800),
    ("donut", "甜甜圈", 800),
    ("cake", "蛋糕", 2200),
)


def format_money(cents):
    return f"¥{cents / 100:.2f}"


class Database:
    def __init__(self, path):
        self.path = str(Path(path))

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self):
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY,
                    recognition_label TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS cart_items (
                    product_id INTEGER PRIMARY KEY REFERENCES products(id),
                    quantity INTEGER NOT NULL CHECK(quantity > 0),
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY,
                    order_number TEXT NOT NULL UNIQUE,
                    total_cents INTEGER NOT NULL,
                    item_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS order_items (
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
            connection.executemany(
                "INSERT OR IGNORE INTO products(recognition_label, name, price_cents) VALUES (?, ?, ?)",
                DEFAULT_PRODUCTS,
            )
```

为 `list_products()` 和 `get_product_by_label()` 增加 `_product_dict(row)`，把 `active` 转为布尔值并生成 `price_display`。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/test_database.py -v`

Expected: 1 passed。

- [ ] **Step 5: 提交数据库目录基础**

```bash
git add database.py tests/test_database.py requirements.txt
git commit -m "feat: add product database catalog"
```

`requirements.txt` 内容：

```text
Flask>=3.0,<4
pyserial>=3.5,<4
pytest>=8,<9
```

---

### Task 2: 购物车快照同步与下单事务

**Files:**
- Modify: `database.py`
- Modify: `tests/test_database.py`

**Interfaces:**
- Consumes: `Database._connect()`, `format_money()`。
- Produces: `sync_cart_snapshot(items: Mapping[str, int]) -> dict`，返回 `cart` 和 `unknown_labels`。
- Produces: `get_cart() -> dict`, `clear_cart() -> None`, `checkout() -> dict`, `list_orders(limit=10) -> list[dict]`。

- [ ] **Step 1: 写快照增加、减少、消失和未知标签的失败测试**

```python
def test_snapshot_replaces_cart_counts_and_reports_unknown(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    first = db.sync_cart_snapshot({"apple": 2, "banana": 1, "person": 1})
    assert first["unknown_labels"] == ["person"]
    assert first["cart"]["item_count"] == 3
    assert first["cart"]["total_cents"] == 950

    second = db.sync_cart_snapshot({"apple": 1})
    assert second["cart"]["item_count"] == 1
    assert second["cart"]["total_cents"] == 350
    assert [item["recognition_label"] for item in second["cart"]["items"]] == ["apple"]

    empty = db.sync_cart_snapshot({})
    assert empty["cart"]["items"] == []
    assert empty["cart"]["total_cents"] == 0
```

- [ ] **Step 2: 运行快照测试并确认方法缺失**

Run: `python -m pytest tests/test_database.py::test_snapshot_replaces_cart_counts_and_reports_unknown -v`

Expected: FAIL with `AttributeError: 'Database' object has no attribute 'sync_cart_snapshot'`。

- [ ] **Step 3: 实现原子快照同步和购物车汇总**

`sync_cart_snapshot()` 必须先验证所有数量都是非负整数，再在同一连接事务中查询启用商品、删除不在快照中的行并 UPSERT 正数量。未知标签排序后返回。`get_cart()` 的条目字段固定为：

```python
{
    "product_id": 1,
    "recognition_label": "apple",
    "name": "苹果",
    "unit_price_cents": 350,
    "unit_price_display": "¥3.50",
    "quantity": 2,
    "subtotal_cents": 700,
    "subtotal_display": "¥7.00",
}
```

汇总固定为：

```python
{
    "items": items,
    "item_count": sum(item["quantity"] for item in items),
    "total_cents": sum(item["subtotal_cents"] for item in items),
    "total_display": format_money(total_cents),
}
```

- [ ] **Step 4: 运行测试确认快照行为通过**

Run: `python -m pytest tests/test_database.py -v`

Expected: 2 passed。

- [ ] **Step 5: 写下单事务的失败测试**

```python
import pytest


def test_checkout_snapshots_items_and_clears_cart(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 2, "banana": 1})

    order = db.checkout()

    assert order["order_number"].startswith("SC-")
    assert order["total_cents"] == 950
    assert order["item_count"] == 3
    assert len(order["items"]) == 2
    assert db.get_cart()["items"] == []
    assert db.list_orders(1)[0]["order_number"] == order["order_number"]


def test_checkout_rejects_empty_cart(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    with pytest.raises(ValueError, match="购物车为空"):
        db.checkout()
```

- [ ] **Step 6: 运行下单测试并确认方法缺失**

Run: `python -m pytest tests/test_database.py::test_checkout_snapshots_items_and_clears_cart -v`

Expected: FAIL with `AttributeError`。

- [ ] **Step 7: 实现下单、清空和最近订单**

`checkout()` 在一个事务中读取当前购物车，使用 `datetime.now().strftime("SC-%Y%m%d-%H%M%S-%f")` 生成订单号，写入 `orders` 与 `order_items`，删除 `cart_items`，再返回完整订单字典。购物车为空时在任何写入之前抛出 `ValueError("购物车为空，无法下单")`。

- [ ] **Step 8: 运行数据库测试并提交**

Run: `python -m pytest tests/test_database.py -v`

Expected: 4 passed。

```bash
git add database.py tests/test_database.py
git commit -m "feat: sync cart snapshots and create orders"
```

---

### Task 3: 运行时状态机与 Flask API

**Files:**
- Create: `app.py`
- Create: `tests/test_app.py`

**Interfaces:**
- Consumes: `Database.sync_cart_snapshot()`, `Database.checkout()`, `Database.get_cart()`。
- Produces: `CartRuntime`, `create_app(database_path=None, start_serial=False)`。
- Produces routes: `/`, `/api/state`, `/api/snapshot`, `/api/cart/clear`, `/api/checkout`, `/api/products`, `/api/orders`。

- [ ] **Step 1: 写状态机和 API 失败测试**

```python
import pytest
from app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "cart.db", start_serial=False)
    app.config.update(TESTING=True)
    return app.test_client()


def test_snapshot_checkout_and_wait_for_clear(client):
    response = client.post("/api/snapshot", json={"items": {"apple": 2}})
    assert response.status_code == 200
    assert response.get_json()["cart"]["total_cents"] == 700

    checkout = client.post("/api/checkout")
    assert checkout.status_code == 201
    assert checkout.get_json()["mode"] == "awaiting_clear"

    ignored = client.post("/api/snapshot", json={"items": {"banana": 1}})
    assert ignored.get_json()["ignored"] is True
    assert ignored.get_json()["cart"]["items"] == []

    cleared = client.post("/api/snapshot", json={"items": {}})
    assert cleared.get_json()["mode"] == "shopping"
```

再添加非法数量返回 400、空车下单返回 409、产品与订单列表返回 200 的测试。

- [ ] **Step 2: 运行测试并确认 app 模块缺失**

Run: `python -m pytest tests/test_app.py -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'app'`。

- [ ] **Step 3: 实现 CartRuntime**

核心接口固定为：

```python
class CartRuntime:
    def __init__(self, database):
        self.database = database
        self.mode = "shopping"
        self.device = {
            "connected": False,
            "port": None,
            "last_seen_at": None,
            "last_snapshot": {},
            "error": None,
        }
        self.message = "等待商品识别"
        self.unknown_labels = []
        self.lock = threading.RLock()

    def process_snapshot(self, items, source="serial"):
        if not isinstance(items, dict):
            raise ValueError("items 必须是对象")
        for label, quantity in items.items():
            if not isinstance(label, str) or not label:
                raise ValueError("商品标签必须是非空字符串")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
                raise ValueError("商品数量必须是非负整数")
        with self.lock:
            self.device["last_snapshot"] = dict(items)
            self.device["last_seen_at"] = datetime.now().isoformat(timespec="seconds")
            if self.mode == "awaiting_clear":
                if items:
                    return {"ignored": True, "mode": self.mode, "cart": self.database.get_cart()}
                self.mode = "shopping"
                self.message = "购物车已清空，可以开始下一笔购物"
                return {"ignored": False, "mode": self.mode, "cart": self.database.get_cart()}
            result = self.database.sync_cart_snapshot(items)
            self.unknown_labels = result["unknown_labels"]
            self.message = "购物车已根据识别结果更新"
            return {"ignored": False, "mode": self.mode, **result}

    def checkout(self):
        with self.lock:
            if self.mode != "shopping":
                raise ValueError("当前订单已结算，请先移走商品")
            order = self.database.checkout()
            self.mode = "awaiting_clear"
            self.message = "下单成功，请移走已结算商品"
            return order

    def get_state(self):
        with self.lock:
            return {
                "mode": self.mode,
                "device": dict(self.device),
                "message": self.message,
                "unknown_labels": list(self.unknown_labels),
                "cart": self.database.get_cart(),
                "orders": self.database.list_orders(5),
            }
```

状态修改和数据库调用用 `RLock` 串行化，确保串口线程和 Flask 请求不会同时改购物车。

- [ ] **Step 4: 实现应用工厂和 JSON API**

`create_app()` 初始化数据库和 `CartRuntime`，把运行时对象放入 `app.extensions["cart_runtime"]`。所有 JSON 接口只调用运行时或数据库公开方法；用 `ValueError` 映射 400/409，不把 Python 堆栈返回浏览器。

模块底部仅在直接运行时启动串口并监听局域网：

```python
if __name__ == "__main__":
    app = create_app(start_serial=True)
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
```

- [ ] **Step 5: 运行数据库和 API 测试并提交**

Run: `python -m pytest tests/test_database.py tests/test_app.py -v`

Expected: all tests pass。

```bash
git add app.py tests/test_app.py
git commit -m "feat: add shopping runtime and flask api"
```

---

### Task 4: USB 串口解析与自动重连

**Files:**
- Modify: `app.py`
- Create: `tests/test_serial.py`

**Interfaces:**
- Consumes: `CartRuntime.process_snapshot(items, source="serial")`。
- Produces: `parse_snapshot_line(line: bytes | str) -> dict[str, int]`。
- Produces: `SerialSnapshotReader(runtime, port=None, baudrate=115200, reconnect_delay=2.0)`，具有 `start()`、`stop()`。

- [ ] **Step 1: 写串口解析失败测试**

```python
import pytest
from app import parse_snapshot_line


def test_parse_snapshot_line_accepts_valid_json():
    assert parse_snapshot_line(b'{"type":"snapshot","items":{"apple":2}}\r\n') == {"apple": 2}


@pytest.mark.parametrize("line", [
    b"debug timing: 32ms\n",
    b'{"type":"event","items":{}}\n',
    b'{"type":"snapshot","items":{"apple":-1}}\n',
])
def test_parse_snapshot_line_rejects_invalid_input(line):
    with pytest.raises(ValueError):
        parse_snapshot_line(line)
```

- [ ] **Step 2: 运行解析测试并确认函数缺失**

Run: `python -m pytest tests/test_serial.py -v`

Expected: FAIL with `ImportError`。

- [ ] **Step 3: 实现纯解析函数**

`parse_snapshot_line()` 使用 `json.loads`，要求根对象为字典、`type == "snapshot"`、`items` 为字典、标签为非空字符串、数量为非负整数且布尔值不算整数。错误统一转换为包含原因的 `ValueError`。

- [ ] **Step 4: 写串口读取器的失败测试**

```python
from types import SimpleNamespace
from app import SerialSnapshotReader


class FakeRuntime:
    def __init__(self):
        self.snapshots = []
        self.device_updates = []

    def process_snapshot(self, items, source="serial"):
        self.snapshots.append((items, source))

    def update_device(self, **values):
        self.device_updates.append(values)


def test_explicit_serial_port_has_priority():
    reader = SerialSnapshotReader(FakeRuntime(), port="COM9")
    assert reader._candidate_ports() == ["COM9"]


def test_auto_serial_ports_are_sorted(monkeypatch):
    monkeypatch.setattr(
        "app.list_ports.comports",
        lambda: [SimpleNamespace(device="COM7"), SimpleNamespace(device="COM3")],
    )
    reader = SerialSnapshotReader(FakeRuntime())
    assert reader._candidate_ports() == ["COM3", "COM7"]
```

读取循环通过给 `SerialSnapshotReader` 增加可注入的 `serial_factory` 进行测试。假串口依次返回有效 JSON、调试文本和 `SerialException`；断言仅有效 JSON 写入 `runtime.snapshots`，异常后最后一个设备更新的 `connected` 为 `False`，调用 `stop()` 后线程在 2 秒内结束。

- [ ] **Step 5: 实现 SerialSnapshotReader**

读取器循环逻辑固定为：

```python
while not self.stop_event.is_set():
    for port in self._candidate_ports():
        try:
            with serial.Serial(port, self.baudrate, timeout=1) as connection:
                self.runtime.update_device(connected=True, port=port, error=None)
                while not self.stop_event.is_set():
                    line = connection.readline()
                    if not line:
                        continue
                    try:
                        items = parse_snapshot_line(line)
                    except ValueError:
                        continue
                    self.runtime.process_snapshot(items, source="serial")
        except (OSError, serial.SerialException) as exc:
            self.runtime.update_device(connected=False, port=None, error=str(exc))
    self.stop_event.wait(self.reconnect_delay)
```

`create_app(start_serial=True)` 读取 `SERIAL_PORT` 与 `SERIAL_BAUDRATE`，启动读取器并保存到 `app.extensions["serial_reader"]`。

- [ ] **Step 6: 运行全部后端测试并提交**

Run: `python -m pytest tests -v`

Expected: all tests pass。

```bash
git add app.py tests/test_serial.py
git commit -m "feat: read stable snapshots from usb serial"
```

---

### Task 5: 浏览器购物工作台

**Files:**
- Create: `templates/index.html`
- Create: `static/style.css`
- Create: `static/app.js`
- Create: `static/images/smart-cart-device.png`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: `GET /api/state`, `GET /api/products`, `POST /api/snapshot`, `POST /api/checkout`, `POST /api/cart/clear`。
- Produces: 响应式浏览器页面和无硬件模拟演示。

- [ ] **Step 1: 写首页资源和关键语义的失败测试**

```python
def test_index_contains_competition_dashboard(client):
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "智能视觉购物车" in html
    assert 'id="cart-items"' in html
    assert 'id="total-amount"' in html
    assert 'id="checkout-button"' in html
    assert "/static/style.css" in html
    assert "/static/app.js" in html
```

- [ ] **Step 2: 运行首页测试并确认模板缺失**

Run: `python -m pytest tests/test_app.py::test_index_contains_competition_dashboard -v`

Expected: FAIL with template error or missing expected content。

- [ ] **Step 3: 创建工作台 HTML**

HTML 使用一个顶栏和三列主工作区，不使用嵌套卡片。关键 DOM ID 固定为：

```text
device-status, device-port, runtime-mode, last-snapshot, status-message,
cart-items, empty-cart, item-count, total-amount, checkout-button,
clear-button, product-simulator, recent-orders, toast-region
```

页面引用本地 `/static/images/smart-cart-device.png`，为图片提供准确 `alt` 文本。按钮使用明确中文命令；表格在小屏幕改为可扫描的行布局。

- [ ] **Step 4: 创建视觉样式**

使用白色、炭黑、青绿色状态强调和黄色告警，避免单一蓝紫或大面积渐变。卡片圆角不超过 8px，字距保持 `0`，固定工具按钮尺寸，桌面三列在 `960px` 以下折叠为单列。总价使用紧凑但醒目的数字，不使用超大 hero 字号。

- [ ] **Step 5: 实现前端状态与模拟快照**

`app.js` 定义：

```javascript
const simulatorCounts = new Map();

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "请求失败");
  return data;
}

async function refreshState() {
  renderState(await requestJson("/api/state"));
}

async function sendSimulation() {
  const items = Object.fromEntries(
    [...simulatorCounts.entries()].filter(([, quantity]) => quantity > 0),
  );
  await requestJson("/api/snapshot", {
    method: "POST",
    body: JSON.stringify({ items }),
  });
  await refreshState();
}

async function checkout() {
  const button = document.querySelector("#checkout-button");
  button.disabled = true;
  try {
    await requestJson("/api/checkout", { method: "POST", body: "{}" });
    await refreshState();
  } finally {
    button.disabled = false;
  }
}

async function clearCart() {
  await requestJson("/api/cart/clear", { method: "POST", body: "{}" });
  await refreshState();
}
```

`renderState(state)` 必须直接设置上述固定 DOM ID：设备在线文字、端口、模式、消息、总件数和总金额；清空后用 `replaceChildren()` 重建购物车和订单行。`renderProducts(products)` 为每个产品创建减号按钮、固定宽度数量值和加号按钮，更新 `simulatorCounts` 后调用 `sendSimulation()`。所有用户可见错误写入 `toast-region`，不使用 `alert()`。

初始化时并行加载产品和状态，之后使用 `setInterval(refreshState, 1000)`。请求进行时禁用对应按钮，避免重复下单。

- [ ] **Step 6: 运行测试并进行浏览器视觉检查**

Run: `python -m pytest tests -v`

Expected: all tests pass。

启动：`python app.py`

使用浏览器检查 `http://127.0.0.1:5000` 的 1440x900、1024x768 和 390x844 视口：无文字重叠、表格不溢出、总价稳定、模拟数量调整可用、下单状态清晰、图片非空且比例正确。

- [ ] **Step 7: 提交浏览器界面**

```bash
git add templates/index.html static/style.css static/app.js static/images/smart-cart-device.png tests/test_app.py
git commit -m "feat: add smart cart browser dashboard"
```

---

### Task 6: CanMV 集成、文档与端到端验收

**Files:**
- Create: `device/canmv_smart_cart.py`
- Create: `README.md`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: 用户提供的 `ObjectDetectionApp`、`res = ob_det.run(img)` 和 USB 标准输出。
- Produces: JSON Lines 快照，与 `parse_snapshot_line()` 完全兼容。

- [ ] **Step 1: 在 CanMV 程序中增加稳定器**

设备端定义：

```python
SHOPPING_LABELS = {
    "apple", "banana", "orange", "bottle", "cup",
    "sandwich", "pizza", "donut", "cake"
}


class SnapshotStabilizer:
    def __init__(self, stable_frames=5):
        self.stable_frames = stable_frames
        self.candidate = None
        self.count = 0
        self.last_sent = None

    def update(self, snapshot):
        if snapshot == self.candidate:
            self.count += 1
        else:
            self.candidate = snapshot.copy()
            self.count = 1
        if self.count >= self.stable_frames and snapshot != self.last_sent:
            self.last_sent = snapshot.copy()
            return snapshot
        return None
```

在每次 `res` 推理后统计 `res[1]` 中的类别索引，只保留 `SHOPPING_LABELS`，然后执行：

```python
stable = stabilizer.update(frame_counts)
if stable is not None:
    print(ujson.dumps({"type": "snapshot", "items": stable}))
```

- [ ] **Step 2: 编写运行和配置文档**

`README.md` 必须给出：创建虚拟环境、安装依赖、运行测试、启动 Flask、查找 Windows COM 端口、设置 `SERIAL_PORT`、关闭 CanMV IDE、烧录/启动设备脚本、浏览器访问地址、修改 `DEFAULT_PRODUCTS` 和比赛演示流程。

Windows 示例命令固定为：

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SERIAL_PORT = "COM5"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

- [ ] **Step 3: 增加结算后空快照端到端回归测试**

测试完整执行：模拟 `apple: 2`、确认总价 700 分、下单、非空快照被忽略、空快照解除锁定、下一笔 `banana: 1` 成功进入购物车。

- [ ] **Step 4: 运行最终自动化验证**

Run: `python -m pytest tests -v`

Expected: all tests pass, no warnings or tracebacks。

Run: `python -m compileall app.py database.py`

Expected: both modules compile successfully。

- [ ] **Step 5: 运行无硬件演示验收**

启动 Flask，在浏览器模拟区域依次设置苹果 2 个、香蕉 1 个；验证总件数 3、总价 `¥9.50`。把苹果改为 1、香蕉改为 0；验证总件数 1、总价 `¥3.50`。下单后确认订单号出现、购物车为空、状态为“请移走已结算商品”；发送空快照后状态恢复购物中。

- [ ] **Step 6: 提交设备集成和文档**

```bash
git add device/canmv_smart_cart.py README.md tests/test_app.py
git commit -m "docs: add canmv integration and demo guide"
```

---

## Final Verification

- [ ] `python -m pytest tests -v` 全部通过。
- [ ] `python -m compileall app.py database.py` 通过。
- [ ] `git status --short` 只显示预期生成但被忽略的数据库或缓存文件，或完全干净。
- [ ] 桌面与移动视口截图无重叠、溢出或空白图片。
- [ ] 真实硬件不可在当前开发环境验证时，README 明确标记必须在用户的 CanMV 设备上完成 USB 串口联调。
