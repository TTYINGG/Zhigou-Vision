# Smart Cart Preview Transport Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Base64 camera messages with measured raw JPEG transport, add K230 heartbeats, and show independent connection and camera freshness without changing shopping behavior.

**Architecture:** Keep `SCIMG/1` as the binary frame envelope and JSON Lines for snapshots, heartbeat, and errors. Extend the latest-frame store with deterministic timing metrics, teach the serial reader to reconnect after binary desynchronization, then update the device scheduler and browser so only the newest frame is requested.

**Tech Stack:** CanMV K230 MicroPython, USB CDC serial, Python 3, Flask 3, pyserial, vanilla JavaScript/CSS, pytest, Playwright.

## Global Constraints

- LCD remains channel 0 at `800 x 480`; the constructor must receive `[800, 480]`.
- Browser preview remains channel 1 at `480 x 360`, RGB888, initial JPEG quality `60`, maximum `128 KiB`.
- YOLO remains channel 2 at `224 x 224`, RGBP888, with five-frame snapshot stabilization.
- Default host serial configuration remains `115200`; higher rates are hardware-tuning options only.
- Device startup file remains `/sdcard/main.py`; do not introduce Wi-Fi or cloud dependencies.
- `device.connected` means Flask owns an open COM port. Camera freshness and heartbeat freshness are separate fields.
- Preserve Base64 frame parsing for old scripts, but make `raw-binary` the new device default.
- Preserve existing working-tree changes. Review the diff before every commit and stage only files named by that task.

## File Structure

- Modify `camera_frames.py`: latest-frame timing, rolling FPS, and stale status.
- Modify `app.py`: heartbeat parsing, independent device health, fatal binary-frame reconnect, enriched API state.
- Modify `device/canmv_smart_cart.py`: raw transport default, adaptive quality, one-second preview scheduling, two-second heartbeat.
- Modify `static/app.js`: one in-flight frame fetch, Object URL lifecycle, status rendering, Chinese fetch errors.
- Modify `templates/index.html`: heartbeat, visual, and camera telemetry fields.
- Modify `static/style.css`: fixed telemetry and camera status geometry.
- Modify `tests/test_camera_frames.py`, `tests/test_serial.py`, `tests/test_snapshot_stabilizer.py`, `tests/test_app.py`, and `tests/browser_dashboard.cjs`.
- Modify `README.md`: phase-one protocol and operator verification.

---

### Task 1: Deterministic Camera Metrics And Freshness

**Files:**
- Modify: `camera_frames.py:1-170`
- Test: `tests/test_camera_frames.py`

**Interfaces:**
- Consumes: valid JPEG bytes passed to `CameraFrameStore.update(data)`.
- Produces: `CameraFrameStore(clock=time.monotonic, stale_after_seconds=3.0, fps_window=5)` and `status()` fields `fps`, `frame_interval_ms`, and `stale`.

- [ ] **Step 1: Write failing deterministic metric tests**

```python
class FakeClock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value


def test_camera_store_reports_rolling_fps_and_staleness():
    clock = FakeClock()
    store = CameraFrameStore(clock=clock, stale_after_seconds=3.0, fps_window=5)
    store.update(JPEG_320_240)
    clock.value += 1.0
    store.update(JPEG_320_240)

    live = store.status()
    assert live["fps"] == 1.0
    assert live["frame_interval_ms"] == 1000
    assert live["stale"] is False

    clock.value += 3.1
    assert store.status()["stale"] is True


def test_camera_store_keeps_only_the_latest_frame_and_bounds_fps_history():
    clock = FakeClock()
    store = CameraFrameStore(clock=clock, fps_window=3)
    for step in (0.5, 1.0, 0.5, 0.5):
        clock.value += step
        store.update(JPEG_320_240)
    assert store.get_frame() == (JPEG_320_240, 4)
    assert store.status()["fps"] == 1.5
```

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_camera_frames.py -q -p no:cacheprovider`

Expected: FAIL because `CameraFrameStore` does not accept timing arguments and does not return FPS/stale fields.

- [ ] **Step 3: Implement bounded timing metrics**

```python
from collections import deque
import time


