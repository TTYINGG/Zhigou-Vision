# Smart Cart Integration And Competition Acceptance Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove the upgraded preview, YOLO cart, QR cart, voice conversation, checkout, history, and reconnect behavior work together as one competition-ready system.

**Architecture:** Add one cross-subsystem test that drives the same runtime and API contracts used in production, extend browser checks for all independent statuses, then run desktop and physical acceptance gates. This phase changes no K230 media architecture unless evidence from the physical matrix requires a narrowly reviewed tuning adjustment.

**Tech Stack:** Python 3, Flask test client, SQLite, fake pyserial stream, pytest, Node.js Playwright, CanMV IDE, physical Lushan Pi K230.

## Global Constraints

- Plans must be executed in order: preview transport, QR sources, voice conversation, then integration.
- All prior automated tests stay enabled; do not delete a test to make integration pass.
- Existing order history must remain intact through all starts and migrations.
- A camera or QR error cannot set an open serial device offline.
- HTTP simulator activity cannot claim a physical device is online.
- No desktop test may be reported as proof of K230 boot, image conversion, USB throughput, or LCD behavior.
- Any physical tuning must keep preview at 480 x 360, YOLO at 224 x 224, LCD at 800 x 480, JPEG within 128 KiB, and five-frame stabilization.
- Preserve existing working-tree changes and review staged content before commits.

## File Structure

- Create `tests/test_competition_flow.py`: end-to-end host workflow using real Database, CartRuntime, CameraFrameStore, QR parser, and voice API.
- Modify `tests/browser_dashboard.cjs`: independent status, latest-frame, QR removal, voice confirmation, checkout, and responsive layout flow.
- Modify `tests/test_app.py`: final public API and DOM contract.
- Modify `README.md`: single competition runbook, rollback table, measured hardware results section.
- Modify `.superpowers/sdd/task-2-report.md`: record automated and physical evidence without claiming unrun checks.

---

### Task 1: Cross-Subsystem Competition Flow Test

**Files:**
- Create: `tests/test_competition_flow.py`

**Interfaces:**
- Consumes: `create_app`, `CartRuntime.process_heartbeat`, `process_snapshot`, `process_qr_event`, camera store, voice API, and checkout API.
- Produces: one deterministic proof that all host-side sources merge and an order snapshots the combined quantities.

- [ ] **Step 1: Write the complete host competition flow**

```python
from app import create_app
from camera_frames import CameraFrameStore

JPEG_480_360 = (
    b"\xff\xd8\xff\xc0\x00\x11\x08\x01\x68\x01\xe0\x03\x01\x11\x00\x02\x11\x00\x03\x11\x00\xff\xd9"
)


def test_complete_competition_flow(tmp_path):
    camera = CameraFrameStore()
    app = create_app(database_path=tmp_path / "competition.db", camera_store=camera)
    app.config.update(TESTING=True)
    client = app.test_client()
    runtime = app.extensions["cart_runtime"]

    runtime.update_device(connected=True, port="COM3", error=None)
    runtime.process_heartbeat({
        "uptime_ms": 2000,
        "inference_ok": True,
        "camera_enabled": True,
        "qr_enabled": True,
    }, "COM3")
    camera.update(JPEG_480_360)
    runtime.process_snapshot({"apple": 1}, source="serial", port="COM3")
    runtime.process_qr_event("SCART:9001", port="COM3")

    state = client.get("/api/state").get_json()
    assert state["device"]["connected"] is True
    assert state["device"]["port"] == "COM3"
    assert state["camera"]["resolution"] == "480 x 360"
    assert state["cart"]["item_count"] == 2
    by_sku = {item["sku"]: item for item in state["cart"]["items"]}
    assert by_sku["1001"]["vision_quantity"] == 1
    assert by_sku["9001"]["qr_quantity"] == 1

    question = client.post("/api/voice/command", json={
        "text": "车里都有啥", "conversation_id": "browser_competition"
    }).get_json()
    assert "苹果" in question["text"]
    assert "平板电脑" in question["text"]

    pending = client.post("/api/voice/command", json={
        "text": "帮我结账", "conversation_id": "browser_competition"
    }).get_json()
    assert pending["confirmation_required"] is True

    confirmed = client.post("/api/voice/command", json={
        "text": "确认", "conversation_id": "browser_competition"
    })
    assert confirmed.status_code == 201
    payload = confirmed.get_json()
    assert payload["state"]["cart"]["item_count"] == 0
    assert payload["state"]["orders"][0]["item_count"] == 2
    assert payload["state"]["mode"] == "awaiting_clear"

    runtime.process_snapshot({}, source="serial", port="COM3")
    assert client.get("/api/state").get_json()["mode"] == "shopping"
```

