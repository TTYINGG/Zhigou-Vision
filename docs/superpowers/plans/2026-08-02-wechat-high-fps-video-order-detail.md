# WeChat High-FPS Video and Order Detail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a low-latency WiFi video path, robust Mini Program polling, and navigable historical order details without weakening the existing USB recognition and cart workflow.

**Architecture:** USB serial remains authoritative for K230 heartbeat and scan events. A separate `WiFiVideoReceiver` listens for framed JPEG records, stores only the latest valid frame, and exposes short-poll, MJPEG debug, status, and control APIs through Flask. The Mini Program serializes every request, pauses work outside the foreground, and caches order details only as a performance optimization.

**Tech Stack:** Python 3, Flask, SQLite, pytest, K230 CanMV MicroPython, WeChat Mini Program JavaScript/WXML/WXSS, Node syntax checks.

## Global Constraints

- Keep YOLO input on camera channel 2 at exactly `224 x 224`; WiFi preview uses the independent channel 1 at `640 x 480`.
- Keep LCD channel 0, YOLO inference, USB heartbeat, and USB `scan_event` behavior operational when WiFi or video fails.
- Do not add an unbounded frame queue. Both K230 and Windows retain at most one unsent or latest frame.
- Start at `10 FPS`; allow `15 FPS`, and treat `20 FPS` as an optional hardware-dependent ceiling, never a guaranteed result.
- Use a cooperative nonblocking K230 sender in the existing loop. Do not add an unverified MicroPython worker thread.
- Mini Program video and state loops must use serial recursive `setTimeout`; `setInterval` is forbidden.
- `onHide` and `onUnload` stop all polling; `onShow` starts a fresh status request before video polling resumes.
- WiFi credentials and the Windows host address belong only in `/sdcard/wifi_config.py`; never commit real credentials.
- Do not replace `/sdcard/main.py` until temporary CanMV IDE execution and a 10-minute physical-device validation pass.
- Keep `/sdcard/main_backup.py` available for immediate rollback.
- Preserve legacy `{ "error": "text" }` while adding stable `error_code` fields.

---

### Task 1: Framed WiFi Video Protocol and Latest-Frame Store

**Files:**
- Create: `wifi_video.py`
- Create: `tests/test_wifi_video.py`

**Interfaces:**
- Produces: `encode_record(record_type, sequence, width, height, payload) -> bytes` for tests and desktop tooling.
- Produces: `RecordParser.feed(data: bytes) -> list[VideoRecord]`, raising `VideoProtocolError` for an invalid body length or protocol version.
- Produces: `LatestFrameStore.accept(record, received_at=None) -> bool`, `get_frame() -> tuple[bytes, int] | None`, `status(now=None) -> dict`.
- Defines constants `TYPE_JPEG=1`, `TYPE_HEARTBEAT=2`, `TYPE_CONTROL=3`, `TYPE_CONTROL_ACK=4`, `PROTOCOL_VERSION=1`, and `MAX_BODY_LENGTH`.

- [ ] **Step 1: Write failing parser and framing tests**

```python
def test_parser_accepts_split_and_coalesced_records():
    first = encode_record(TYPE_HEARTBEAT, 1, 0, 0, b"")
    second = encode_record(TYPE_JPEG, 2, 640, 480, JPEG)
    parser = RecordParser()
    assert parser.feed(first[:3]) == []
    records = parser.feed(first[3:] + second)
    assert [record.sequence for record in records] == [1, 2]


def test_parser_rejects_unrecoverable_length():
    parser = RecordParser(max_body_length=1024)
    with pytest.raises(VideoProtocolError, match="length"):
        parser.feed(struct.pack("!I", 2048))


def test_crc_failure_is_counted_without_replacing_latest_frame():
    store = LatestFrameStore()
    good = decode_single(encode_record(TYPE_JPEG, 7, 640, 480, JPEG))
    bad = replace(good, sequence=8, payload_crc32=0)
    assert store.accept(good) is True
    assert store.accept(bad) is False
    assert store.get_frame() == (JPEG, 7)
    assert store.status()["crc_errors"] == 1
```

- [ ] **Step 2: Run protocol tests and confirm the expected import failure**

Run: `python -m pytest tests/test_wifi_video.py -v`

Expected: FAIL because `wifi_video` does not exist.

- [ ] **Step 3: Implement the fixed network-order record parser**

