# WeChat Cart UI And Video Stability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a customer-first Chinese WeChat Mini Program cart page with clear 640 x 480 video that targets a stable, low-latency 10 FPS instead of oscillating around an unrealistic 20 FPS target.

**Architecture:** Keep the existing K230 TCP JPEG protocol and latest-frame Flask endpoint. Smooth host FPS over a three-second timestamp window, make 10 FPS the default K230 and host target with an internal 8 FPS pressure floor, and make Mini Program polling use a fixed serialized cadence independent of measured FPS. Move diagnostic density from the cart page to Settings without removing existing cart, voice, simulator, order, or control capabilities.

**Tech Stack:** K230 CanMV MicroPython, Python 3, Flask, Pillow, pytest, WeChat Mini Program JavaScript/WXML/WXSS, Node.js syntax checks.

## Global Constraints

- Preserve the K230 preview at 640 x 480 and JPEG quality 60.
- Preserve YOLO input at 224 x 224 on the independent inference channel.
- The normal video target is 10 FPS; network pressure may temporarily reduce active FPS to 8.
- Do not claim stable 12-20 FPS without a physical K230 acceptance run.
- Keep only the latest frame; never queue old video frames for display.
- Stop Mini Program polling on both `onHide` and `onUnload`.
- Keep cart, checkout, voice, simulator, orders, order detail, settings, USB fallback, and WiFi video behavior available.
- Do not write hotspot credentials into repository files.
- Do not replace `/sdcard/main.py` until temporary CanMV IDE execution and the physical acceptance checklist pass.
- Existing unrelated worktree changes must not be reverted.

---

### Task 1: Smooth Host FPS Over A Time Window

**Files:**
- Modify: `wifi_video.py:179-352`
- Modify: `wifi_video.py:459-482`
- Test: `tests/test_wifi_video.py:320-367`
- Test: `tests/test_wifi_video.py:604-616`

**Interfaces:**
- Consumes: accepted `VideoRecord` objects and `clock()` monotonic timestamps.
- Produces: `LatestFrameStore.status()` with smoothed `actual_fps` and `frame_interval_ms`; `WiFiVideoReceiver.status()` with default `target_fps == 10`.

- [ ] **Step 1: Add failing tests for three-second smoothing and the 10 FPS default**

Add this test after `test_status_uses_monotonic_time_only_for_freshness`:

```python
def test_status_smooths_bursty_arrivals_over_three_seconds():
    clock = FakeClock()
    store = LatestFrameStore(
        clock=clock,
        fps_window_seconds=3.0,
        jpeg_decoder=lambda payload: payload,
    )

    arrival_times = [
        100.00, 100.01, 100.02,
        100.30, 100.31, 100.32,
        100.60, 100.61, 100.62,
        100.90, 100.91, 100.92,
        101.20, 101.21, 101.22,
        101.50, 101.51, 101.52,
        101.80, 101.81, 101.82,
        102.10, 102.11, 102.12,
        102.40, 102.41, 102.42,
        102.70, 102.71, 102.72,
    ]
    for sequence, timestamp in enumerate(arrival_times, start=1):
        clock.value = timestamp
        record = decode_single(
            encode_record(TYPE_JPEG, sequence, 640, 480, JPEG_A)
        )
        assert store.accept(record) is True

    status = store.status()

    assert 10.0 <= status["actual_fps"] <= 11.0
    assert 90 <= status["frame_interval_ms"] <= 100
```

Change the initial assertion in `test_receiver_status_round_trips_latest_target_fps_request` to:

```python
assert receiver.status()["target_fps"] == 10
```

- [ ] **Step 2: Run the focused tests and verify failure**

Run:

```powershell
python -m pytest tests/test_wifi_video.py::test_status_smooths_bursty_arrivals_over_three_seconds tests/test_wifi_video.py::test_receiver_status_round_trips_latest_target_fps_request -q
```

Expected: FAIL because `fps_window_seconds` is not accepted and the receiver still reports target 20.

- [ ] **Step 3: Replace count-only intervals with timestamp-window measurement**

Change `LatestFrameStore.__init__` and frame timing storage to preserve the legacy explicit interval cap while making the default time based:

```python
class LatestFrameStore:
    def __init__(
        self,
        clock=time.monotonic,
        stale_after_seconds=5.0,
        fps_window=None,
        jpeg_decoder=decode_jpeg_bytes,
        fps_window_seconds=3.0,
    ):
        self._clock = clock
        self._stale_after_seconds = float(stale_after_seconds)
        self._jpeg_decoder = jpeg_decoder
        self._fps_window_seconds = max(0.5, float(fps_window_seconds))
        sample_limit = None
        if fps_window is not None:
            sample_limit = max(2, int(fps_window) + 1)
        self._frame_times = deque(maxlen=sample_limit)
        self._lock = threading.RLock()
```

In the successful JPEG path, replace interval recording with:

```python
self._frame_times.append(now)
self._prune_frame_times_locked(now)
```

Add these methods before `_consume_record_sequence`:

