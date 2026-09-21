# WeChat WiFi Event Cart Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add scan-once cart semantics, manual cart quantity controls, a configurable WiFi video entry point, and a WeChat Mini Program frontend while preserving the existing USB serial fallback.

**Architecture:** The K230 emits idempotent `scan_event` JSON lines for cart additions while retaining legacy snapshot support. Flask and SQLite own persistent cart state and manual mutations. A separate video configuration advertises a verified browser-compatible stream without proxying unknown RTSP data, and `wxapp/` consumes the same host APIs.

**Tech Stack:** CanMV MicroPython, Python 3, Flask, SQLite, pytest, vanilla JavaScript, WeChat Mini Program WXML/WXSS.

## Global Constraints

- Do not write unverified WiFi or video APIs into `/sdcard/main.py`.
- Do not store the hotspot SSID or password in the repository.
- Keep USB serial heartbeat and Base64 JPEG preview as a fallback.
- Keep legacy `snapshot` behavior compatible for existing tests and simulator flows.
- Network video failure must not mark the serial device offline.
- Use `640 x 480` and `10-15 FPS` as the first real-device video acceptance target.

---

### Task 1: Scan Event And Persistent Vision Cart

**Files:**
- Modify: `database.py`
- Modify: `app.py`
- Modify: `tests/test_database.py`
- Modify: `tests/test_app.py`
- Modify: `tests/test_serial.py`

**Interfaces:**
- Produces: `Database.add_vision_item(label, quantity=1)` returning `{"cart": ..., "product": ...}`.
- Produces: `parse_scan_event_line(line)` returning `label`, `event_id`, and optional `confidence`.
- Produces: `CartRuntime.process_scan_event(payload, source="serial", port=None)`.

- [ ] **Step 1: Write failing database tests**

Add tests proving that two independent vision additions produce quantity two and that an unknown label raises `ValueError`.

- [ ] **Step 2: Run the focused database tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_database.py -q --basetemp=work\pytest-event-db -p no:cacheprovider`

Expected: FAIL because `add_vision_item` does not exist.

- [ ] **Step 3: Implement additive vision quantity**

Add a transaction that resolves an active `recognition_mode='vision'` product, increments `vision_quantity`, and returns the updated cart and product.

- [ ] **Step 4: Write and run failing parser/runtime tests**

Cover valid events, missing labels, invalid confidence, duplicate `event_id`, unknown products, and HTTP events not marking a physical device online.

- [ ] **Step 5: Implement parser, deduplication, runtime, and serial dispatch**

Add a bounded recent-event set and dispatch `scan_event` before the legacy `snapshot` branch in `SerialSnapshotReader._run`.

- [ ] **Step 6: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_app.py tests\test_serial.py -q --basetemp=work\pytest-event-host -p no:cacheprovider`

Expected: PASS.

### Task 2: Manual Decrement And Remove

**Files:**
- Modify: `database.py`
- Modify: `app.py`
- Modify: `tests/test_database.py`
- Modify: `tests/test_app.py`

**Interfaces:**
- Produces: `Database.decrement_vision_item(product_id, quantity=1)` returning the cart.
- Produces: `Database.remove_cart_item(product_id)` returning the cart.
- Produces: `POST /api/cart/items/<product_id>/decrement`.
- Produces: `POST /api/cart/items/<product_id>/remove`.

- [ ] **Step 1: Write failing mutation tests**

Cover decrement to a positive quantity, decrement to zero, removing a row, missing products, boolean quantities, and total-price recalculation.

- [ ] **Step 2: Run focused tests and verify failure**

Run: `.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_app.py -q --basetemp=work\pytest-manual-cart-red -p no:cacheprovider`

Expected: FAIL because mutation methods and routes are absent.

- [ ] **Step 3: Implement database mutations and Flask routes**

Decrement only `vision_quantity`; delete a cart row only when both source quantities are zero. The remove route deletes the complete cart row after validating that it exists.

- [ ] **Step 4: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_app.py -q --basetemp=work\pytest-manual-cart-green -p no:cacheprovider`

Expected: PASS.

### Task 3: Device Scan Event Mode

**Files:**
- Modify: `device/canmv_smart_cart.py`
- Modify: `tests/test_snapshot_stabilizer.py`

**Interfaces:**
- Produces: `ScanEventTracker.update(stable_snapshot)` returning new label events.
- Produces: `CART_MESSAGE_MODE = "scan-event"` with legacy `snapshot` fallback.

- [ ] **Step 1: Write failing static and behavioral tests**

Cover one event for first appearance, no duplicate while stable, another event after a stable empty state, and one event for each count increase.

- [ ] **Step 2: Run focused tests and verify failure**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py -q --basetemp=work\pytest-device-events-red -p no:cacheprovider`