Use `struct.Struct("!BBIHHI")` for the 14-byte record header after the 4-byte body length. Validate `body_length == header_size + len(payload)`, `version == 1`, record type membership, and `body_length <= MAX_BODY_LENGTH`. Invalid lengths raise `VideoProtocolError` so the caller closes the connection; CRC failure is a validly framed rejected record and does not desynchronize the parser.

```python
@dataclass(frozen=True)
class VideoRecord:
    record_type: int
    version: int
    sequence: int
    width: int
    height: int
    payload_crc32: int
    payload: bytes


def encode_record(record_type, sequence, width, height, payload):
    payload = bytes(payload)
    header = RECORD_HEADER.pack(
        record_type, PROTOCOL_VERSION, sequence & 0xFFFFFFFF,
        width, height, zlib.crc32(payload) & 0xFFFFFFFF,
    )
    return LENGTH_HEADER.pack(len(header) + len(payload)) + header + payload
```

- [ ] **Step 4: Implement sequence-aware latest-frame state**

Track accepted frames, overwritten frames, sequence gaps, duplicates, out-of-order frames, CRC failures, JPEG marker failures, heartbeat time, actual FPS over a bounded timestamp deque, and stale state after 5 seconds. JPEG validity requires `b"\xff\xd8"` and `b"\xff\xd9"` markers. Sequence comparison must handle 32-bit wraparound.

- [ ] **Step 5: Run focused tests**

Run: `python -m pytest tests/test_wifi_video.py -v`

Expected: PASS for framing, split/coalesced input, CRC, JPEG validation, wraparound, duplicate, out-of-order, sequence-gap, heartbeat, and latest-frame overwrite tests.

---

### Task 2: TCP Receiver, Reconnection, Control Channel, and Concurrency

**Files:**
- Modify: `wifi_video.py`
- Modify: `tests/test_wifi_video.py`

**Interfaces:**
- Consumes: `RecordParser` and `LatestFrameStore` from Task 1.
- Produces: `WiFiVideoReceiver(host="0.0.0.0", port=8765, stale_after=5.0)` with `start()`, `stop()`, `status()`, `get_frame()`, `wait_for_frame(after_sequence, timeout)`, and `send_control(command, target_fps=None) -> dict`.
- Produces: a single active K230 TCP connection protected by locks; a new device connection closes the old connection cleanly.

- [ ] **Step 1: Write failing lifecycle, reconnect, and concurrent-reader tests**

```python
def test_receiver_reconnects_and_replaces_latest_frame(receiver):
    send_records(receiver.address, [jpeg_record(1, JPEG_A)])
    assert wait_until(lambda: receiver.get_frame()[1] == 1)
    send_records(receiver.address, [jpeg_record(2, JPEG_B)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_B, 2))


def test_concurrent_latest_frame_readers_do_not_consume_each_other(receiver):
    send_records(receiver.address, [jpeg_record(9, JPEG)])
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: receiver.get_frame(), range(40)))
    assert all(result == (JPEG, 9) for result in results)
```

- [ ] **Step 2: Run receiver tests and confirm they fail**

Run: `python -m pytest tests/test_wifi_video.py -k "receiver or concurrent or control" -v`

Expected: FAIL because `WiFiVideoReceiver` is not implemented.

- [ ] **Step 3: Implement the bounded receiver thread**

Use one daemon accept/read thread, socket timeouts so `stop()` is deterministic, a lock for active socket writes, and a `Condition` only to wake `/stream` consumers. On disconnect, keep the last frame but set connection stage to `reconnecting`; after 5 seconds without a complete record, expose `stale=True`. Never append frames to a queue.

- [ ] **Step 4: Implement control records**

Serialize compact UTF-8 JSON payloads:

```json
{"command":"START"}
{"command":"STOP"}
{"command":"TARGET_FPS","value":15}
```

Reject unsupported commands and FPS values outside `{10, 15, 20}` before writing. Return `{ "accepted": true, "command": "TARGET_FPS", "target_fps": 15 }` after a complete socket write; reflect later `control_ack` records in status.

- [ ] **Step 5: Verify reconnect, stop, control, malformed input, and concurrency**

Run: `python -m pytest tests/test_wifi_video.py -v`

Expected: PASS, including a simulated 3-second disconnect that leaves serial-independent receiver state recoverable.