```python
def _prune_frame_times_locked(self, latest_time):
    cutoff = latest_time - self._fps_window_seconds
    while len(self._frame_times) > 2 and self._frame_times[1] <= cutoff:
        self._frame_times.popleft()

def _frame_rate_locked(self):
    if len(self._frame_times) < 2:
        return 0.0, None
    elapsed = self._frame_times[-1] - self._frame_times[0]
    if elapsed <= 0:
        return 0.0, None
    fps = (len(self._frame_times) - 1) / elapsed
    return fps, 1.0 / fps
```

At the start of `status()`, replace `average_interval` calculation with:

```python
fps, average_interval = self._frame_rate_locked()
```

Return the fields as:

```python
"actual_fps": round(fps, 2),
"frame_interval_ms": (
    round(average_interval * 1000)
    if average_interval is not None
    else None
),
```

Set the receiver default in `WiFiVideoReceiver.__init__`:

```python
self._target_fps = 10
```

- [ ] **Step 4: Run all host video tests**

Run:

```powershell
python -m pytest tests/test_wifi_video.py -q
```

Expected: all tests pass, including legacy `fps_window=3` behavior and the new burst smoothing test.

- [ ] **Step 5: Commit the host smoothing change**

```powershell
git add wifi_video.py tests/test_wifi_video.py
git commit -m "fix: smooth wifi video frame rate"
```

If `.git/index` remains read-only, do not broaden permissions or stage unrelated files; record the commit failure and continue with a clean file diff.

---

### Task 2: Make K230 Use A Stable 8-10 FPS Normal Profile

**Files:**
- Modify: `device/canmv_smart_cart.py:40-60`
- Modify: `device/canmv_smart_cart.py:455-466`
- Modify: `device/canmv_smart_cart.py:565-940`
- Modify: `device/canmv_smart_cart.py:1284-1294`
- Test: `tests/test_canmv_video_source.py:516-524`
- Test: `tests/test_canmv_video_source.py:757-835`

**Interfaces:**
- Consumes: `TARGET_FPS` control values 10, 15, or 20 and transport pressure signals.
- Produces: `WifiVideoSender.status()` where the default target and active FPS are 10, pressure can demote to 8, and recovery cannot exceed the selected target.

- [ ] **Step 1: Change tests to express the stable normal profile**

Replace `test_next_fps_level_promotes_and_demotes_with_cap` with:

```python
def test_next_fps_level_supports_internal_eight_fps_pressure_floor():
    namespace = load_video_api()

    assert namespace["next_fps_level"](8, 1, 10) == 10
    assert namespace["next_fps_level"](10, 1, 10) == 10
    assert namespace["next_fps_level"](10, -1, 10) == 8
    assert namespace["next_fps_level"](15, 1, 20) == 20
    assert namespace["next_fps_level"](20, -1, 20) == 15
```

Add:

```python
def test_wifi_video_sender_defaults_to_ten_and_recovers_from_eight():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        auto_start=True,
    )

    assert sender.status()["target_fps"] == 10
    assert sender.status()["active_fps"] == 10

    sender.apply_pressure("test_pressure")
    assert sender.status()["active_fps"] == 8

    sender.healthy_frames = namespace["VIDEO_PROMOTE_WINDOW"] - 1
    sender.outbound_record = namespace["pack_video_record"](
        namespace["TYPE_JPEG"], 1, 640, 480, JPEG
    )
    sender.outbound_record_type = namespace["TYPE_JPEG"]
    sender.outbound_frame_started_ms = clock.ticks_ms()
    sender.socket = sock
    sender.flush_outbound(clock.ticks_ms())

    assert sender.status()["active_fps"] == 10
```

Update higher-profile tests so they explicitly select `sender.target_fps = 15` before asserting promotion to 15. This keeps experimental controls covered without making them the default.

- [ ] **Step 2: Run the focused device tests and verify failure**

Run:

```powershell
python -m pytest tests/test_canmv_video_source.py -k "fps or pressure" -q
```

Expected: FAIL because 8 is not a runtime level and the sender target still defaults to 20.

- [ ] **Step 3: Separate control targets from runtime pressure levels**

Replace the single FPS tuple with:

```python
VIDEO_RUNTIME_FPS_LEVELS = (8, 10, 15, 20)
VIDEO_TARGET_FPS_VALUES = (10, 15, 20)
```

Update `next_fps_level`:

```python
def next_fps_level(current_fps, direction, ceiling=20):
    allowed = [
        level
        for level in VIDEO_RUNTIME_FPS_LEVELS
        if level <= max(10, int(ceiling))
    ]
    if not allowed:
        return 8
    if current_fps not in allowed:
        current_fps = min(allowed, key=lambda level: abs(level - current_fps))
    index = allowed.index(current_fps)
    if direction > 0:
        index = min(index + 1, len(allowed) - 1)
    elif direction < 0:
        index = max(index - 1, 0)
    return allowed[index]
```

Validate controls against `VIDEO_TARGET_FPS_VALUES`:

```python
if value not in VIDEO_TARGET_FPS_VALUES:
    accepted = False
    response["accepted"] = False
    response["reason"] = "invalid_target_fps"
```

Set sender defaults and heartbeat metrics to 10:

```python
self.target_fps = 10
self.active_fps = 10
```