class CameraFrameStore:
    def __init__(
        self,
        max_frame_bytes=MAX_CAMERA_FRAME_BYTES,
        clock=time.monotonic,
        stale_after_seconds=3.0,
        fps_window=5,
    ):
        self.max_frame_bytes = max_frame_bytes
        self._clock = clock
        self._stale_after_seconds = float(stale_after_seconds)
        self._intervals = deque(maxlen=max(1, int(fps_window)))
        self._lock = threading.RLock()
        self._frame = None
        self._sequence = 0
        self._received_at = None
        self._received_monotonic = None
        self._error = None
        self._width = None
        self._height = None

    def update(self, data):
        frame = validate_camera_frame(data, max_frame_bytes=self.max_frame_bytes)
        width, height = detect_jpeg_dimensions(frame)
        now = self._clock()
        with self._lock:
            if self._received_monotonic is not None:
                self._intervals.append(now - self._received_monotonic)
            self._frame = frame
            self._sequence += 1
            self._received_at = datetime.now().isoformat(timespec="seconds")
            self._received_monotonic = now
            self._error = None
            self._width = width
            self._height = height
            return self._status_locked(now)

    def status(self):
        with self._lock:
            return self._status_locked(self._clock())

    def _status_locked(self, now):
        average = sum(self._intervals) / len(self._intervals) if self._intervals else None
        age = now - self._received_monotonic if self._received_monotonic is not None else None
        return {
            "available": self._frame is not None,
            "sequence": self._sequence,
            "received_at": self._received_at,
            "byte_size": len(self._frame) if self._frame is not None else 0,
            "width": self._width,
            "height": self._height,
            "resolution": f"{self._width} x {self._height}" if self._width and self._height else None,
            "fps": round(1.0 / average, 2) if average and average > 0 else 0.0,
            "frame_interval_ms": round(average * 1000) if average is not None else None,
            "stale": bool(age is not None and age > self._stale_after_seconds),
            "error": self._error,
        }
```

- [ ] **Step 4: Run the focused tests and verify GREEN**

Run: `.venv\Scripts\python.exe -m pytest tests\test_camera_frames.py -q -p no:cacheprovider`

Expected: all camera-frame tests PASS.

- [ ] **Step 5: Commit camera metrics**

```powershell
git add camera_frames.py tests/test_camera_frames.py
git commit -m "feat: report camera preview freshness"
```

---

### Task 2: Heartbeat State And Binary Desynchronization Recovery

**Files:**
- Modify: `app.py:83-187,190-388,422-453`
- Test: `tests/test_serial.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `{"type":"heartbeat","uptime_ms":int,"inference_ok":bool,"camera_enabled":bool,"qr_enabled":bool}`.
- Produces: `parse_heartbeat_line(line) -> dict`, `CartRuntime.process_heartbeat(payload, port) -> dict`, and device fields `last_heartbeat_at`, `responsive`, `inference_ok`, `camera_enabled`, `qr_enabled`.

- [ ] **Step 1: Write failing heartbeat and reconnect tests**

```python
from app import parse_heartbeat_line


class FakeRuntime:
    def __init__(self):
        self.snapshots = []
        self.heartbeats = []
        self.device_updates = []

    def process_snapshot(self, items, source="serial", port=None):
        self.snapshots.append((items, source, port))

    def process_heartbeat(self, payload, port):
        self.heartbeats.append((payload, port))

    def update_device(self, **values):
        self.device_updates.append(values)


def test_parse_heartbeat_line_accepts_typed_payload():
    line = b'{"type":"heartbeat","uptime_ms":120000,"inference_ok":true,"camera_enabled":true,"qr_enabled":false}\n'
    assert parse_heartbeat_line(line) == {
        "uptime_ms": 120000,
        "inference_ok": True,
        "camera_enabled": True,
        "qr_enabled": False,
    }


def test_serial_heartbeat_marks_open_device_responsive():
    runtime = FakeRuntime()
    line = b'{"type":"heartbeat","uptime_ms":1,"inference_ok":true,"camera_enabled":true,"qr_enabled":true}\n'
    reader = SerialSnapshotReader(runtime, port="COM8", reconnect_delay=0.01)
    connection = ScriptedThenIdleConnection([line], reader.stop_event)
    reader.serial_factory = lambda *args, **kwargs: connection
    reader.start()
    assert wait_until(lambda: runtime.heartbeats)
    reader.stop()
    assert runtime.heartbeats[0][1] == "COM8"


def test_corrupt_binary_frame_closes_connection_before_parsing_more_lines():
    runtime = FakeRuntime()
    reader = SerialSnapshotReader(runtime, port="COM8", reconnect_delay=0.01)
    connection = MixedProtocolConnection(
        lines=[b"SCIMG/1 8 00000000\n", b'{"type":"snapshot","items":{"apple":1}}\n'],
        chunks=[b"notjpeg"],
    )
    connections = [connection]
    reader.serial_factory = lambda *args, **kwargs: (
        connections.pop(0) if connections else IdleConnection(reader.stop_event)
    )
    reader.start()
    assert wait_until(lambda: any(update.get("connected") is False for update in runtime.device_updates))
    reader.stop()
    assert runtime.snapshots == []
```