---

### Task 3: Flask Video API and Stable Error Contract

**Files:**
- Modify: `app.py`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: an optional `video_receiver` injected into `create_app(..., video_receiver=None, start_video=None)`.
- Produces: `GET /api/video/status`, `GET /api/video/latest`, alias `GET /api/video/frame`, `GET /api/video/stream`, and `POST /api/video/control`.
- Preserves: `/api/camera/frame` as USB low-rate fallback and `device.connected` as serial-only status.

- [ ] **Step 1: Write failing endpoint and independence tests**

```python
def test_video_latest_returns_latest_jpeg_and_no_cache(video_client):
    video_client.video_store.accept(jpeg_record(12, JPEG))
    response = video_client.get("/api/video/latest?sequence=11")
    assert response.status_code == 200
    assert response.data == JPEG
    assert response.headers["X-Video-Sequence"] == "12"
    assert response.headers["Cache-Control"] == "no-store, max-age=0"


def test_video_offline_does_not_change_usb_device_state(client):
    before = client.get("/api/state").get_json()["device"]
    client.application.extensions["video_receiver"].mark_disconnected()
    after = client.get("/api/state").get_json()["device"]
    assert after["connected"] == before["connected"]
```

- [ ] **Step 2: Run focused Flask tests and confirm route failures**

Run: `python -m pytest tests/test_app.py -k "video or error_code" -v`

Expected: FAIL for the new routes and error fields.

- [ ] **Step 3: Integrate receiver lifecycle without blocking Flask**

Store the receiver at `app.extensions["video_receiver"]`. In production startup, bind `VIDEO_BIND_HOST` defaulting to `0.0.0.0` and `VIDEO_PORT` defaulting to `8765`; in tests, inject a fake receiver and avoid opening a real port. Register cleanup once and keep `app.run(..., threaded=True)`.

- [ ] **Step 4: Implement latest, stream, status, and control responses**

`/latest` returns `204` when the requested sequence is already current, `404` with `VIDEO_FRAME_UNAVAILABLE` before the first frame, and a noncached JPEG otherwise. `/stream` waits for a newer sequence before yielding `multipart/x-mixed-replace`; `/status` never waits. `/control` validates JSON and returns `VIDEO_CONTROL_REJECTED` when no K230 video socket exists.

- [ ] **Step 5: Add central JSON error helper and codes**

```python
def api_error(message, error_code, status):
    return jsonify({"error": message, "error_code": error_code}), status
```

Apply `INVALID_REQUEST` to malformed payloads, `CART_CONFLICT` to invalid cart transitions, `ORDER_NOT_FOUND` to missing orders, and the corresponding video codes to video failures. Preserve every existing human-readable `error` field.

- [ ] **Step 6: Test the API contract and concurrent latest-frame requests**

Run: `python -m pytest tests/test_app.py tests/test_wifi_video.py -v`

Expected: PASS, including multiple test clients fetching one latest frame without consuming or blocking each other.

---

### Task 4: K230 Cooperative WiFi Video Sender and Adaptive FPS

**Files:**
- Modify: `device/canmv_smart_cart.py`
- Modify: `device/wifi_config.example.py`
- Create: `tests/test_canmv_video_source.py`

**Interfaces:**
- Consumes private `/sdcard/wifi_config.py` fields `WIFI_SSID`, `WIFI_PASSWORD`, `VIDEO_HOST`, `VIDEO_PORT`.
- Produces pure helpers `crc32_bytes`, `pack_video_record`, `next_fps_level`, and source-testable `WifiVideoSender` behavior.
- Preserves current serial camera fallback behind an explicit low-rate fallback setting.

- [ ] **Step 1: Add failing source and pure-helper tests**

Use AST/source extraction so desktop CPython never imports CanMV-only modules.

```python
def test_device_script_keeps_camera_channels_separate():
    source = DEVICE.read_text(encoding="utf-8")
    assert "(640, 480)" in source
    assert "model_input_size=[224, 224]" in source
    assert "Display.ST7701" in source


def test_device_sender_has_no_thread_or_unbounded_queue():
    source = DEVICE.read_text(encoding="utf-8")
    assert "_thread" not in source
    assert "Queue(" not in source
    assert "TARGET_FPS" in source
```

- [ ] **Step 2: Run the new K230 source tests and confirm they fail**