```python
video_metrics = {
    "loop_ms": 0,
    "frame_get_ms": 0,
    "inference_ms": 0,
    "jpeg_encode_ms": 0,
    "display_ms": 0,
    "active_fps": 10,
    "target_fps": 10,
    "sent_frames": 0,
}
```

Do not change `CAMERA_PREVIEW_SIZE`, `CAMERA_JPEG_QUALITY`, `rgb888p_size`, model path, display lifecycle, or cleanup.

- [ ] **Step 4: Run all device-source tests and compile the script**

Run:

```powershell
python -m pytest tests/test_canmv_video_source.py -q
python -m py_compile device/canmv_smart_cart.py
```

Expected: all tests pass and compilation exits 0. This proves static behavior only; it does not replace board testing.

- [ ] **Step 5: Commit the K230 profile change**

```powershell
git add device/canmv_smart_cart.py tests/test_canmv_video_source.py
git commit -m "fix: stabilize k230 video cadence"
```

If Git index writes are unavailable, keep the exact file diff unstaged and continue.

---

### Task 3: Decouple Mini Program Polling From Measured FPS

**Files:**
- Modify: `wxapp/pages/cart/index.js:9-74`
- Modify: `wxapp/pages/cart/index.js:113-229`
- Modify: `wxapp/pages/cart/index.js:266-294`
- Modify: `wxapp/pages/cart/index.js:353-481`
- Test: `tests/test_wxapp.py:43-106`

**Interfaces:**
- Consumes: `/api/video/status`, `/api/video/latest`, page lifecycle callbacks, and `<image>` load/error events.
- Produces: one serialized frame cycle at a 100 ms target interval, with bounded retry backoff and no dependency on `actualFps` for scheduling.

- [ ] **Step 1: Add failing static contract assertions**

Extend `test_cart_page_uses_serialized_timeout_loops_and_visibility_cleanup`:

```python
assert "const VIDEO_FRAME_INTERVAL_MS = 100;" in source
assert "pendingVideoCycleStartedAt" in source
assert "getVideoLoopDelay(cycleStartedAt" in source
assert "1000 / Math.max(1, effectiveFps)" not in source
assert "Math.max(0, VIDEO_FRAME_INTERVAL_MS - elapsed)" in source
assert "this.pendingVideoCycleStartedAt = 0" in source
```

Add a source-slice assertion that scheduling is independent of measured FPS:

```python
delay_function = source[
    source.index("function getVideoLoopDelay"):
    source.index("function normalizeVideoStatus")
]
assert "actualFps" not in delay_function
assert "targetFps" not in delay_function
```

- [ ] **Step 2: Run the focused test and verify failure**

Run:

```powershell
python -m pytest tests/test_wxapp.py::test_cart_page_uses_serialized_timeout_loops_and_visibility_cleanup -q
```

Expected: FAIL because the current delay function uses `actualFps`.

- [ ] **Step 3: Implement elapsed-time fixed cadence**

Replace the measured-FPS scheduler with:

```javascript
const VIDEO_FRAME_INTERVAL_MS = 100;

function getVideoLoopDelay(cycleStartedAt, nowMs = Date.now()) {
  const startedAt = Number(cycleStartedAt);
  const elapsed = Number.isFinite(startedAt) && startedAt > 0
    ? Math.max(0, nowMs - startedAt)
    : VIDEO_FRAME_INTERVAL_MS;
  return Math.max(0, VIDEO_FRAME_INTERVAL_MS - elapsed);
}
```

Initialize and clear cycle state with the existing request state:

```javascript
this.pendingVideoCycleStartedAt = 0;
```

```javascript
this.pendingVideoCycleStartedAt = 0;
```

At the beginning of `loadVideoStatus`, after the in-flight guards, capture:

```javascript
const cycleStartedAt = Date.now();
```

Pass it through:

```javascript
const result = this.applyVideoStatus(status, generation, cycleStartedAt);
```

Change the signature and non-image return paths:

```javascript
applyVideoStatus(statusPayload, generation, cycleStartedAt) {
```

```javascript
return { nextDelay: getVideoLoopDelay(cycleStartedAt) };
```

When a new frame request is installed, store:

```javascript
this.pendingVideoCycleStartedAt = cycleStartedAt;
```

In `handleVideoLoad`, capture before clearing and schedule from the original cycle start:

```javascript
const cycleStartedAt = this.pendingVideoCycleStartedAt;
this.videoRequestPending = false;
this.loadedVideoSequence = sequence;
this.pendingVideoSequence = 0;
this.pendingVideoGeneration = 0;
this.pendingVideoCycleStartedAt = 0;
this.videoFailureCount = 0;
```

```javascript
this.scheduleVideoLoop(
  getVideoLoopDelay(cycleStartedAt),
  this.visibilityToken,
  this.videoGeneration,
);
```

Clear `pendingVideoCycleStartedAt` in `applyVideoFailure`, `clearPendingVideoRequest`, and `stopVideoLoop`. Keep the existing generation checks and backoff list unchanged.

- [ ] **Step 4: Run the Mini Program contract tests and JS syntax checks**

Run:

