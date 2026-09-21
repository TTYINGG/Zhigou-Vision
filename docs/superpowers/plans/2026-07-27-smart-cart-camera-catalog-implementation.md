# Smart Cart Camera Preview And Catalog Expansion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Display the latest real K230 camera frame in the browser, preserve accurate USB connection status and cart updates, and expand the catalog to 32 labels already supported by the deployed COCO model.

**Architecture:** The K230 continues to send newline-delimited JSON cart snapshots and additionally sends low-rate, length-delimited JPEG packets over the same USB serial connection. A focused `camera_frames.py` module validates and stores only the newest frame; Flask exposes it through `/api/camera/frame`, and the browser updates the image only when `/api/state` reports a new camera sequence.

**Tech Stack:** CanMV MicroPython/K230 image APIs, Python 3, Flask 3, pyserial 3.5, SQLite, vanilla HTML/CSS/JavaScript, pytest 8, Playwright browser checks.

## Global Constraints

- Keep the K230 connection USB-only; do not add Wi-Fi or LAN requirements.
- Preserve the existing JSON snapshot schema: `{"type":"snapshot","items":{...}}`.
- Use only labels present in the current 80-class COCO model; do not add `tablet`, `water`, or arbitrary brand labels.
- `device.connected` means that Python currently owns an open COM port; camera-frame failures must not mark the device offline.
- Keep HTTP simulator snapshots visibly separate from real serial-device state.
- Preserve all existing products, cart data, and historical orders; update only the `bottle` display name and insert missing catalog rows.
- Start with 160 x 120 JPEG, quality 35, one frame every 5 seconds, and a 64 KiB receiver limit.
- Do not add a new Python or K230 dependency.
- Preserve all pre-existing working-tree changes and stage only the files named by each task.

## File Structure

- Create `camera_frames.py`: shared computer-side frame header parsing, checksum/JPEG validation, and thread-safe latest-frame storage.
- Create `tests/test_camera_frames.py`: focused protocol and frame-store unit tests.
- Modify `database.py`: 32-item product catalog and safe `bottle` display-name migration.
- Modify `device/canmv_smart_cart.py`: expanded shopping-label set, JPEG capture helpers, and scheduled serial frame sending.
- Modify `app.py`: camera-store wiring, mixed serial-message parsing, camera API, and camera metadata in state responses.
- Modify `templates/index.html`: real camera image surface and camera telemetry elements.
- Modify `static/app.js`: sequence-driven camera image synchronization and fallback behavior.
- Modify `static/style.css`: stable responsive camera viewport and status styling.
- Modify `tests/test_database.py`: catalog and existing-database migration coverage.
- Modify `tests/test_snapshot_stabilizer.py`: exact COCO shopping-label and K230 packet-helper coverage.
- Modify `tests/test_serial.py`: fragmented JPEG, failure isolation, reconnection, and online-state coverage.
- Modify `tests/test_app.py`: camera route, state metadata, and frontend contract coverage.
- Modify `tests/browser_dashboard.cjs`: browser-level camera refresh and responsive-layout checks.
- Modify `README.md`: updated data flow, supported catalog, camera tuning, deployment, and troubleshooting.

---

### Task 1: Expand The COCO Product Catalog Without Losing Existing Data

**Files:**
- Modify: `database.py:5-16,32-70`
- Modify: `device/canmv_smart_cart.py:12-17`
- Test: `tests/test_database.py:6-21`
- Test: `tests/test_snapshot_stabilizer.py:5-31,34-50`

**Interfaces:**
- Consumes: existing `Database.initialize()` and K230 `SHOPPING_LABELS`.
- Produces: `DEFAULT_PRODUCTS` with 32 unique COCO labels; existing `bottle` rows are renamed to `矿泉水/瓶装饮料` without changing `price_cents`.

- [ ] **Step 1: Write failing catalog and migration tests**

Add the complete expected set to `tests/test_snapshot_stabilizer.py`:

```python
EXPECTED_SHOPPING_LABELS = {
    "apple", "banana", "orange", "bottle", "cup", "sandwich", "pizza",
    "donut", "cake", "wine glass", "bowl", "broccoli", "carrot",
    "hot dog", "toothbrush", "book", "cell phone", "laptop", "mouse",
    "keyboard", "remote", "backpack", "handbag", "umbrella", "suitcase",
    "fork", "knife", "spoon", "scissors", "clock", "sports ball",
    "teddy bear",
}


def test_device_uses_only_the_approved_32_coco_labels():
    shopping_labels, _, _ = load_device_snapshot_api()
    assert shopping_labels == EXPECTED_SHOPPING_LABELS
    assert "tablet" not in shopping_labels
    assert "water" not in shopping_labels
```

Add database assertions and a legacy-database reinitialization test to `tests/test_database.py`:

```python
def test_initialize_seeds_the_complete_32_item_catalog(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    products = {item["recognition_label"]: item for item in db.list_products()}
    assert len(products) == 32
    assert products["bottle"]["name"] == "矿泉水/瓶装饮料"
    assert products["bottle"]["price_cents"] == 500
    assert products["book"]["name"] == "书本"
    assert products["cell phone"]["name"] == "手机"
    assert products["laptop"]["name"] == "笔记本电脑"
    assert "tablet" not in products


def test_reinitialize_adds_products_and_preserves_orders_and_bottle_price(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    order = db.checkout()

    with db._connect() as connection:
        connection.execute(
            "UPDATE products SET name = ?, price_cents = ? WHERE recognition_label = ?",
            ("瓶装饮料", 575, "bottle"),
        )
        connection.execute("DELETE FROM products WHERE recognition_label = ?", ("book",))

    db.initialize()
    bottle = db.get_product_by_label("bottle")
    assert bottle["name"] == "矿泉水/瓶装饮料"
    assert bottle["price_cents"] == 575
    assert len(db.list_products()) == 32
    assert db.list_orders(1)[0]["order_number"] == order["order_number"]
```

- [ ] **Step 2: Run the focused tests and verify the catalog test fails**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_snapshot_stabilizer.py -v -p no:cacheprovider
```

Expected: FAIL because only the original nine labels exist and `book`, `cell phone`, and `laptop` are absent.

- [ ] **Step 3: Expand the database and K230 label sets**

Replace `DEFAULT_PRODUCTS` with the exact 32-row tuple below. Prices are integer cents.

```python
DEFAULT_PRODUCTS = (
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
)
```

Keep `INSERT OR IGNORE` for missing labels and add this migration immediately afterward:

```python
connection.execute(
    "UPDATE products SET name = ? WHERE recognition_label = ?",
    ("矿泉水/瓶装饮料", "bottle"),
)
```

Set `SHOPPING_LABELS` in `device/canmv_smart_cart.py` to the exact `EXPECTED_SHOPPING_LABELS` values shown in Step 1.

- [ ] **Step 4: Run the focused tests and verify they pass**

Run the Step 2 command again.

Expected: PASS with exit code 0; catalog length is 32 and the legacy order remains queryable.

- [ ] **Step 5: Commit the catalog work**

```powershell
git add database.py device/canmv_smart_cart.py tests/test_database.py tests/test_snapshot_stabilizer.py
git commit -m "feat: expand smart cart COCO catalog"
```

---

### Task 2: Add A Validated, Thread-Safe Latest Camera Frame Store

**Files:**
- Create: `camera_frames.py`
- Create: `tests/test_camera_frames.py`

**Interfaces:**
- Produces: `CameraFrameError`, `frame_checksum(data: bytes) -> int`, `parse_camera_header(line: bytes | str, max_frame_bytes: int = 65536) -> tuple[int, int]`, `validate_camera_frame(data: bytes, expected_checksum: int | None = None, max_frame_bytes: int = 65536) -> bytes`, and `CameraFrameStore`.
- `CameraFrameStore.update(data: bytes) -> dict`, `record_error(message: str) -> None`, `get_frame() -> tuple[bytes, int] | None`, and `status() -> dict` are consumed by later tasks.

- [ ] **Step 1: Write failing frame-protocol and store tests**

Create `tests/test_camera_frames.py`:

```python
import pytest

from camera_frames import (
    CameraFrameError,
    CameraFrameStore,
    frame_checksum,
    parse_camera_header,
    validate_camera_frame,
)


JPEG = b"\xff\xd8camera-frame\x00\x0a\xff\xd9"


def test_header_and_jpeg_validation_accept_a_valid_frame():
    checksum = frame_checksum(JPEG)
    assert parse_camera_header(f"SCIMG/1 {len(JPEG)} {checksum:08x}\n") == (
        len(JPEG),
        checksum,
    )
    assert validate_camera_frame(JPEG, checksum) == JPEG


@pytest.mark.parametrize(
    "line",
    [b"SCIMG/2 12 00000000\n", b"SCIMG/1 nope 00000000\n", b"SCIMG/1 70000 0\n"],
)
def test_header_rejects_invalid_or_oversized_frames(line):
    with pytest.raises(CameraFrameError):
        parse_camera_header(line)


def test_validation_rejects_bad_checksum_and_bad_jpeg_markers():
    with pytest.raises(CameraFrameError, match="checksum"):
        validate_camera_frame(JPEG, frame_checksum(JPEG) + 1)
    with pytest.raises(CameraFrameError, match="JPEG"):
        validate_camera_frame(b"not-a-jpeg")


def test_store_keeps_latest_frame_and_error_is_separate():
    store = CameraFrameStore()
    assert store.get_frame() is None
    assert store.status()["available"] is False

    first = store.update(JPEG)
    assert first["sequence"] == 1
    assert first["available"] is True
    assert store.get_frame() == (JPEG, 1)

    store.record_error("checksum mismatch")
    status = store.status()
    assert status["available"] is True
    assert status["sequence"] == 1
    assert status["error"] == "checksum mismatch"
```

- [ ] **Step 2: Run the test and verify it fails because the module is absent**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_camera_frames.py -v -p no:cacheprovider
```

Expected: collection FAIL with `ModuleNotFoundError: No module named 'camera_frames'`.

- [ ] **Step 3: Implement `camera_frames.py`**

Create the module with this behavior:

```python
from datetime import datetime
import threading


CAMERA_HEADER_PREFIX = "SCIMG/1"
MAX_CAMERA_FRAME_BYTES = 64 * 1024


class CameraFrameError(ValueError):
    pass


def frame_checksum(data):
    return sum(data) & 0xFFFFFFFF


def parse_camera_header(line, max_frame_bytes=MAX_CAMERA_FRAME_BYTES):
    try:
        text = line.decode("ascii") if isinstance(line, bytes) else line
        if not isinstance(text, str):
            raise TypeError("camera header must be bytes or str")
        parts = text.strip().split()
        if len(parts) != 3 or parts[0] != CAMERA_HEADER_PREFIX:
            raise ValueError("invalid camera frame header")
        byte_length = int(parts[1], 10)
        checksum = int(parts[2], 16)
        if byte_length < 4 or byte_length > max_frame_bytes:
            raise ValueError("camera frame length is outside the accepted range")
        if checksum < 0 or checksum > 0xFFFFFFFF:
            raise ValueError("camera checksum is outside the accepted range")
        return byte_length, checksum
    except (TypeError, ValueError, UnicodeDecodeError) as exc:
        raise CameraFrameError(str(exc)) from exc


def validate_camera_frame(data, expected_checksum=None, max_frame_bytes=MAX_CAMERA_FRAME_BYTES):
    frame = bytes(data)
    if len(frame) < 4 or len(frame) > max_frame_bytes:
        raise CameraFrameError("camera frame length is outside the accepted range")
    if not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
        raise CameraFrameError("camera frame does not contain valid JPEG markers")
    if expected_checksum is not None and frame_checksum(frame) != expected_checksum:
        raise CameraFrameError("camera frame checksum mismatch")
    return frame


class CameraFrameStore:
    def __init__(self, max_frame_bytes=MAX_CAMERA_FRAME_BYTES):
        self.max_frame_bytes = max_frame_bytes
        self._lock = threading.RLock()
        self._frame = None
        self._sequence = 0
        self._received_at = None
        self._error = None

    def update(self, data):
        frame = validate_camera_frame(data, max_frame_bytes=self.max_frame_bytes)
        with self._lock:
            self._frame = frame
            self._sequence += 1
            self._received_at = datetime.now().isoformat(timespec="seconds")
            self._error = None
            return self._status_locked()

    def record_error(self, message):
        with self._lock:
            self._error = str(message)

    def get_frame(self):
        with self._lock:
            if self._frame is None:
                return None
            return self._frame, self._sequence

    def status(self):
        with self._lock:
            return self._status_locked()

    def _status_locked(self):
        return {
            "available": self._frame is not None,
            "sequence": self._sequence,
            "received_at": self._received_at,
            "byte_size": len(self._frame) if self._frame is not None else 0,
            "error": self._error,
        }
```

- [ ] **Step 4: Run frame-store tests**

Run the Step 2 command again.

Expected: PASS with exit code 0.

- [ ] **Step 5: Commit the frame module**

```powershell
git add camera_frames.py tests/test_camera_frames.py
git commit -m "feat: add validated camera frame store"
```

---

### Task 3: Expose Camera Metadata And JPEG Through Flask

**Files:**
- Modify: `app.py:1-18,309-397`
- Modify: `tests/test_app.py:10-46,139-207`
- Modify: `tests/test_serial.py:330-477`

**Interfaces:**
- Consumes: `CameraFrameStore` from Task 2.
- Produces: `create_app(database_path=None, start_serial=False, camera_store=None)`, `app.extensions["camera_store"]`, `GET /api/camera/frame`, and a `camera` object in every cart-state response.

- [ ] **Step 1: Write failing Flask camera API tests**

Add to `tests/test_app.py`:

```python
JPEG = b"\xff\xd8flask-camera-frame\xff\xd9"


def test_state_exposes_empty_camera_status(client):
    camera = client.get("/api/state").get_json()["camera"]
    assert camera == {
        "available": False,
        "sequence": 0,
        "received_at": None,
        "byte_size": 0,
        "error": None,
    }


def test_camera_frame_route_returns_latest_jpeg_without_cache(client):
    store = client.application.extensions["camera_store"]
    missing = client.get("/api/camera/frame")
    assert missing.status_code == 404
    assert missing.get_json()["error"] == "camera frame unavailable"

    store.update(JPEG)
    response = client.get("/api/camera/frame")
    assert response.status_code == 200
    assert response.content_type == "image/jpeg"
    assert response.data == JPEG
    assert response.headers["Cache-Control"] == "no-store, max-age=0"
    assert response.headers["X-Camera-Sequence"] == "1"

    state = client.get("/api/state").get_json()
    assert state["camera"]["available"] is True
    assert state["camera"]["sequence"] == 1
    assert state["camera"]["byte_size"] == len(JPEG)
```

Update each fake reader constructor used by `create_app()` tests to accept the new argument. The capturing fake uses:

```python
def __init__(
    self,
    runtime,
    port=None,
    baudrate=115200,
    reconnect_delay=2.0,
    serial_factory=None,
    list_ports_provider=None,
    camera_store=None,
):
    captured["runtime"] = runtime
    captured["port"] = port
    captured["baudrate"] = baudrate
    captured["camera_store"] = camera_store
```