Run: `python -m pytest tests/test_canmv_video_source.py -v`

Expected: FAIL because the TCP sender and `640 x 480` preview are not present.

- [ ] **Step 3: Extend private configuration loading**

Return a dictionary instead of exposing credentials in logs. Missing or invalid `VIDEO_HOST`/`VIDEO_PORT` disables only WiFi video. Update `device/wifi_config.example.py` with placeholders only:

```python
WIFI_SSID = "your-hotspot"
WIFI_PASSWORD = "your-password"
VIDEO_HOST = "192.168.1.100"
VIDEO_PORT = 8765
```

- [ ] **Step 4: Implement protocol packing with K230-compatible modules**

Prefer `struct.pack` and `binascii.crc32`/`ubinascii.crc32` when available. Include a small table-driven CRC32 fallback only if the firmware lacks CRC32. Emit exactly the Task 1 protocol in network byte order and cap JPEG records before allocation or send.

- [ ] **Step 5: Implement cooperative connect, send, heartbeat, and controls**

The sender owns one socket, one current frame, send offset, sequence, reconnect deadline, last heartbeat time, target FPS, and counters. Each loop iteration performs bounded work; socket timeout/blocking is kept short. New JPEG bytes replace an unsent old frame. A send timeout drops that frame and schedules reconnect without blocking YOLO or USB output. Parse `START`, `STOP`, and `TARGET_FPS`, then send `control_ack`.

- [ ] **Step 6: Implement conservative adaptive FPS**

Start at 10. Promote one level only after a sustained healthy window with low encode/send time and no consecutive failures. Demote immediately on timeout, repeated frame replacement, or loop pressure. Clamp all local and remote targets to `{10, 15, 20}` and keep JPEG quality initially at 60 within a conservative bounded range.

- [ ] **Step 7: Integrate camera channel 1 without touching YOLO channel 2**

Configure channel 1 for `640 x 480` preview and JPEG generation; preserve channel 0 LCD and channel 2 `224 x 224` inference. On any WiFi-video exception, report a concise status and continue USB scan events. Do not print credentials.

- [ ] **Step 8: Run desktop device-source and regression tests**

Run: `python -m pytest tests/test_canmv_video_source.py tests/test_serial.py tests/test_snapshot_stabilizer.py -v`

Expected: PASS. This proves source structure and pure helpers only; it does not claim hardware success.

---

### Task 5: Mini Program Serial Polling, Video State, and Backoff

**Files:**
- Modify: `wxapp/utils/api.js`
- Modify: `wxapp/pages/cart/index.js`
- Modify: `wxapp/pages/cart/index.wxml`
- Modify: `wxapp/pages/cart/index.wxss`
- Modify: `wxapp/pages/settings/index.js`
- Modify: `wxapp/pages/settings/index.wxml`
- Modify: `tests/test_wxapp.py`

**Interfaces:**
- Consumes: `/api/state`, `/api/video/status`, `/api/video/latest`, `/api/video/control`.
- Produces: one serialized state loop and one serialized image loop, both foreground-only.
- Produces: API errors carrying both `message` and `code`.

- [ ] **Step 1: Replace old source assertions with failing behavioral structure tests**

```python
def test_cart_polling_is_serial_and_stops_outside_foreground():
    source = read("pages/cart/index.js")
    assert "setInterval" not in source
    assert "setTimeout" in source
    assert "stateRequestInFlight" in source
    assert "videoRequestInFlight" in source
    assert "onHide" in source and "onUnload" in source
    assert "clearTimeout" in source


def test_video_image_drives_next_poll_only_after_load_or_error():
    template = read("pages/cart/index.wxml")
    assert 'bindload="handleVideoLoad"' in template
    assert 'binderror="handleVideoError"' in template
```

- [ ] **Step 2: Run Mini Program tests and confirm old `setInterval` fails**

Run: `python -m pytest tests/test_wxapp.py -v`

Expected: FAIL because the current page still uses `setInterval` and has no image-load loop.

- [ ] **Step 3: Preserve `error_code` in `utils/api.js`**

Create an `Error` with `error.code = response.data.error_code || ""` and `error.statusCode`. Keep base URL validation and local persistence unchanged.

- [ ] **Step 4: Implement serialized state polling**