```powershell
python -m pytest tests/test_wxapp.py -q
Get-ChildItem wxapp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

Expected: all pytest assertions pass and every `node --check` exits 0.

- [ ] **Step 5: Commit the fixed polling cadence**

```powershell
git add wxapp/pages/cart/index.js tests/test_wxapp.py
git commit -m "fix: stabilize mini program video polling"
```

---

### Task 4: Redesign The Cart Page Around The Shopping Workflow

**Files:**
- Modify: `wxapp/pages/cart/index.js:76-111`
- Modify: `wxapp/pages/cart/index.js:297-338`
- Modify: `wxapp/pages/cart/index.js:353-475`
- Modify: `wxapp/pages/cart/index.wxml`
- Modify: `wxapp/pages/cart/index.wxss`
- Modify: `wxapp/app.wxss`
- Test: `tests/test_wxapp.py:108-138`
- Test: `tests/test_wxapp.py:281-326`

**Interfaces:**
- Consumes: existing state, cart, voice, simulator, mutation, and video handlers.
- Produces: a Chinese customer-facing cart page with a compact health line, unobstructed video, readable item controls, and a persistent checkout summary.

- [ ] **Step 1: Replace old console-layout assertions with customer-layout assertions**

Update the cart layout portion of `test_orders_and_video_have_visible_states` and `test_cart_page_exposes_device_and_video_health_details`:

```python
for text in (
    "智能购物车",
    "实时画面",
    "当前商品",
    "购物车为空",
    "立即结算",
    "语音助手",
    "演示工具",
    'class="system-status-line"',
    'class="video-summary"',
    'class="checkout-bar"',
):
    assert text in cart_template

for removed in (
    "SMART CART",
    "Vision Cart Console",
    "health-strip",
    "video-stage-meta",
    "video-stage-badge",
    "Current cart",
    "The cart is empty",
):
    assert removed not in cart_template

for css_class in (
    "system-status-line",
    "status-dot",
    "video-summary",
    "cart-section",
    "checkout-bar",
    "item-actions",
):
    assert css_class in cart_styles