Expected: FAIL because the event tracker is absent.

- [ ] **Step 3: Implement event tracking and JSON output**

Use the existing five-frame `SnapshotStabilizer`. Emit one unique event for each positive stable count delta; decreasing or empty snapshots only reset local presence and never send removal events.

- [ ] **Step 4: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py -q --basetemp=work\pytest-device-events-green -p no:cacheprovider`

Expected: PASS.

### Task 4: Configurable Network Video Entry

**Files:**
- Modify: `app.py`
- Modify: `templates/index.html`
- Modify: `static/app.js`
- Modify: `static/style.css`
- Modify: `tests/test_app.py`
- Modify: `tests/browser_dashboard.cjs`

**Interfaces:**
- Consumes: `VIDEO_STREAM_URL` and `VIDEO_STREAM_KIND` environment variables.
- Produces: `GET /api/video/config` with `enabled`, `kind`, `url`, and `fallback`.

- [ ] **Step 1: Write failing API and browser tests**

Cover disabled configuration by default, supported `mjpeg`, `hls`, and `live` kinds, rejection of unsupported schemes, and serial-preview fallback when disabled.

- [ ] **Step 2: Run focused tests and verify failure**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q --basetemp=work\pytest-video-config-red -p no:cacheprovider`

Expected: FAIL because the video configuration endpoint is absent.

- [ ] **Step 3: Implement configuration and browser selection**

Return configuration only; do not proxy or fetch the device URL. Use the existing image element for MJPEG and retain `/api/camera/frame` for fallback. Keep unsupported video kinds disabled.

- [ ] **Step 4: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q --basetemp=work\pytest-video-config-green -p no:cacheprovider`

Expected: PASS.

### Task 5: WeChat Mini Program

**Files:**
- Create: `wxapp/project.config.json`
- Create: `wxapp/app.js`
- Create: `wxapp/app.json`
- Create: `wxapp/app.wxss`
- Create: `wxapp/utils/api.js`
- Create: `wxapp/pages/cart/index.js`
- Create: `wxapp/pages/cart/index.json`
- Create: `wxapp/pages/cart/index.wxml`
- Create: `wxapp/pages/cart/index.wxss`
- Create: `wxapp/pages/orders/index.js`
- Create: `wxapp/pages/orders/index.json`
- Create: `wxapp/pages/orders/index.wxml`
- Create: `wxapp/pages/orders/index.wxss`
- Create: `wxapp/pages/settings/index.js`
- Create: `wxapp/pages/settings/index.json`
- Create: `wxapp/pages/settings/index.wxml`
- Create: `wxapp/pages/settings/index.wxss`
- Create: `tests/test_wxapp.py`

**Interfaces:**
- Consumes: Flask state, orders, checkout, decrement, remove, and video-config APIs.
- Produces: a no-build WeChat Mini Program project using `touristappid` for local developer-tool import.

- [ ] **Step 1: Write failing structure tests**

Check that every declared page exists, API calls use the configurable base URL, no hotspot credential appears, cart rows expose decrement/remove, and settings persist with `wx.setStorageSync`.

- [ ] **Step 2: Run focused tests and verify failure**

Run: `.venv\Scripts\python.exe -m pytest tests\test_wxapp.py -q --basetemp=work\pytest-wxapp-red -p no:cacheprovider`

Expected: FAIL because `wxapp/` does not exist.

- [ ] **Step 3: Implement the Mini Program files**

Use a one-second state poll only while the cart page is visible. Disable mutation controls while requests run. Route API failures to a visible status line and `wx.showToast`. Read the host address from settings instead of hard-coding a LAN IP.

- [ ] **Step 4: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests\test_wxapp.py -q --basetemp=work\pytest-wxapp-green -p no:cacheprovider`

Expected: PASS.

### Task 6: Documentation And Full Verification

**Files:**
- Modify: `README.md`
- Create: `docs/wechat-mini-program-setup.md`

**Interfaces:**
- Produces: exact Windows, hotspot, WeChat Developer Tools, and K230 acceptance steps without including credentials.

- [ ] **Step 1: Document host and Mini Program startup**

Include `ipconfig`, Flask `0.0.0.0:5000`, settings-page API base entry, developer-tool domain validation, and the fact that production requires HTTPS.

- [ ] **Step 2: Document the hardware video gate**

Require a temporary CanMV WiFi video sample, computer reachability, continuous VLC/browser playback, and only then integration into the board project copy.

- [ ] **Step 3: Run full verification**

Run: `.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=work\pytest-wechat-release`

Run: `.venv\Scripts\python.exe -m compileall -q app.py camera_frames.py database.py qr_codes.py voice.py device\canmv_smart_cart.py`

Run: `git diff --check`

Expected: all commands exit zero. Physical WiFi video remains pending until real-board testing.