Apply the same trailing `camera_store=None` parameter to the replacement-reader fakes in that file, and assert `captured["camera_store"] is app.extensions["camera_store"]` in `test_create_app_starts_serial_reader_from_environment`.

- [ ] **Step 2: Run Flask tests and verify the camera contract fails**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py tests\test_serial.py -v -p no:cacheprovider
```

Expected: FAIL because `camera_store` and `/api/camera/frame` do not exist.

- [ ] **Step 3: Wire the camera store and route into `app.py`**

Import `Response` and `CameraFrameStore`, extend `create_app`, and preserve the existing serial status metadata:

```python
from flask import Flask, Response, jsonify, render_template, request

from camera_frames import CameraFrameStore

APP_BUILD_ID = "smart-cart-camera-preview-v1"


def create_app(database_path=None, start_serial=False, camera_store=None):
    if database_path is None:
        database_path = Path(__file__).with_name("smart_cart.db")

    database = Database(database_path)
    database.initialize()
    runtime = CartRuntime(database)
    camera_store = camera_store or CameraFrameStore()

    app = Flask(__name__)
    app.extensions["cart_runtime"] = runtime
    app.extensions["camera_store"] = camera_store
```

In `add_server_identity(payload)`, add this before returning:

```python
payload["camera"] = camera_store.status()
```

When constructing the serial reader, pass the same store:

```python
reader = SerialSnapshotReader(
    runtime,
    port=port,
    baudrate=baudrate,
    camera_store=camera_store,
)
```

Add the route next to `/api/state`:

```python
@app.get("/api/camera/frame")
def api_camera_frame():
    current = camera_store.get_frame()
    if current is None:
        return jsonify({"error": "camera frame unavailable"}), 404

    jpeg_bytes, sequence = current
    response = Response(jpeg_bytes, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["X-Camera-Sequence"] = str(sequence)
    return response
```

- [ ] **Step 4: Run the Flask and serial-construction tests**

Run the Step 2 command again.

Expected: PASS with exit code 0; existing server identity and simulator-state tests remain green.

- [ ] **Step 5: Commit Flask camera API work**

```powershell
git add app.py tests/test_app.py tests/test_serial.py
git commit -m "feat: expose latest K230 camera frame"
```

---

### Task 4: Parse JSON And Fragmented JPEG Packets On The Same Serial Port

**Files:**
- Modify: `app.py:147-276`
- Modify: `tests/test_serial.py:39-328`

**Interfaces:**
- Consumes: `parse_camera_header`, `validate_camera_frame`, `CameraFrameError`, and `CameraFrameStore` from Task 2.
- Produces: `parse_camera_error_line(line) -> str`, `SerialSnapshotReader(..., camera_store=None, frame_read_timeout=8.0)`, and `_read_exact(connection, byte_length) -> bytes`.

- [ ] **Step 1: Add failing mixed-protocol serial tests**

Add a connection fake with independent `readline()` and fragmented `read()` behavior:

```python
class MixedProtocolConnection:
    def __init__(self, lines, chunks, stop_event=None):
        self.lines = list(lines)
        self.chunks = list(chunks)
        self.stop_event = stop_event

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def readline(self):
        if self.lines:
            item = self.lines.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self.stop_event is not None:
            self.stop_event.set()
        return b""

    def read(self, size):
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if len(chunk) <= size:
            return chunk
        self.chunks.insert(0, chunk[size:])
        return chunk[:size]

    def close(self):
        return None
```

Add tests using a JPEG that contains newline bytes:

```python
def test_reader_parses_fragmented_camera_frame_then_json_snapshot():
    jpeg = b"\xff\xd8part-one\npart-two\xff\xd9"
    checksum = frame_checksum(jpeg)
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                f"SCIMG/1 {len(jpeg)} {checksum:08x}\n".encode("ascii"),
                b'{"type":"snapshot","items":{"book":1}}\n',
            ],
            [jpeg[:3], jpeg[3:11], jpeg[11:]],
            reader.stop_event,
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM4",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["sequence"] == 1)
        assert wait_until(lambda: runtime.snapshots == [({"book": 1}, "serial", "COM4")])
        assert store.get_frame() == (jpeg, 1)
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()


def test_bad_camera_checksum_does_not_mark_open_serial_port_offline():
    jpeg = b"\xff\xd8bad-checksum\xff\xd9"
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                f"SCIMG/1 {len(jpeg)} 00000000\n".encode("ascii"),
                b'{"type":"snapshot","items":{"apple":1}}\n',
            ],
            [jpeg],
            reader.stop_event,
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM6",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["error"] is not None)
        assert wait_until(lambda: runtime.snapshots == [({"apple": 1}, "serial", "COM6")])
        assert store.status()["available"] is False
        assert any(update == {"connected": True, "port": "COM6", "error": None} for update in runtime.device_updates)
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()