assert "text-transform: uppercase" not in cart_styles
```

Keep existing assertions for mutation handlers, voice handlers, simulator handlers, video `bindload`, and video `binderror`.

- [ ] **Step 2: Run the focused layout tests and verify failure**

Run:

```powershell
python -m pytest tests/test_wxapp.py -k "visible_states or health_details or web_parity" -q
```

Expected: FAIL because the old English console and video overlays are still present.

- [ ] **Step 3: Add concise independent state labels in `index.js`**

Add one authoritative online predicate near `normalizeVideoStatus`. It must not
use `device.wifi_connected` by itself because that field can be the last value
received before a heartbeat becomes stale:

```javascript
function isSystemOnline(device = {}, videoStatus = {}) {
  return Boolean(
    device.connected
    || device.responsive
    || videoStatus.uiStage === "streaming"
  );
}
```

Replace the customer-facing initial data labels with:

```javascript
connected: false,
deviceText: "设备连接中",
portText: "",
deviceHealthText: "设备等待响应",
inferenceText: "识别准备中",
wifiIpText: "WiFi 未连接",
videoMetricsText: "画面连接中",
modeText: "购物模式",
messageText: "正在连接购物车服务",
statusText: "正在连接购物车服务",
videoStageLabel: "连接中",
videoStatusText: "正在检查实时画面",
videoPlaceholderText: "正在连接实时画面",
videoModeLabel: "实时画面",
videoFpsText: "0.0 FPS",
```

Initialize the latest device snapshot in `onLoad`:

```javascript
this.lastDeviceState = {};
```

In `applyState`, save the device snapshot and derive hardware status from a
fresh serial response or the current video stream while keeping each transport
separate:

```javascript
this.lastDeviceState = device;
const hardwareOnline = isSystemOnline(device, this.latestVideoStatus);
const portSuffix = device.connected && device.port ? ` · ${device.port}` : "";
const updates = {
  connected: hardwareOnline,
  deviceText: hardwareOnline ? "设备在线" : "设备离线",
  portText: portSuffix,
  deviceHealthText: device.responsive ? "设备响应正常" : "等待设备心跳",
  inferenceText: device.inference_ok ? "识别正常" : "识别等待中",
  wifiIpText: device.wifi_connected && device.wifi_ip
    ? `WiFi 已连接 · ${device.wifi_ip}`
    : "WiFi 未连接",
  videoMetricsText: this.formatDeviceVideoMetrics(device.video_metrics),
  modeText: state.mode === "shopping" ? "购物模式" : String(state.mode || "购物模式"),
  messageText: state.message || "购物车已就绪",
  cart,
  statusText: state.message || "购物车已就绪",
};
```

In `applyVideoStatus`, update the top status from the new video state so a live
WiFi stream can correctly show the board online even when USB is intentionally
closed:

```javascript
const systemOnline = isSystemOnline(this.lastDeviceState, videoStatus);
const updates = {
  connected: systemOnline,
  deviceText: systemOnline ? "设备在线" : "设备离线",
  videoStage: videoStatus.uiStage,
  videoStageClass: VIDEO_STAGE_STYLES[videoStatus.uiStage],
  videoStageLabel: stageLabel,
  videoStatusText: statusTextMap[videoStatus.uiStage],
  videoPlaceholderText: statusTextMap[videoStatus.uiStage],
  videoModeLabel: videoStatus.uiStage === "streaming" ? "WiFi 实时画面" : "USB 备用画面",
  videoFpsText: formatMeasuredFps(videoStatus.actualFps),
  videoError: videoStatus.error || "",
};
```

Use these exact static labels in `formatDeviceVideoMetrics`, status maps,
fallback handling, and errors: `暂无设备视频指标`, `等待 WiFi 实时画面`,
`WiFi 实时画面离线，USB 备用画面仍可用`, `WiFi 实时画面重连中`,
`WiFi 实时画面传输中`, `USB 备用画面更新较慢`, `WiFi 画面请求失败`, and
`WiFi 实时画面不可用`. Keep backend result messages unchanged.

- [ ] **Step 4: Replace the first-screen WXML hierarchy**

Replace the old `top-status`, `health-strip`, video overlay, cart heading, and checkout blocks with this structure while retaining the existing voice and simulator handlers below it:

```xml
<view class="page-shell cart-page">
  <view class="page-header">
    <view>
      <text class="page-title">智能购物车</text>
      <text class="page-subtitle">视觉识别与自动计价</text>
    </view>
    <view class="device-state">
      <view class="status-dot {{connected ? 'is-online' : 'is-offline'}}"></view>
      <text>{{deviceText}}{{portText}}</text>
    </view>
  </view>

  <view class="system-status-line">
    <text>{{inferenceText}}</text>
    <text class="status-separator">·</text>
    <text>{{wifiIpText}}</text>
    <text class="status-separator">·</text>
    <text>{{videoFpsText}}</text>
  </view>

  <view class="video-section">
    <view class="section-heading compact-heading">
      <text class="section-label">实时画面</text>
      <text class="video-summary {{videoStageClass}}">{{videoStatusText}}</text>
    </view>
    <view class="video-stage">
      <image
        wx:if="{{videoUrl}}"
        class="video-frame"
        src="{{videoUrl}}"
        mode="aspectFit"
        data-sequence="{{pendingVideoSequence}}"
        data-generation="{{pendingVideoGeneration}}"
        bindload="handleVideoLoad"
        binderror="handleVideoError"
      ></image>
      <view wx:else class="video-placeholder">
        <text>{{videoPlaceholderText}}</text>
      </view>
    </view>
    <text wx:if="{{videoError}}" class="video-error error-text">{{videoError}}</text>
  </view>

  <view class="cart-section">
    <view class="section-heading cart-heading">
      <view>
        <text class="section-label">当前商品</text>
        <text class="section-note">共 {{cart.item_count}} 件</text>
      </view>
      <button class="text-action" bindtap="clearCart" disabled="{{mutationBusy || !cart.items.length}}">清空</button>
    </view>

    <view wx:if="{{cart.items.length}}" class="cart-list">
      <view wx:for="{{cart.items}}" wx:key="product_id" class="cart-item">
        <view class="item-copy">
          <text class="item-name">{{item.name}}</text>
          <text class="item-meta">{{item.unit_price_display}} / 件</text>
        </view>
        <view class="item-total">
          <text class="item-subtotal">{{item.subtotal_display}}</text>
          <text class="item-quantity">× {{item.quantity}}</text>
        </view>
        <view class="item-actions">
          <button class="icon-button" size="mini" data-id="{{item.product_id}}" bindtap="decrementItem" disabled="{{mutationBusy}}" aria-label="减少数量">−</button>
          <button class="icon-button remove-button" size="mini" data-id="{{item.product_id}}" bindtap="removeItem" disabled="{{mutationBusy}}" aria-label="移除商品">×</button>
        </view>
      </view>
    </view>
    <view wx:else class="empty-cart">
      <text class="empty-title">购物车为空</text>
      <text class="section-note">将商品放入摄像头识别区域</text>
    </view>

    <view class="checkout-bar">
      <view>
        <text class="checkout-caption">合计</text>
        <text class="checkout-total">{{cart.total_display}}</text>
      </view>
      <button class="primary-button checkout-button" bindtap="checkout" disabled="{{mutationBusy || !cart.items.length}}" loading="{{mutationBusy}}">立即结算</button>
    </view>
  </view>