On `onShow`, set `pageVisible=true`, request `/api/state`, then schedule the next request with `setTimeout` only from `.finally()`. Guard with `stateRequestInFlight`. `onHide` and `onUnload` set `pageVisible=false`, clear both timers, and prevent stale promise callbacks from rescheduling work.

- [ ] **Step 5: Implement sequence-based latest-frame polling**

Request `/api/video/status`, then set the `<image>` URL to `/api/video/latest?sequence=<lastSequence>&t=<cacheBuster>`. Schedule the next image only from `handleVideoLoad` or `handleVideoError`. Use delay `max(50, round(1000 / min(actual_fps || target_fps || 10, 20)))`. On failures, back off through `250, 500, 1000, 2000, 4000` milliseconds and reset after a successful image load.

- [ ] **Step 6: Display independent USB and video status**

Show USB device/COM status separately from WiFi video stage, actual FPS, target FPS, and states `connected`, `idle`, `streaming`, `disconnected`, or `reconnecting`. Video failure must not replace `deviceText` with offline when `/api/state` still reports USB online.

- [ ] **Step 7: Add stream start/stop and FPS controls to settings**

Use a switch for `START`/`STOP` and a picker/segmented option for `10`, `15`, `20`. Label 20 FPS as an experimental ceiling and render the measured FPS from `/api/video/status`.

- [ ] **Step 8: Verify Mini Program source and syntax**

Run: `python -m pytest tests/test_wxapp.py -v`

Run: `node --check wxapp/utils/api.js`; repeat for every changed Mini Program `.js` file.

Expected: PASS and no `setInterval` anywhere under `wxapp/`.

---

### Task 6: Order Detail API, Cache, and Dedicated Mini Program Page

**Files:**
- Modify: `database.py`
- Modify: `app.py`
- Modify: `wxapp/app.json`
- Create: `wxapp/utils/order-cache.js`
- Modify: `wxapp/pages/cart/index.js`
- Modify: `wxapp/pages/orders/index.js`
- Modify: `wxapp/pages/orders/index.wxml`
- Modify: `wxapp/pages/orders/index.wxss`
- Create: `wxapp/pages/order-detail/index.js`
- Create: `wxapp/pages/order-detail/index.json`
- Create: `wxapp/pages/order-detail/index.wxml`
- Create: `wxapp/pages/order-detail/index.wxss`
- Modify: `tests/test_database.py`
- Modify: `tests/test_app.py`
- Modify: `tests/test_wxapp.py`

**Interfaces:**
- Produces: `Database.get_order(order_number: str) -> dict | None`.
- Produces: `GET /api/orders/<order_number>` returning `{ "order": {...} }` or `404` with `ORDER_NOT_FOUND`.
- Produces: `order-cache.js` functions `putOrder(order)`, `getOrder(orderNumber)`, `putOrders(orders)`, and `clearOrders()` with a short timestamped cache.

- [ ] **Step 1: Write failing database and API tests**

```python
def test_get_order_returns_complete_snapshot(db):
    db.sync_cart_snapshot({"apple": 2})
    created = db.checkout()
    found = db.get_order(created["order_number"])
    assert found == created
    assert db.get_order("SC-MISSING") is None


def test_order_detail_route_returns_stable_not_found_error(client):
    response = client.get("/api/orders/SC-MISSING")
    assert response.status_code == 404
    assert response.get_json()["error_code"] == "ORDER_NOT_FOUND"
```

- [ ] **Step 2: Run focused order tests and confirm failure**

Run: `python -m pytest tests/test_database.py tests/test_app.py -k "get_order or order_detail" -v`

Expected: FAIL because the public lookup and route do not exist.

- [ ] **Step 3: Implement one-order database lookup and route**

Query `orders` by exact `order_number`, then reuse `_get_order(connection, row["id"], row)`. Do not add or duplicate order tables. Return the same item snapshot fields used by checkout and list responses.

- [ ] **Step 4: Write failing Mini Program navigation and cache tests**

Assert the page tree includes `pages/order-detail/index`, orders bind a tap handler with `order_number`, checkout caches `state.order` and navigates, detail checks cache before `/api/orders/<encoded number>`, and pull-to-refresh bypasses cached order lists.

- [ ] **Step 5: Implement bounded order cache**

Store at most 20 orders for at most 5 minutes in memory through `getApp().globalData` or the cache module's private map. The API remains authoritative: cache miss/expiry calls the server, and a server `ORDER_NOT_FOUND` displays a dedicated empty state.