- [ ] **Step 2: Run the new test and verify its first real integration failure**

Run: `.venv\Scripts\python.exe -m pytest tests\test_competition_flow.py -vv -p no:cacheprovider`

Expected: PASS if the first three plans are complete. If it fails, keep the test unchanged and fix the owning subsystem in its focused file and focused tests before rerunning this integration test.

- [ ] **Step 3: Add error-isolation assertions**

```python
def test_camera_and_qr_errors_do_not_override_open_serial_state(client):
    runtime = client.application.extensions["cart_runtime"]
    camera = client.application.extensions["camera_store"]
    runtime.update_device(connected=True, port="COM7", error=None)
    camera.record_error("checksum mismatch")
    runtime.record_qr_error("decoder unavailable")

    state = client.get("/api/state").get_json()
    assert state["device"]["connected"] is True
    assert state["device"]["port"] == "COM7"
    assert state["camera"]["error"] == "checksum mismatch"
    assert state["qr"]["error"] == "decoder unavailable"
```

Use the existing `client` fixture or add a local fixture that calls `create_app(tmp_path / "error.db")`; do not share a database between tests.

- [ ] **Step 4: Run full host tests and commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_competition_flow.py tests\test_app.py tests\test_database.py tests\test_serial.py tests\test_voice.py tests\test_voice_sessions.py tests\test_qr_codes.py -q -p no:cacheprovider`

Expected: all selected tests PASS.

```powershell
git add tests/test_competition_flow.py
git commit -m "test: cover complete smart cart competition flow"
```

---

### Task 2: Final Browser Workflow And Responsive Evidence

**Files:**
- Modify: `tests/browser_dashboard.cjs`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: final `/api/state`, frame, QR removal, and voice response contracts.
- Produces: screenshots and assertions at 1440 x 900, 1024 x 768, and 390 x 844.

- [ ] **Step 1: Add final DOM/API contract assertions**

```python
def test_final_dashboard_contract(client):
    html = client.get("/").get_data(as_text=True)
    for element_id in (
        "server-build", "device-status", "device-port", "heartbeat-status", "vision-status",
        "camera-frame", "camera-status", "camera-fps", "qr-status", "qr-last",
        "cart-items", "item-count", "total-amount", "voice-state",
        "voice-toggle", "voice-input", "voice-send", "recent-orders",
    ):
        assert f'id="{element_id}"' in html