```

Use these exact replacements in the retained voice and simulator blocks, while
keeping every existing binding and disabled expression unchanged:

```xml
<text class="section-label">语音助手</text>
<button wx:if="{{recording}}" class="secondary-button voice-record-button" bindtap="stopVoiceRecording" disabled="{{voiceBusy}}">停止</button>
<button wx:else class="secondary-button voice-record-button" bindtap="startVoiceRecording" disabled="{{voiceBusy}}">开始聆听</button>
<input class="voice-input" value="{{voiceText}}" bindinput="updateVoiceText" confirm-type="send" bindconfirm="submitVoiceText" placeholder="询问购物车内容或说出结算指令"></input>
<button class="primary-button voice-send-button" bindtap="submitVoiceText" disabled="{{voiceBusy || !voiceText}}" loading="{{voiceBusy}}">发送</button>
<text class="section-label">演示工具</text>
<button class="secondary-button compact-action" bindtap="sendEmptySnapshot" disabled="{{mutationBusy || !products.length}}">清空模拟</button>
<view wx:if="{{productsLoading}}" class="inline-state">商品目录加载中</view>
<view wx:elif="{{productsError}}" class="inline-state error-text">{{productsError}}</view>
<view wx:elif="{{!products.length}}" class="inline-state">暂无可模拟商品</view>
```

- [ ] **Step 5: Replace dense dashboard styling with stable mobile dimensions**

Use these required layout rules in `index.wxss` and remove the old health-grid and video-overlay rules:

```css
.cart-page {
  padding-top: 24rpx;
  padding-bottom: 48rpx;
}

.page-header,
.section-heading,
.cart-item,
.checkout-bar {
  display: flex;
  align-items: center;
}

.page-header,
.section-heading,
.checkout-bar {
  justify-content: space-between;
}

.page-title {
  display: block;
  font-size: 40rpx;
  font-weight: 800;
}

.page-subtitle,
.section-note {
  display: block;
  margin-top: 6rpx;
  color: #64716a;
  font-size: 22rpx;
}

.device-state {
  display: flex;
  align-items: center;
  gap: 10rpx;
  color: #435149;
  font-size: 23rpx;
}

.status-dot {
  width: 14rpx;
  height: 14rpx;
  flex: 0 0 14rpx;
  border-radius: 50%;
  background: #c23d32;
}

.status-dot.is-online {
  background: #0b8f62;
}

.system-status-line {
  display: flex;
  min-height: 64rpx;
  align-items: center;
  gap: 10rpx;
  margin-top: 20rpx;
  overflow: hidden;
  color: #526159;
  font-size: 21rpx;
  white-space: nowrap;
}

.status-separator {
  color: #a3ada7;
}

.video-section,
.cart-section,
.voice-section,
.simulator-section {
  margin-top: 20rpx;
  background: #ffffff;
  border: 1rpx solid #dce3de;
  border-radius: 8rpx;
  overflow: hidden;
}

.section-heading {
  min-height: 82rpx;
  padding: 0 22rpx;
  border-bottom: 1rpx solid #e5eae6;
}

.section-label {
  font-size: 28rpx;
  font-weight: 800;
}

.video-summary {
  max-width: 390rpx;
  overflow: hidden;
  color: #526159;
  font-size: 21rpx;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.video-summary.is-streaming {
  color: #087f5b;
}

.video-summary.is-reconnecting,
.video-summary.is-loading {
  color: #8a6417;
}

.video-summary.is-offline {
  color: #b42318;
}

.video-stage {
  width: 100%;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  background: #111713;
}

.video-frame,
.video-placeholder {
  width: 100%;
  height: 100%;
}

.video-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #c5cec8;
  font-size: 24rpx;
}

.cart-list {
  padding: 0 22rpx;
}

.cart-item {
  min-height: 116rpx;
  gap: 14rpx;
  border-bottom: 1rpx solid #e7ece8;
}

.item-copy {
  min-width: 0;
  flex: 1;
}

.item-name,
.item-meta,
.item-subtotal,
.item-quantity,
.checkout-caption,
.checkout-total {
  display: block;
}