def test_camera_error_line_updates_only_camera_status():
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                b'{"type":"camera_error","message":"JPEG encode failed"}\n',
                b'{"type":"snapshot","items":{"book":1}}\n',
            ],
            [],
            reader.stop_event,
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM8",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["error"] == "JPEG encode failed")
        assert wait_until(lambda: runtime.snapshots == [({"book": 1}, "serial", "COM8")])
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()
```

Use this truncated-frame test with a short `frame_read_timeout` to verify that `camera.error` changes while `device.connected` stays true:

```python
def test_truncated_camera_frame_records_error_without_disconnect():
    expected_length = 24
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [f"SCIMG/1 {expected_length} 00000000\n".encode("ascii")],
            [b"\xff\xd8short"],
            reader.stop_event,
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM7",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
        frame_read_timeout=0.01,
    )
    reader.start()
    try:
        assert wait_until(lambda: "timed out" in (store.status()["error"] or ""))
        assert any(update.get("connected") is True for update in runtime.device_updates)
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()
```

- [ ] **Step 2: Run serial tests and verify mixed packets fail**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_serial.py -v -p no:cacheprovider
```

Expected: FAIL because the reader tries to parse the `SCIMG/1` line as JSON and never consumes the binary bytes.

- [ ] **Step 3: Implement mixed-protocol parsing in `SerialSnapshotReader`**

Add imports:

```python
import json
import time

from camera_frames import (
    CAMERA_HEADER_PREFIX,
    CameraFrameError,
    CameraFrameStore,
    parse_camera_header,
    validate_camera_frame,
)


def parse_camera_error_line(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        if payload.get("type") != "camera_error":
            raise ValueError("not a camera error line")
        message = payload.get("message")
        if not isinstance(message, str) or not message:
            raise ValueError("camera error message is missing")
        return message
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid camera error line: {exc}") from exc
```

Extend the constructor without changing existing call semantics:

```python
def __init__(
    self,
    runtime,
    port=None,
    baudrate=115200,
    reconnect_delay=2.0,
    serial_factory=None,
    list_ports_provider=None,
    camera_store=None,
    frame_read_timeout=8.0,
):
    self.runtime = runtime
    self.port = port
    self.baudrate = int(baudrate)
    self.reconnect_delay = reconnect_delay
    self.serial_factory = serial_factory or serial.Serial
    self.list_ports_provider = list_ports_provider or list_ports.comports
    self.stop_event = threading.Event()
    self._thread = None
    self._connection_lock = threading.Lock()
    self._active_connection = None
    self._active_port = None
    self.camera_store = camera_store or CameraFrameStore()
    self.frame_read_timeout = float(frame_read_timeout)
```

Add exact-length reading with a monotonic no-progress deadline:

```python
def _read_exact(self, connection, byte_length):
    payload = bytearray()
    deadline = time.monotonic() + self.frame_read_timeout
    while len(payload) < byte_length:
        if self.stop_event.is_set():
            raise CameraFrameError("camera frame read stopped")
        chunk = connection.read(byte_length - len(payload))
        if chunk:
            payload.extend(chunk)
            deadline = time.monotonic() + self.frame_read_timeout
            continue
        if time.monotonic() >= deadline:
            raise CameraFrameError("camera frame read timed out")
    return bytes(payload)
```

Handle camera headers before JSON parsing in `_run()`:

```python
if line.startswith((CAMERA_HEADER_PREFIX + " ").encode("ascii")):
    try:
        byte_length, checksum = parse_camera_header(line)
        jpeg_bytes = self._read_exact(connection, byte_length)
        validate_camera_frame(jpeg_bytes, expected_checksum=checksum)
        self.camera_store.update(jpeg_bytes)
    except CameraFrameError as exc:
        self.camera_store.record_error(str(exc))
    continue

if line.startswith(b'{"type":"camera_error"'):
    try:
        self.camera_store.record_error(parse_camera_error_line(line))
    except ValueError:
        pass
    continue
```

Do not call `runtime.update_device(connected=False, ...)` from this block. Keep the existing open/read exception handling as the only source of real disconnect transitions.