```

- [ ] **Step 2: Add one complete browser route scenario**

```javascript
const finalState = {
  mode: "shopping",
  device: {
    connected: true,
    port: "COM3",
    responsive: true,
    last_snapshot: { apple: 1 },
    last_snapshot_source: "serial",
    error: null,
  },
  camera: {
    available: true,
    sequence: 7,
    resolution: "480 x 360",
    width: 480,
    height: 360,
    byte_size: 24576,
    fps: 1.25,
    stale: false,
    error: null,
  },
  qr: { available: true, last_sku: "9001", last_result: "平板电脑", error: null },
  cart: {
    item_count: 2,
    total_display: "¥2502.50",
    items: [
      { product_id: 1, sku: "1001", name: "苹果", recognition_label: "apple", vision_quantity: 1, qr_quantity: 0, quantity: 1, subtotal_display: "¥3.50" },
      { product_id: 33, sku: "9001", name: "平板电脑", recognition_label: "tablet", vision_quantity: 0, qr_quantity: 1, quantity: 1, subtotal_display: "¥2499.00" },
    ],
  },
  orders: [],
  unknown_labels: [],
  ignored: false,
  message: "系统运行正常。",
};
```

Route `/api/state` to this payload, route the camera image, assert each independent status, click the QR minus button and assert its API request, then send “帮我结账” followed by “确认” and assert the visible voice state transitions from “等待确认” to “完成”.

- [ ] **Step 3: Add overlap and camera pixel checks at all viewports**

```javascript
async function assertNoOverlap(page, selectors) {
  const boxes = await Promise.all(selectors.map((selector) => page.locator(selector).boundingBox()));
  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i]; const b = boxes[j];
      if (!a || !b) continue;
      const overlaps = a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;
      assert(!overlaps, `${selectors[i]} overlaps ${selectors[j]}`);
    }
  }
}
```

Check only sibling controls expected not to overlap, not nested containers. Use a screenshot and `naturalWidth > 0 && naturalHeight > 0` to prove the preview is nonblank and decoded.

- [ ] **Step 4: Run browser and Flask contract tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q -p no:cacheprovider`

Run: `node tests\browser_dashboard.cjs`

Expected: pytest and Node exit 0; screenshots exist for all three viewports with no clipped controls or overlapping text.

- [ ] **Step 5: Commit final browser verification**

```powershell
git add tests/test_app.py tests/browser_dashboard.cjs
git commit -m "test: verify final smart cart dashboard flow"
```

---

### Task 3: Automated Release Gate

**Files:**
- Verify: all Python, JavaScript, HTML, CSS, tests, and documentation.

**Interfaces:**
- Produces: reproducible desktop evidence before physical deployment.

- [ ] **Step 1: Run the complete Python suite twice**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-release-1 -p no:cacheprovider`

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-release-2 -p no:cacheprovider`

Expected: both runs pass with identical test counts; the second run catches leaked global serial readers, stale databases, and order-dependent tests.

- [ ] **Step 2: Run syntax and content checks**

Run: `.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py qr_codes.py voice.py voice_sessions.py`

Run: `git diff --check`

Run: `node --check static\app.js`

Run: `node --check tests\browser_dashboard.cjs`

Expected: every command exits 0.

- [ ] **Step 3: Start a no-hardware visual server**

Run: `.venv\Scripts\python.exe -c "from app import create_app; create_app(database_path=r'work\release-visual.db', start_serial=False).run(host='127.0.0.1', port=5001, debug=False)"`

Expected: server remains running at `http://127.0.0.1:5001/`. If port 5001 is occupied, select the next unused port and pass the same URL through `SMART_CART_URL` to browser tests.

- [ ] **Step 4: Run the browser release check against the real server**

Run: `$env:SMART_CART_URL = "http://127.0.0.1:5001"; $env:SCREENSHOT_DIR = "work\release-screenshots"; node tests\browser_dashboard.cjs`

Expected: browser checks exit 0 and screenshots show the actual Flask build, not a stale process.

- [ ] **Step 5: Record exact automated evidence**