- [ ] **Step 6: Implement list-to-detail and checkout-to-detail navigation**

Orders list shows only order number, creation time, item count, total, and a detail affordance. Checkout success caches `state.order` and navigates directly to `pages/order-detail/index?orderNumber=<encoded>`. The detail page displays item name, unit price, quantity, subtotal, order total, and a back action.

- [ ] **Step 7: Run order and Mini Program tests**

Run: `python -m pytest tests/test_database.py tests/test_app.py tests/test_wxapp.py -v`

Expected: PASS for cache hit, cache miss fallback, refresh bypass, checkout navigation, order detail fields, and 404 behavior.

---

### Task 7: Documentation, Regression, and Deployment Gate

**Files:**
- Modify: `README.md`
- Modify: `docs/wechat-mini-program-setup.md`
- Create: `docs/k230-wifi-video-deployment.md`
- Modify: `tests/browser_dashboard.cjs` only if the browser status contract changes.

**Interfaces:**
- Documents the Windows LAN IPv4, TCP video port, Mini Program base URL, temporary IDE run, backup, rollback, and hardware acceptance measurements.

- [ ] **Step 1: Document host startup and local-network configuration**

State that Windows Firewall must allow Python on the private network and TCP `8765`, K230 `VIDEO_HOST` is the computer's LAN IPv4, and the Mini Program base URL is `http://<computer-ip>:5000`, never `127.0.0.1`. Do not include real SSIDs or passwords.

- [ ] **Step 2: Document the exact safe K230 deployment procedure**

1. Keep the stable script as `/sdcard/main_backup.py`.
2. Run the new script temporarily from CanMV IDE.
3. Verify camera, LCD, YOLO, USB heartbeat, scan-to-cart, WiFi status, and TCP video.
4. Cold-start three times.
5. Run for at least 10 minutes and record FPS, latency, sequence gaps, CRC errors, and reconnect behavior.
6. Only then save the tested complete script as `/sdcard/main.py`.
7. Roll back immediately on black screen, traceback, restart loop, or recognition regression.

- [ ] **Step 3: Add weak-network and endpoint concurrency regression coverage**

Use local sockets and Flask test clients to simulate a video disconnect and reconnect, concurrent latest-frame consumers, and malformed records. Assert cart scan/checkout APIs remain responsive while video is stale.

- [ ] **Step 4: Run static checks and the complete automated suite**

Run:

```powershell
python -m py_compile app.py database.py wifi_video.py voice.py camera_frames.py qr_codes.py
python -m pytest -q
node --check static/app.js
Get-ChildItem wxapp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
rg -n "setInterval|real-hotspot-password|WIFI_PASSWORD\s*=\s*['\"](?!your-password)" wxapp device app.py wifi_video.py README.md docs
```

Expected: compile and syntax checks succeed, the full pytest suite passes, `setInterval` has no Mini Program matches, and the credential scan has no real secret matches.

- [ ] **Step 5: Run browser regression when Playwright dependencies are available**

Start Flask on an unused local port, run `node tests/browser_dashboard.cjs`, and verify dashboard state, cart mutations, checkout, orders, and independent video status. If Playwright is unavailable, report that limitation explicitly instead of claiming browser validation.

- [ ] **Step 6: Record the physical acceptance checklist as pending**

Automated desktop tests cannot prove K230 startup, `640 x 480` JPEG throughput, actual `10/15/20 FPS`, LCD output, or 10-minute weak-network stability. Leave these items clearly marked for the user's next hardware session and do not overwrite `/sdcard/main.py` automatically.

---

## Plan Self-Review

- Protocol framing, CRC, sequence statistics, heartbeat, latest-frame-only storage, reconnect, controls, and adaptive FPS are covered by Tasks 1, 2, and 4.
- Flask short-poll, MJPEG debug, status, error codes, serial independence, and concurrency are covered by Task 3.
- Mini Program lifecycle, no-overlap polling, image load gating, backoff, settings controls, and independent status are covered by Task 5.
- Order lookup, 404 contract, caching, checkout navigation, list navigation, and dedicated details are covered by Task 6.
- Weak-network, static, full regression, privacy, and safe hardware deployment gates are covered by Task 7.
- `20 FPS` remains an optional measured target; the plan never treats desktop tests as hardware proof.