- [ ] **Step 4: Run serial, frame-store, and Flask tests**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_serial.py tests\test_camera_frames.py tests\test_app.py -v -p no:cacheprovider
```

Expected: PASS with exit code 0, including the pre-existing open-port, disconnect, and reconnect tests.

- [ ] **Step 5: Commit mixed serial protocol support**

```powershell
git add app.py tests/test_serial.py
git commit -m "feat: receive K230 JPEG frames over serial"
```

---

### Task 5: Make The K230 Send Low-Rate JPEG Frames And 32-Label Snapshots

**Files:**
- Modify: `device/canmv_smart_cart.py:1-17,119-168`
- Modify: `tests/test_snapshot_stabilizer.py:5-31,34-50`

**Interfaces:**
- Produces: the serial packet `SCIMG/1 <length> <sum32-hex>\n<jpeg-bytes>` and existing JSON snapshot lines.
- Produces pure helpers `frame_checksum(data) -> int`, `build_camera_header(jpeg_bytes) -> bytes`, `extract_jpeg_bytes(compressed_image) -> bytes`, and `write_camera_packet(jpeg_bytes) -> None`.

- [ ] **Step 1: Add failing pure-helper tests without importing K230-only modules**

Add a second focused AST loader to `tests/test_snapshot_stabilizer.py` so K230-only imports are never executed:

```python
def load_device_camera_api():
    device_source = Path(__file__).parents[1].joinpath(
        "device", "canmv_smart_cart.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(device_source)
    wanted_assignments = {
        "CAMERA_FRAME_INTERVAL_MS",
        "CAMERA_PREVIEW_SIZE",
        "CAMERA_JPEG_QUALITY",
    }
    wanted_functions = {"frame_checksum", "build_camera_header"}
    selected = []
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in wanted_assignments
            for target in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_functions:
            selected.append(node)

    namespace = {}
    exec(
        compile(ast.Module(body=selected, type_ignores=[]), "canmv_smart_cart.py", "exec"),
        namespace,
    )
    return namespace
```

Then add:

```python
def test_k230_camera_packet_header_matches_the_host_protocol():
    namespace = load_device_camera_api()
    jpeg = b"\xff\xd8device-frame\xff\xd9"
    checksum = namespace["frame_checksum"](jpeg)

    assert namespace["CAMERA_PREVIEW_SIZE"] == (160, 120)
    assert namespace["CAMERA_JPEG_QUALITY"] == 35
    assert namespace["CAMERA_FRAME_INTERVAL_MS"] == 5000
    assert namespace["build_camera_header"](jpeg) == (
        f"SCIMG/1 {len(jpeg)} {checksum:08x}\n".encode("ascii")
    )
```

- [ ] **Step 2: Run the K230 pure-Python tests and verify helpers are missing**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py -v -p no:cacheprovider
```

Expected: FAIL because camera constants and packet helpers are not defined.

- [ ] **Step 3: Add K230 camera constants and serial packet helpers**

Add `time` to imports and define:

```python
CAMERA_PREVIEW_SIZE = (160, 120)
CAMERA_JPEG_QUALITY = 35
CAMERA_FRAME_INTERVAL_MS = 5000
CAMERA_MAX_BYTES = 64 * 1024


def frame_checksum(data):
    return sum(data) & 0xFFFFFFFF


def build_camera_header(jpeg_bytes):
    return "SCIMG/1 {} {:08x}\n".format(
        len(jpeg_bytes), frame_checksum(jpeg_bytes)
    ).encode("ascii")


def extract_jpeg_bytes(compressed_image):
    to_bytes = getattr(compressed_image, "to_bytes", None)
    if callable(to_bytes):
        return bytes(to_bytes())
    bytearray_method = getattr(compressed_image, "bytearray", None)
    if callable(bytearray_method):
        return bytes(bytearray_method())
    return bytes(compressed_image)


def flush_standard_output():
    standard_output = getattr(sys, "stdout", None)
    flush = getattr(standard_output, "flush", None)
    if callable(flush):
        flush()


def write_raw_serial(data):
    standard_output = getattr(sys, "stdout", None)
    output = getattr(standard_output, "buffer", None)
    if output is not None:
        output.write(data)
        flush = getattr(output, "flush", None)
        if callable(flush):
            flush()
        return

    raw_write = getattr(os, "write", None)
    if raw_write is None:
        raise OSError("raw USB serial output is unavailable")
    offset = 0
    while offset < len(data):
        offset += raw_write(1, data[offset:])


def write_camera_packet(jpeg_bytes):
    write_raw_serial(build_camera_header(jpeg_bytes) + jpeg_bytes)
```

Add a device-only encoder near these helpers:

```python
def encode_camera_preview(frame, source_size):
    source = image.Image(
        source_size[0],
        source_size[1],
        image.RGBP888,
        alloc=image.ALLOC_REF,
        data=frame,
    )
    preview = source.scale(
        CAMERA_PREVIEW_SIZE[0] / source_size[0],
        CAMERA_PREVIEW_SIZE[1] / source_size[1],
    )
    return extract_jpeg_bytes(preview.compress(quality=CAMERA_JPEG_QUALITY))
```

The target script uses the K230 CanMV planar RGB constant `image.RGBP888`. The real-board acceptance step must confirm that this constructor and `compress(quality=35)` work on the installed firmware before the file is copied to `/sdcard/main.py`.

- [ ] **Step 4: Schedule frames after recognition snapshots so cart data has priority**

Initialize before the loop:

```python
last_camera_frame_ms = time.ticks_add(
    time.ticks_ms(), -CAMERA_FRAME_INTERVAL_MS
)
```

After stable JSON emission and before `pl.show_image()`, add:

```python
now_ms = time.ticks_ms()
if time.ticks_diff(now_ms, last_camera_frame_ms) >= CAMERA_FRAME_INTERVAL_MS:
    try:
        jpeg_bytes = encode_camera_preview(img, rgb888p_size)
        if 4 <= len(jpeg_bytes) <= CAMERA_MAX_BYTES:
            write_camera_packet(jpeg_bytes)
            last_camera_frame_ms = now_ms
    except Exception as camera_exc:
        print(ujson.dumps({"type": "camera_error", "message": str(camera_exc)}))
```

Immediately after each JSON snapshot `print`, call `flush_standard_output()`. Some K230 MicroPython firmware exposes `print()` without a `sys.stdout` attribute, so direct `sys.stdout` access must not be used.

- [ ] **Step 5: Run AST, syntax, and host protocol tests**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py tests\test_camera_frames.py -v -p no:cacheprovider
.venv\Scripts\python.exe -m compileall device\canmv_smart_cart.py
```

Expected: all tests PASS and `compileall` exits 0. This verifies protocol compatibility and syntax; image API and USB binary output still require real K230 testing.

- [ ] **Step 6: Commit K230 packet generation**

```powershell
git add device/canmv_smart_cart.py tests/test_snapshot_stabilizer.py
git commit -m "feat: send K230 camera previews over USB"
```

---

### Task 6: Synchronize The Browser Camera Panel With New Frame Sequences

**Files:**
- Modify: `templates/index.html:57-80`
- Modify: `static/app.js:1-15,117-158,301-317`
- Modify: `static/style.css:231-277,560-585`
- Modify: `tests/test_app.py:17-100`
- Modify: `tests/browser_dashboard.cjs`

**Interfaces:**
- Consumes: `state.camera = {available, sequence, received_at, byte_size, error}` and `GET /api/camera/frame` from Task 3.
- Produces: DOM IDs `camera-frame`, `camera-status`, `camera-updated`, and `camera-size`; `renderCamera(camera)` updates the image only when `sequence` changes.

- [ ] **Step 1: Write failing frontend contract tests**

Extend required IDs and endpoint checks in `tests/test_app.py`:

```python
for element_id in (
    "camera-frame",
    "camera-status",
    "camera-updated",
    "camera-size",
):
    assert f'id="{element_id}"' in html

source = Path(__file__).parents[1].joinpath("static", "app.js").read_text(encoding="utf-8")
assert "/api/camera/frame" in source
assert "camera.sequence" in source
assert "renderCamera" in source
```

Add this Playwright helper. It uses the existing local device image as a decodable response body; API MIME correctness is already covered by pytest.

```javascript
async function verifyCameraSequenceSync(page) {
  const cameraFixture = fs.readFileSync(
    path.join(__dirname, "..", "static", "images", "smart-cart-device.png"),
  );
  let sequence = 1;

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
  const frameRoute = (route) => route.fulfill({
    status: 200,
    contentType: "image/png",
    body: cameraFixture,
  });

  await page.route("**/api/state", stateRoute);
  await page.route("**/api/camera/frame?sequence=*", frameRoute);
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForFunction(() => document.querySelector("#camera-frame").src.includes("sequence=1"));

  sequence = 2;
  await page.waitForFunction(() => document.querySelector("#camera-frame").src.includes("sequence=2"));
  const cameraStatus = await page.locator("#camera-status").textContent();
  assert(cameraStatus.includes("实时画面"), `Unexpected camera status: ${cameraStatus}`);

  await page.unroute("**/api/state", stateRoute);
  await page.unroute("**/api/camera/frame?sequence=*", frameRoute);
}
```

Call `verifyCameraSequenceSync(page)` once in the existing browser verification flow after the initial page load and before mutation-route tests are installed.

- [ ] **Step 2: Run frontend contract tests and verify missing IDs fail**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py -v -p no:cacheprovider
```

Expected: FAIL because the current panel still contains only the static device image.

- [ ] **Step 3: Replace the static visual block with a stable live-camera surface**

Replace the current `device-figure` contents in `templates/index.html`:

```html
<figure class="device-figure">
  <div class="camera-stage">
    <img
      id="camera-frame"
      src="/static/images/smart-cart-device.png"
      data-placeholder-src="/static/images/smart-cart-device.png"
      alt="K230 摄像头当前采集画面"
    >
    <span id="camera-status" class="camera-status camera-waiting">等待画面</span>
  </div>
  <figcaption class="camera-caption">
    <span id="camera-updated">尚未收到 K230 画面</span>
    <span id="camera-size">0 KB</span>
  </figcaption>
</figure>
```

- [ ] **Step 4: Implement sequence-driven image synchronization in `static/app.js`**

Add state and renderer:

```javascript
let requestedCameraSequence = null;

function renderCamera(camera = {}) {
  const frame = byId("camera-frame");
  const status = byId("camera-status");
  const updated = byId("camera-updated");
  const size = byId("camera-size");
  const available = Boolean(camera.available);

  status.textContent = camera.error ? "画面异常" : available ? "实时画面" : "等待画面";
  status.className = `camera-status ${camera.error ? "camera-error" : available ? "camera-live" : "camera-waiting"}`;
  updated.textContent = camera.received_at ? `更新于 ${camera.received_at}` : "尚未收到 K230 画面";
  size.textContent = `${((Math.max(0, Number(camera.byte_size) || 0)) / 1024).toFixed(1)} KB`;

  if (!available) {
    requestedCameraSequence = null;
    const placeholder = frame.dataset.placeholderSrc;
    if (placeholder && !frame.src.endsWith(placeholder)) frame.src = placeholder;
  } else if (camera.sequence !== requestedCameraSequence) {
    requestedCameraSequence = camera.sequence;
    frame.src = `/api/camera/frame?sequence=${encodeURIComponent(camera.sequence)}`;
  }
}
```

Call `renderCamera(state.camera || {})` from `renderState`. In `bindActions`, add an image error handler that restores the placeholder and resets `requestedCameraSequence` so the next state poll retries:

```javascript
const cameraFrame = byId("camera-frame");
cameraFrame.addEventListener("error", () => {
  requestedCameraSequence = null;
  const placeholder = cameraFrame.dataset.placeholderSrc;
  if (placeholder && !cameraFrame.src.endsWith(placeholder)) cameraFrame.src = placeholder;
  byId("camera-status").textContent = "画面加载失败";
  byId("camera-status").className = "camera-status camera-error";
});
```

- [ ] **Step 5: Add responsive camera styling without layout shift**

Add styles that preserve fixed geometry while image content changes:

```css
.camera-stage {
  position: relative;
  width: 100%;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border: 1px solid var(--line);
  background: #111613;
}

.camera-stage img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.camera-status {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 5px 8px;
  border: 1px solid rgba(255, 255, 255, 0.5);
  background: rgba(17, 22, 19, 0.84);
  color: #fff;
  font-size: 11px;
  font-weight: 800;
}

.camera-live { color: #9ff0be; }
.camera-waiting { color: #f6df83; }
.camera-error { color: #ffb0aa; }

.camera-caption {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

#product-simulator {
  max-height: 440px;
  overflow-y: auto;
  padding-right: 4px;
}
```

Remove or narrow the old `.device-figure img` rule so it does not override `.camera-stage img`. At the existing mobile breakpoint, set `#product-simulator { max-height: none; }` so the complete list remains natural to scroll on a phone.

- [ ] **Step 6: Run frontend unit and browser tests**

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py -v -p no:cacheprovider
node tests\browser_dashboard.cjs
```

Expected: pytest PASS; browser script exits 0 at 1440 x 900, 1024 x 768, and 390 x 844 without overlap and confirms sequence 2 replaced sequence 1.

- [ ] **Step 7: Commit the synchronized camera panel**

```powershell
git add templates/index.html static/app.js static/style.css tests/test_app.py tests/browser_dashboard.cjs
git commit -m "feat: synchronize dashboard with K230 camera frames"
```

---

### Task 7: Document, Integrate, And Verify The Complete System

**Files:**
- Modify: `README.md`
- Verify: all production and test files from Tasks 1-6.

**Interfaces:**
- Consumes: the complete K230/Flask/browser protocol pair.
- Produces: operator instructions for `/sdcard/main.py`, COM-port startup, camera tuning, supported labels, and explicit hardware acceptance steps.

- [ ] **Step 1: Update the operator documentation**

Document these exact startup commands:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
.\.venv\Scripts\Activate.ps1
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

Explain that the updated `device/canmv_smart_cart.py` must be copied to `/sdcard/main.py`, the K230 rebooted, and CanMV IDE closed before Flask opens COM3. Document the `SCIMG/1` frame format, 160 x 120 / quality 35 / 5-second defaults, the 32 supported labels, and why `tablet` is not supported.

- [ ] **Step 2: Run all automated regression checks**

```powershell
.venv\Scripts\python.exe -m pytest tests -v --basetemp=work\pytest-camera-catalog -p no:cacheprovider
.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py
git diff --check
```

Expected: every pytest test passes; compileall and diff check exit 0.

- [ ] **Step 3: Start a local no-hardware server for visual verification**

Use an unused port if 5000 already belongs to another process:

```powershell
.venv\Scripts\python.exe -c "from app import create_app; create_app(database_path=r'work\camera-visual.db', start_serial=False).run(host='127.0.0.1', port=5001, debug=False)"
```

Expected: Flask serves `http://127.0.0.1:5001/`; the page shows simulator mode or offline hardware state and a stable “waiting for frame” camera placeholder.

- [ ] **Step 4: Run Playwright screenshots and inspect desktop/mobile layouts**

```powershell
$env:SMART_CART_URL = "http://127.0.0.1:5001"
$env:SCREENSHOT_DIR = "work\camera-screenshots"
node tests\browser_dashboard.cjs
```

Expected: browser checks exit 0 and screenshots show no overlapping text, no layout shifts, and a camera panel that remains 4:3 across all viewports.

- [ ] **Step 5: Record the hardware-only acceptance boundary**

The host environment can verify packet parsing, APIs, frontend synchronization, and error isolation. On the physical K230, verify:

1. The page shows `在线 / COM3` after Python opens the port, before any product is scanned.
2. A real K230 image appears and updates when `camera.sequence` increases.
3. Product JSON remains responsive while JPEG frames transfer.
4. A camera encoding or checksum error changes only the camera status.
5. Unplugging USB shows offline; reconnecting restores online automatically.

- [ ] **Step 6: Commit documentation and final verification updates**

```powershell
git add README.md
git commit -m "docs: add camera preview deployment guide"
```

## Completion Criteria

- The browser displays the latest real K230 JPEG and changes it only on a new camera sequence.
- The page shows the serial device online as soon as the COM port opens, even with no item in view.
- Camera errors never cause a false hardware-offline status.
- Cart snapshots, item removal, total calculation, checkout, and `awaiting_clear` behavior continue to pass regression tests.
- The database and K230 shopping label set contain exactly 32 supported COCO labels.
- Existing orders remain available after catalog initialization.
- Unsupported tablet recognition is neither configured nor advertised.
- All automated tests, syntax checks, diff checks, and desktop/mobile browser checks pass.