- [ ] **Step 2: Run serial and API tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_serial.py tests\test_app.py -q -p no:cacheprovider`

Expected: FAIL because heartbeat parsing and runtime handling do not exist, and a bad binary frame currently continues on the same stream.

- [ ] **Step 3: Add strict heartbeat parsing and runtime state**

```python
def __init__(self, database, clock=time.monotonic):
    self.database = database
    self.clock = clock
    self._last_heartbeat_monotonic = None
    self.device = {
        "connected": False,
        "port": None,
        "last_seen_at": None,
        "last_heartbeat_at": None,
        "responsive": False,
        "uptime_ms": None,
        "inference_ok": False,
        "camera_enabled": False,
        "qr_enabled": False,
        "last_snapshot": {},
        "last_snapshot_source": None,
        "error": None,
    }


def parse_heartbeat_line(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        if payload.get("type") != "heartbeat":
            raise ValueError("not a heartbeat line")
        uptime_ms = payload.get("uptime_ms")
        if isinstance(uptime_ms, bool) or not isinstance(uptime_ms, int) or uptime_ms < 0:
            raise ValueError("heartbeat uptime_ms must be a non-negative integer")
        result = {"uptime_ms": uptime_ms}
        for name in ("inference_ok", "camera_enabled", "qr_enabled"):
            value = payload.get(name)
            if not isinstance(value, bool):
                raise ValueError(f"heartbeat {name} must be boolean")
            result[name] = value
        return result
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid heartbeat line: {exc}") from exc


def process_heartbeat(self, payload, port):
    with self.lock:
        now = datetime.now().isoformat(timespec="seconds")
        self._last_heartbeat_monotonic = self.clock()
        self.device.update({
            "connected": True,
            "port": port,
            "last_seen_at": now,
            "last_heartbeat_at": now,
            "uptime_ms": payload["uptime_ms"],
            "inference_ok": payload["inference_ok"],
            "camera_enabled": payload["camera_enabled"],
            "qr_enabled": payload["qr_enabled"],
            "error": None,
        })
        return self._state_payload()


def _state_payload(self, ignored=False):
    device = dict(self.device)
    heartbeat_age = (
        self.clock() - self._last_heartbeat_monotonic
        if self._last_heartbeat_monotonic is not None else None
    )
    device["responsive"] = bool(
        device["connected"] and heartbeat_age is not None and heartbeat_age <= 6.0
    )
    return {
        "mode": self.mode,
        "device": device,
        "message": self.message,
        "unknown_labels": list(self.unknown_labels),
        "cart": self.database.get_cart(),
        "orders": self.database.list_orders(5),
        "ignored": ignored,
    }
```

Keep the existing `mode`, message, unknown-label, and lock initialization after the shown constructor fields.

- [ ] **Step 4: Route heartbeat and make binary corruption fatal to the current connection**

```python
if line.startswith((CAMERA_HEADER_PREFIX + " ").encode("ascii")):
    try:
        byte_length, checksum = parse_camera_header(line)
        jpeg_bytes = self._read_exact(connection, byte_length)
        validate_camera_frame(jpeg_bytes, expected_checksum=checksum)
        self.camera_store.update(jpeg_bytes)
    except CameraFrameError as exc:
        self.camera_store.record_error(str(exc))
        raise
    continue

message_type = parse_json_message_type(line)
if message_type == "heartbeat":
    try:
        self.runtime.process_heartbeat(parse_heartbeat_line(line), port)
    except ValueError as exc:
        self.runtime.update_device(error=f"heartbeat processing failed: {exc}")
    continue
```

Extend the outer connection handler to catch `CameraFrameError` alongside serial exceptions, clear `connected` and `port`, then retry after `reconnect_delay`.

- [ ] **Step 5: Run focused tests and verify GREEN**

Run: `.venv\Scripts\python.exe -m pytest tests\test_serial.py tests\test_app.py tests\test_camera_frames.py -q -p no:cacheprovider`

Expected: all selected tests PASS, including reconnect and existing Base64 compatibility tests.

- [ ] **Step 6: Commit heartbeat support**

```powershell
git add app.py tests/test_serial.py tests/test_app.py
git commit -m "feat: track K230 heartbeat independently"
```

---

### Task 3: Raw K230 Preview Scheduler And Adaptive Quality

**Files:**
- Modify: `device/canmv_smart_cart.py:24-112,250-301`
- Test: `tests/test_snapshot_stabilizer.py`

**Interfaces:**
- Consumes: channel-1 preview image and `write_camera_packet(jpeg_bytes)`.
- Produces: `AdaptiveJpegQuality.update(elapsed_ms, frame_size) -> int`, raw packets every 1000 ms when affordable, and heartbeat JSON every 2000 ms.

- [ ] **Step 1: Write failing pure scheduler and AST contract tests**

```python
def test_new_device_transport_and_intervals_are_safe_defaults():
    namespace = load_device_camera_api()
    assert namespace["CAMERA_TRANSPORT"] == "raw-binary"
    assert namespace["CAMERA_FRAME_INTERVAL_MS"] == 1000
    assert namespace["HEARTBEAT_INTERVAL_MS"] == 2000
    assert namespace["CAMERA_JPEG_QUALITY"] == 60


def test_adaptive_quality_moves_only_after_sustained_pressure_or_headroom():
    quality = load_device_camera_api()["AdaptiveJpegQuality"](initial=60)
    assert [quality.update(1100, 60000) for _ in range(2)] == [60, 55]
    assert [quality.update(300, 20000) for _ in range(3)] == [55, 55, 60]
    for _ in range(20):
        quality.update(2000, 120000)
    assert quality.value == 50
```

- [ ] **Step 2: Run device tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py -q -p no:cacheprovider`

Expected: FAIL on old transport/interval constants and missing `AdaptiveJpegQuality`.

- [ ] **Step 3: Implement the bounded quality controller**

```python
CAMERA_JPEG_QUALITY = 60
CAMERA_FRAME_INTERVAL_MS = 1000
HEARTBEAT_INTERVAL_MS = 2000
CAMERA_TRANSPORT = "raw-binary"


class AdaptiveJpegQuality:
    def __init__(self, initial=60, minimum=50, maximum=75):
        self.value = initial
        self.minimum = minimum
        self.maximum = maximum
        self.pressure_count = 0
        self.headroom_count = 0

    def update(self, elapsed_ms, frame_size):
        pressured = elapsed_ms >= CAMERA_FRAME_INTERVAL_MS or frame_size > 96 * 1024
        headroom = elapsed_ms <= 400 and frame_size < 48 * 1024
        self.pressure_count = self.pressure_count + 1 if pressured else 0
        self.headroom_count = self.headroom_count + 1 if headroom else 0
        if self.pressure_count >= 2:
            self.value = max(self.minimum, self.value - 5)
            self.pressure_count = 0
        elif self.headroom_count >= 3:
            self.value = min(self.maximum, self.value + 5)
            self.headroom_count = 0
        return self.value
```

Change `capture_camera_preview(pipeline, quality)` so the caller supplies the current quality and existing tests can assert `preview.compress(quality=quality)`.

- [ ] **Step 4: Add heartbeat and measured one-frame-at-a-time scheduling**

```python
quality = AdaptiveJpegQuality()
last_camera_frame_ms = time.ticks_add(time.ticks_ms(), -CAMERA_FRAME_INTERVAL_MS)
last_heartbeat_ms = time.ticks_add(time.ticks_ms(), -HEARTBEAT_INTERVAL_MS)

# Inside the existing loop, after snapshot JSON and before pl.show_image():
now_ms = time.ticks_ms()
if time.ticks_diff(now_ms, last_heartbeat_ms) >= HEARTBEAT_INTERVAL_MS:
    last_heartbeat_ms = now_ms
    print(ujson.dumps({
        "type": "heartbeat",
        "uptime_ms": now_ms,
        "inference_ok": True,
        "camera_enabled": True,
        "qr_enabled": False,
    }))
    flush_standard_output()

if time.ticks_diff(now_ms, last_camera_frame_ms) >= CAMERA_FRAME_INTERVAL_MS:
    last_camera_frame_ms = now_ms
    started_ms = time.ticks_ms()
    try:
        jpeg_bytes = capture_camera_preview(pl, quality.value)
        if 4 <= len(jpeg_bytes) <= CAMERA_MAX_BYTES:
            write_camera_packet(jpeg_bytes)
        quality.update(time.ticks_diff(time.ticks_ms(), started_ms), len(jpeg_bytes))
    except Exception as camera_exc:
        print(ujson.dumps({"type": "camera_error", "message": str(camera_exc)}))
        flush_standard_output()
```

Do not move or alter YOLO inference, `pl.show_image()`, five-frame stabilization, or the existing `finally` cleanup.

- [ ] **Step 5: Run device and host protocol tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py tests\test_serial.py tests\test_camera_frames.py -q -p no:cacheprovider`

Run: `.venv\Scripts\python.exe -m compileall device\canmv_smart_cart.py`

Expected: tests PASS and compileall exits 0. This does not validate CanMV image compression or real USB throughput.

- [ ] **Step 6: Commit the device scheduler**

```powershell
git add device/canmv_smart_cart.py tests/test_snapshot_stabilizer.py
git commit -m "feat: stream adaptive K230 preview frames"
```

---

### Task 4: Non-Overlapping Browser Frames And Independent Telemetry

**Files:**
- Modify: `templates/index.html:31-99`
- Modify: `static/app.js:1-217,505-520`
- Modify: `static/style.css`
- Test: `tests/test_app.py`
- Test: `tests/browser_dashboard.cjs`

**Interfaces:**
- Consumes: `state.device.responsive`, `state.camera.{sequence,fps,stale,resolution,byte_size}`.
- Produces: DOM IDs `server-build`, `heartbeat-status`, `vision-status`, `camera-fps`; `loadCameraFrame(sequence)` permits one fetch and one pending latest sequence.

- [ ] **Step 1: Add failing HTML and browser behavior tests**

```python
def test_dashboard_exposes_independent_device_and_camera_status(client):
    html = client.get("/").get_data(as_text=True)
    for element_id in ("server-build", "heartbeat-status", "vision-status", "camera-fps"):
        assert f'id="{element_id}"' in html
    source = Path("static/app.js").read_text(encoding="utf-8")
    assert "cameraFetchInFlight" in source
    assert "URL.revokeObjectURL" in source
    assert "电脑端服务未运行" in source
```

Add a Playwright route that delays sequence 1, publishes sequence 2 during the delay, and asserts only sequence 2 remains visible after both responses complete.

- [ ] **Step 2: Run frontend tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q -p no:cacheprovider`

Expected: FAIL because the independent telemetry IDs and fetch-based image loader are absent.

- [ ] **Step 3: Add independent telemetry markup**

```html
<span class="meta-label">版本</span>
<strong id="server-build">等待服务</strong>
<div class="status-item">
  <span class="status-label">设备响应</span>
  <strong id="heartbeat-status" class="status-value">等待心跳</strong>
</div>
<div class="status-item">
  <span class="status-label">视觉识别</span>
  <strong id="vision-status" class="status-value">等待快照</strong>
</div>
```

Add `<span id="camera-fps">0.00 FPS</span>` to `.camera-caption`. Keep all existing IDs used by current tests and operations.

- [ ] **Step 4: Implement latest-only frame fetch and readable request errors**

```javascript
let cameraFetchInFlight = false;
let pendingCameraSequence = null;
let currentCameraObjectUrl = null;

async function loadCameraFrame(sequence) {
  if (cameraFetchInFlight) {
    pendingCameraSequence = sequence;
    return;
  }
  cameraFetchInFlight = true;
  try {
    const response = await fetch(`/api/camera/frame?sequence=${encodeURIComponent(sequence)}`, { cache: "no-store" });
    if (!response.ok) throw new Error("摄像画面暂时没有更新");
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const previous = currentCameraObjectUrl;
    currentCameraObjectUrl = objectUrl;
    byId("camera-frame").src = objectUrl;
    requestedCameraSequence = sequence;
    if (previous) URL.revokeObjectURL(previous);
  } finally {
    cameraFetchInFlight = false;
    const next = pendingCameraSequence;
    pendingCameraSequence = null;
    if (next !== null && next !== requestedCameraSequence) void loadCameraFrame(next);
  }
}

function readableRequestError(error) {
  return error instanceof TypeError ? "电脑端服务未运行或网页无法访问" : error.message;
}
```

Call `loadCameraFrame(camera.sequence)` from `renderCamera`. Render `camera.stale` as “画面已停滞” while leaving `device-status` based only on `device.connected`. Render heartbeat health from `device.responsive`, `camera-fps` as `${Number(camera.fps || 0).toFixed(2)} FPS`, and `server-build` from `state.server.build_id`. Bump `APP_BUILD_ID` to `smart-cart-intelligence-preview-v1`, so a stale Flask process is obvious on the page.

- [ ] **Step 5: Add stable responsive styles**

```css
.camera-caption {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 8px 16px;
  align-items: center;
}

.status-item {
  min-width: 0;
}

.status-value {
  overflow-wrap: anywhere;
}

@media (max-width: 640px) {
  .camera-caption {
    grid-template-columns: 1fr;
  }
}
```

- [ ] **Step 6: Run frontend and complete phase-one tests**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-preview-phase -p no:cacheprovider`

Run: `node tests\browser_dashboard.cjs`

Expected: all tests PASS; browser checks show no overlap and verify the delayed old frame cannot replace the latest sequence.

- [ ] **Step 7: Commit browser telemetry**

```powershell
git add templates/index.html static/app.js static/style.css tests/test_app.py tests/browser_dashboard.cjs
git commit -m "feat: show independent K230 preview health"
```

---

### Task 5: Phase-One Documentation And Hardware Gate

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: final phase-one protocol and status fields.
- Produces: exact deployment, diagnostics, and rollback instructions.

- [ ] **Step 1: Add the exact operator sequence**

```markdown
1. In CanMV IDE, run `device/canmv_smart_cart.py` temporarily and confirm no traceback.
2. Save the complete verified script as `/sdcard/main.py`.
3. Reset the K230 and confirm LCD recognition starts without clicking Run.
4. Close CanMV IDE.
5. Start Flask with the detected COM port and `SERIAL_BAUDRATE=115200`.
6. Confirm `设备在线`, a heartbeat within 6 seconds, and a 480 x 360 frame before scanning products.
```

Document that raw frames use `SCIMG/1`, the target is 1-2 FPS, and a measured lower rate is not “fixed” until compression time and USB write time are separately recorded.

- [ ] **Step 2: Run final desktop verification**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-preview-final -p no:cacheprovider`

Run: `.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py voice.py`

Run: `git diff --check`

Expected: every automated test passes; compileall and diff check exit 0.

- [ ] **Step 3: Perform and record the physical K230 checkpoint**

```text
PASS only if: three cold boots show LCD and YOLO; COM reconnect works after unplug/replug;
480 x 360 frames run for ten minutes without increasing delay; item add/remove and checkout
remain responsive. Record measured FPS, average JPEG bytes, and any CanMV traceback.
```

Do not start the QR plan until this gate passes. If it fails, set `CAMERA_TRANSPORT = "json-base64"` and `CAMERA_FRAME_INTERVAL_MS = 3000` to restore the previous preview while preserving heartbeat diagnostics.

- [ ] **Step 4: Commit phase-one documentation**

```powershell
git add README.md
git commit -m "docs: add adaptive preview acceptance steps"
```