.item-name {
  overflow: hidden;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-meta,
.item-quantity,
.checkout-caption {
  margin-top: 4rpx;
  color: #6a766f;
  font-size: 21rpx;
}

.item-total {
  min-width: 118rpx;
  text-align: right;
}

.item-subtotal {
  font-weight: 800;
}

.item-actions {
  display: flex;
  gap: 8rpx;
}

.icon-button {
  width: 56rpx;
  min-width: 56rpx;
  height: 56rpx;
  margin: 0;
  padding: 0;
  border: 1rpx solid #c8d0ca;
  background: #ffffff;
  color: #23352b;
  font-size: 32rpx;
  line-height: 54rpx;
}

.remove-button {
  color: #b42318;
}

.empty-cart {
  display: flex;
  min-height: 210rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.empty-title {
  font-weight: 700;
}

.checkout-bar {
  position: sticky;
  bottom: 0;
  min-height: 112rpx;
  padding: 16rpx 22rpx;
  border-top: 1rpx solid #e1e7e2;
  background: #ffffff;
  box-sizing: border-box;
  z-index: 3;
}

.checkout-total {
  margin-top: 2rpx;
  color: #087f5b;
  font-size: 36rpx;
  font-weight: 800;
}

.checkout-button {
  width: 220rpx;
  margin: 0;
}
```

Keep existing voice and simulator class names but reduce their headings to the same 82rpx section height. In `app.wxss`, change `.section` border radius from 12rpx to 8rpx and keep the neutral gray/green palette.

- [ ] **Step 6: Run layout contracts and JS syntax checks**

Run:

```powershell
python -m pytest tests/test_wxapp.py -q
Get-ChildItem wxapp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

Expected: all tests pass and the source contains no old console headings or video overlay classes.

- [ ] **Step 7: Commit the cart-page redesign**

```powershell
git add wxapp/app.wxss wxapp/pages/cart/index.js wxapp/pages/cart/index.wxml wxapp/pages/cart/index.wxss tests/test_wxapp.py
git commit -m "feat: redesign mini program cart page"
```

---

### Task 5: Localize Settings And Move Diagnostics Out Of The Cart

**Files:**
- Modify: `wxapp/pages/settings/index.js`
- Modify: `wxapp/pages/settings/index.wxml`
- Modify: `wxapp/pages/settings/index.wxss`
- Test: `tests/test_wxapp.py:238-269`

**Interfaces:**
- Consumes: `/api/state`, `/api/video/status`, `/api/video/control`, and stored Flask base URL.
- Produces: Chinese server controls plus independent device, WiFi, video, resolution, frame-size, and loss diagnostics.

- [ ] **Step 1: Add failing settings diagnostic and localization assertions**

Replace the English-only template assertions with:

```python
for text in (
    "连接设置",
    "服务器地址",
    "保存地址",
    "测试连接",
    "WiFi 实时画面",
    "目标帧率",
    "10 FPS（推荐）",
    "15 FPS（实验）",
    "20 FPS（仅测试）",
    "设备详情",
    "USB 连接",
    "COM 端口",
    "WiFi 地址",
    "视频状态",
    "画面分辨率",
    "JPEG 大小",
    "丢帧统计",
    "协议错误",
):
    assert text in template

for field in (
    "wifiIpText",
    "resolutionText",
    "frameSizeText",
    "droppedFramesText",
    "protocolErrorsText",
):
    assert field in source
    assert field in template
```

Keep assertions for `toggleVideoEnabled`, `changeTargetFps`, and `payload.target_fps = value`.

- [ ] **Step 2: Run the focused settings test and verify failure**

Run:

```powershell
python -m pytest tests/test_wxapp.py::test_settings_page_exposes_video_controls_and_measured_status -q
```

Expected: FAIL because settings copy is English and detailed diagnostics are absent.

- [ ] **Step 3: Extend settings state without coupling device and video availability**

Add these data fields:

```javascript
wifiIpText: "未连接",
resolutionText: "暂无画面",
frameSizeText: "0 KB",
droppedFramesText: "0",
protocolErrorsText: "0",
```

In `loadDeviceStatus`, set USB and WiFi separately:

```javascript
const wifiConnected = Boolean(device.wifi_connected && device.wifi_ip);
this.setData({
  deviceStatusText: device.connected ? "已连接" : "未连接",
  portText: device.port || "无",
  wifiIpText: wifiConnected ? device.wifi_ip : "未连接",
});
```

In `loadVideoStatus`, add diagnostics while preserving control state:

```javascript
const VIDEO_STAGE_LABELS = {
  streaming: "传输中",
  connected: "已连接",
  reconnecting: "重连中",
  disconnected: "未连接",
  stopped: "已停止",
  error: "异常",
  offline: "离线",
};

const width = Number(status.width);
const height = Number(status.height);
const byteSize = Number(status.byte_size || 0);
const dropped = Number(status.dropped_frames || 0);
const protocolErrors = Number(status.protocol_errors || 0)
  + Number(status.crc_errors || 0)
  + Number(status.jpeg_content_errors || 0)
  + Number(status.jpeg_marker_errors || 0);
const stageLabel = VIDEO_STAGE_LABELS[normalized.stage] || "连接中";
this.setData({
  videoEnabled: normalized.enabled,
  targetFps: normalized.targetFps,
  measuredFps: formatMeasuredFps(normalized.actualFps),
  videoStageText: stageLabel,
  videoStatusText: normalized.enabled ? `WiFi 画面：${stageLabel}` : "WiFi 画面已停止",
  resolutionText: width > 0 && height > 0 ? `${width} × ${height}` : "暂无画面",
  frameSizeText: byteSize > 0 ? `${(byteSize / 1024).toFixed(1)} KB` : "0 KB",
  droppedFramesText: Number.isFinite(dropped) ? String(dropped) : "0",
  protocolErrorsText: Number.isFinite(protocolErrors) ? String(protocolErrors) : "0",
});
```

Use this exact customer-facing copy in the existing handlers. Do not merge the
USB and WiFi status fields:

```javascript
// saveAddress success
result: "服务器地址已保存",
resultOk: true,
wx.showToast({ title: "已保存", icon: "success" });

// sendVideoControl before request
result: "正在更新视频设置",
resultOk: false,

// sendVideoControl success
result: "视频设置已更新",
resultOk: true,
wx.showToast({ title: "已更新", icon: "success" });

// testConnection before request
result: "正在测试连接",
resultOk: false,

// testConnection success
this.setData({ result: `连接成功：${build}`, resultOk: true });
wx.showToast({ title: "连接成功", icon: "success" });
```

- [ ] **Step 4: Replace settings WXML with Chinese groups**

Use three un-nested sections: `连接设置`, `视频控制`, and `设备详情`. Keep the existing input, switch, radio group, and handlers. Label FPS controls exactly as `10 FPS（推荐）`, `15 FPS（实验）`, and `20 FPS（仅测试）`. Render detail rows using the existing `connection-facts` pattern and the five new data fields.

The detail section must include:

```xml
<view class="section connection-facts">
  <view><text class="fact-label">USB 连接</text><text class="fact-value">{{deviceStatusText}}</text></view>
  <view><text class="fact-label">COM 端口</text><text class="fact-value">{{portText}}</text></view>
  <view><text class="fact-label">WiFi 地址</text><text class="fact-value">{{wifiIpText}}</text></view>
  <view><text class="fact-label">视频状态</text><text class="fact-value">{{videoStageText}}</text></view>
  <view><text class="fact-label">画面分辨率</text><text class="fact-value">{{resolutionText}}</text></view>
  <view><text class="fact-label">JPEG 大小</text><text class="fact-value">{{frameSizeText}}</text></view>
  <view><text class="fact-label">丢帧统计</text><text class="fact-value">{{droppedFramesText}}</text></view>
  <view><text class="fact-label">协议错误</text><text class="fact-value">{{protocolErrorsText}}</text></view>
</view>
```

Update `index.wxss` so each detail row uses `grid-template-columns: 180rpx minmax(0, 1fr)`, long IP/error values wrap, and no nested card appearance is introduced.

- [ ] **Step 5: Run settings and full Mini Program tests**

Run:

```powershell
python -m pytest tests/test_wxapp.py -q
Get-ChildItem wxapp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

Expected: all tests and syntax checks pass.

- [ ] **Step 6: Commit settings localization and diagnostics**

```powershell
git add wxapp/pages/settings/index.js wxapp/pages/settings/index.wxml wxapp/pages/settings/index.wxss tests/test_wxapp.py
git commit -m "feat: add mini program device diagnostics"
```

---

### Task 6: Full Regression, Visual Review, And Hardware Gate

**Files:**
- Modify: `docs/k230-wifi-video-deployment.md`
- Verify: `app.py`, `wifi_video.py`, `device/canmv_smart_cart.py`, `wxapp/`, `tests/`

**Interfaces:**
- Consumes: the completed host, K230, and Mini Program changes.
- Produces: desktop evidence, a repeatable real-board acceptance sequence, and an explicit rule for later 12 FPS experimentation.

- [ ] **Step 1: Add the stable-profile acceptance section to deployment docs**

Document these exact checks:

```markdown
## Stable 10 FPS Acceptance

1. Run `device/canmv_smart_cart.py` temporarily in CanMV IDE; do not overwrite `/sdcard/main.py` yet.
2. Confirm LCD output, YOLO recognition, WiFi IP, and TCP connection without a traceback.
3. Start Flask and confirm `/api/video/status` reports 640 x 480, target 10, and fresh increasing sequences.
4. Open WeChat Developer Tools and a real-phone preview with domain validation disabled for LAN development.
5. Run for 10 minutes. Normal measured FPS should remain primarily within 9-11, with no growing delay queue.
6. Put the Mini Program in the background and foreground repeatedly; verify only one polling loop remains active.
7. Disable and restore WiFi; verify automatic reconnect and a fresh frame replaces the reconnect placeholder.
8. Verify recognition, decrement, remove, checkout, voice, order list, and order detail while video is active.
9. Only after every check passes, back up the board script as `/sdcard/main_backup.py` and deploy the verified script as `/sdcard/main.py`.

After this profile passes, test 12 FPS as a separate experiment. Do not make 12 FPS the default unless another 10-minute run passes the same checks.
```

- [ ] **Step 2: Run the complete automated regression suite**

Run:

```powershell
python -m pytest -q
python -m py_compile app.py database.py wifi_video.py voice.py voice_services.py device/canmv_smart_cart.py
Get-ChildItem wxapp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

Expected: all Python tests pass, compilation exits 0, and every Mini Program JavaScript file passes syntax checking.

- [ ] **Step 3: Inspect the final diff for accidental scope changes**

Run:

```powershell
git diff --check
git diff -- wifi_video.py device/canmv_smart_cart.py wxapp tests/test_wifi_video.py tests/test_canmv_video_source.py tests/test_wxapp.py docs/k230-wifi-video-deployment.md
```

Expected: no whitespace errors, no hotspot credentials, no change to 640 x 480 preview, no change to 224 x 224 YOLO input, and no unrelated file reversion.

- [ ] **Step 4: Review three simulator sizes in WeChat Developer Tools**

Check one small phone, the current iPhone 12/13 simulator, and one large phone. Verify:

- No text overlaps or truncates inside buttons.
- The live image remains 4:3 and has no overlay badges.
- The checkout bar does not cover the last cart row or the tab bar.
- Empty, streaming, reconnecting, USB fallback, and non-empty cart states preserve stable layout dimensions.
- Orders and Settings remain reachable from the tab bar.

Expected: all checks pass. Record screenshots for any state that still needs a physical K230 connection rather than claiming it from static tests.

- [ ] **Step 5: Commit the acceptance documentation when Git is writable**

```powershell
git add docs/k230-wifi-video-deployment.md
git commit -m "docs: add stable video acceptance gate"
```

Do not commit unrelated dirty files. If the Git index remains read-only, report the exact limitation and leave the verified workspace changes intact.