Run both release suites with PowerShell capture enabled:

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider 2>&1 | Tee-Object -FilePath work\pytest-release-run-1.txt
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider 2>&1 | Tee-Object -FilePath work\pytest-release-run-2.txt
```

Then append the captured final summary lines and the already-executed compile, JavaScript, and browser results to `.superpowers/sdd/task-2-report.md`. Mark the physical K230 checks as pending until Task 4 is executed; never record a command as passed before its exit code is zero.

---

### Task 4: Physical K230 Acceptance Matrix

**Files:**
- Modify: `.superpowers/sdd/task-2-report.md`
- Modify: `README.md`

**Interfaces:**
- Produces: measured FPS, JPEG size, boot/reconnect evidence, QR behavior, and competition operator runbook.

- [ ] **Step 1: Deploy through the safe CanMV sequence**

```text
1. Open `device/canmv_smart_cart.py` in CanMV IDE.
2. Run it temporarily and capture the complete console output.
3. Confirm LCD, YOLO, 480 x 360 preview, heartbeat, and QR scan without traceback.
4. Save the complete script to the board as exactly `/sdcard/main.py`.
5. Reset without clicking Run; repeat cold boot three times.
6. Close CanMV IDE before Flask opens the COM port.
```

- [ ] **Step 2: Verify real connection and reconnect**

```powershell
[System.IO.Ports.SerialPort]::GetPortNames() | Sort-Object
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

Use the detected port instead of assuming COM3. Confirm online/port, heartbeat within six seconds, unplug/offline, and automatic online recovery after reconnect.

- [ ] **Step 3: Measure preview while exercising YOLO**

```text
Run for ten minutes. Record rolling FPS, average JPEG KB, minimum/maximum adaptive quality,
and whether cart updates remain responsive while frames transfer. PASS requires 480 x 360,
no growing visual delay, no black screen, and correct visual add/remove. The optimization target
is 1-2 FPS; a lower result requires measured compression/write diagnosis before tuning.
```

- [ ] **Step 4: Exercise QR and voice safety**

```text
QR: hold SCART:9001 visible for 10 seconds -> quantity 1; remove for two scan periods;
show again -> quantity 2; remove one from webpage -> quantity 1; empty YOLO snapshot must
not delete it.

Voice: run ten phrases covering summary, total, device, camera, QR removal, negation,
checkout request, checkout cancel, checkout confirm, and unrelated speech. No destructive
action may execute without explicit confirmation.
```

- [ ] **Step 5: Verify checkout and next-customer reset**

```text
Checkout one mixed visual + QR cart. Confirm the order contains both sources at correct prices,
the active cart clears, a non-empty visual snapshot keeps awaiting_clear, an empty stable
snapshot returns to shopping, and the next customer can scan the same QR after it leaves view.
```

- [ ] **Step 6: Update runbook and evidence with measured values**

In `README.md`, keep one final operator sequence and a rollback table:

```markdown
| Failure | Immediate rollback |
| --- | --- |
| Raw preview blocks cart | Set interval to 3000 ms; if still blocked, restore `json-base64` |
| QR API fails | Set `QR_ENABLED = False`; keep YOLO and preview |
| Browser speech unavailable | Use the same text input; shopping remains operational |
| LCD black | Restore last verified `/sdcard/main.py` and inspect the full traceback |
```

Record actual FPS, JPEG size, COM port, three boot results, QR checks, and voice checks in the evidence report.

- [ ] **Step 7: Run final diff review and commit evidence**

Run: `git diff --check`

Run: `git status --short`

Expected: diff check exits 0; status contains only intentional final documentation/evidence changes.

```powershell
git add README.md .superpowers/sdd/task-2-report.md
git commit -m "docs: record smart cart competition acceptance"
```

## Completion Criteria

- Three consecutive K230 cold boots complete without black screen or traceback.
- Flask owns the detected COM port, receives heartbeat, and recovers after unplug/replug.
- Browser preview is 480 x 360, does not accumulate old frames, and reports measured FPS.
- Visual item removal changes price after five stable frames.
- QR stays source-isolated, deduplicated, removable, and rearmable.
- Natural voice queries work; clear and checkout require unexpired confirmation.
- A mixed cart creates one correct immutable order and resets for the next customer.
- Full automated tests, compile checks, JS checks, browser checks, and diff checks pass.
