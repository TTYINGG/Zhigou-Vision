# 微信小程序完整功能实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让原生微信小程序覆盖现有网页购物车系统的设备状态、WiFi 视频、购物车、商品模拟器、语音交互、结算、历史订单和订单详情功能。

**Architecture:** 小程序只做前端展示和交互，Flask 继续作为唯一业务状态源；K230 的 USB 识别/心跳链路和 WiFi TCP 视频链路保持不变。小程序以串行 `setTimeout` 轮询 `/api/state` 和 `/api/video/status`，通过 `/api/video/latest` 获取最新 JPEG；语音由小程序录音上传到 Flask，Flask 使用百度语音服务后复用现有 `voice.py` 指令解析。

**Tech Stack:** Flask 3、Python 标准库 `urllib`、SQLite、微信小程序原生 JavaScript/WXML/WXSS、百度短语音识别和语音合成 HTTP API、pytest。

## Global Constraints

- 验收环境是微信开发者工具，基础 URL 使用电脑局域网 IPv4 的 `http://<PC-IP>:5000`。
- 小程序不能保存 WiFi 密码、百度密钥、SQLite 文件或 COM 端口连接。
- 不修改 `device/canmv_smart_cart.py` 的 YOLO 输入、LCD 生命周期或 WiFi 视频 TCP 协议。
- 视频必须使用串行 `setTimeout`，禁止 `setInterval`；页面 `onHide` 和 `onUnload` 必须停止轮询。
- `/api/state` 的购物车和订单数据是权威数据，前端不自行计算价格。
- 百度密钥只从 Windows 环境变量读取；未配置语音服务时文字输入必须继续可用。
- 真机 K230 和微信开发者工具手工验收之前，不覆盖开发板 `/sdcard/main.py`。

## 文件地图

- Create `voice_services.py`: 百度 ASR/TTS HTTP 适配、环境变量读取、响应校验和错误类型。
- Modify `app.py`: 增加音频上传和语音合成接口，复用现有文字指令处理。
- Create `tests/test_voice_services.py`: 百度适配器的纯单元测试。
- Modify `tests/test_app.py`: 语音路由校验、未配置、识别成功和 TTS 响应测试。
- Modify `wxapp/utils/api.js`: 音频上传和二进制音频请求辅助函数。
- Modify `wxapp/pages/cart/index.js`: 购物车补充清空、商品模拟器、录音、语音命令、TTS 播放和并发保护。
- Modify `wxapp/pages/cart/index.wxml` and `wxapp/pages/cart/index.wxss`: 增加完整状态区、模拟器和语音区域。
- Modify `tests/test_wxapp.py`: 小程序功能静态契约测试。
- Modify `README.md` and `docs/wechat-mini-program-setup.md`: 百度环境变量、开发者工具导入和验收步骤。

---

### Task 1: 百度语音服务适配器

**Files:**
- Create: `voice_services.py`
- Test: `tests/test_voice_services.py`

**Interfaces:**
- `VoiceServiceConfigurationError`: 密钥缺失或配置不完整。
- `VoiceServiceRequestError`: 百度 HTTP 返回错误或响应格式错误。
- `BaiduVoiceService.from_environment() -> BaiduVoiceService`。
- `BaiduVoiceService.transcribe(audio_bytes: bytes, audio_format: str = "wav", sample_rate: int = 16000) -> str`。
- `BaiduVoiceService.synthesize(text: str, voice: int = 0, speed: int = 5) -> bytes`。

- [ ] **Step 1: Write failing tests**

```python
def test_transcribe_rejects_missing_configuration(monkeypatch):
    monkeypatch.delenv("BAIDU_ASR_API_KEY", raising=False)
    monkeypatch.delenv("BAIDU_ASR_SECRET_KEY", raising=False)
    service = BaiduVoiceService.from_environment()
    with pytest.raises(VoiceServiceConfigurationError):
        service.transcribe(b"wav-data")


def test_transcribe_decodes_success_response(monkeypatch):
    service = BaiduVoiceService("api", "secret", "api", "secret", opener=fake_opener(
        b'{"err_no":0,"result":["当前购物车有什么"]}'
    ))
    assert service.transcribe(b"wav-data") == "当前购物车有什么"


def test_synthesize_returns_audio_bytes(monkeypatch):
    service = BaiduVoiceService("api", "secret", "api", "secret", opener=fake_opener(b"ID3-audio"))
    assert service.synthesize("当前购物车为空") == b"ID3-audio"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_voice_services.py -q`

Expected: FAIL because `voice_services.py` and `BaiduVoiceService` do not exist.

- [ ] **Step 3: Implement the minimal adapter**

Use `urllib.request.Request` and `urllib.request.urlopen` with a 6-second timeout. Read `BAIDU_ASR_API_KEY`, `BAIDU_ASR_SECRET_KEY`, `BAIDU_TTS_API_KEY`, and `BAIDU_TTS_SECRET_KEY`; cache the access token only in memory with its expiry. Parse `err_no == 0` and a non-empty `result[0]`; require TTS content type to be audio and return bytes. Never log keys or audio bytes.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_voice_services.py -q`

Expected: all adapter tests pass.

- [ ] **Step 5: Commit the task when Git is writable**

```powershell
git add voice_services.py tests/test_voice_services.py
git commit -m "feat: add configurable Baidu voice service"
```

---

### Task 2: Flask audio routes and shared command execution

**Files:**
- Modify: `app.py` near the existing `/api/voice/command` route
- Test: `tests/test_app.py`

**Interfaces:**
- `POST /api/voice/transcribe`: multipart field `audio`; success returns `{"text": "..."}`.
- `GET /api/voice/speak?text=...`: success returns `audio/mpeg` bytes.
- Error codes: `INVALID_AUDIO`, `VOICE_NOT_CONFIGURED`, `VOICE_PROVIDER_ERROR`, `VOICE_TEXT_EMPTY`.

- [ ] **Step 1: Write failing route tests**

```python
def test_voice_transcribe_rejects_missing_audio(client):
    response = client.post("/api/voice/transcribe")
    assert response.status_code == 400
    assert response.get_json()["error_code"] == "INVALID_AUDIO"


def test_voice_transcribe_returns_provider_text(client, monkeypatch):
    monkeypatch.setattr(app_module, "get_voice_service", lambda: FakeVoiceService())
    response = client.post(
        "/api/voice/transcribe",
        data={"audio": (io.BytesIO(b"wav-data"), "command.wav")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json() == {"text": "当前购物车有什么"}


def test_voice_speak_returns_mpeg(client, monkeypatch):
    monkeypatch.setattr(app_module, "get_voice_service", lambda: FakeVoiceService())
    response = client.get("/api/voice/speak?text=%E8%B4%AD%E7%89%A9%E8%BD%A6")
    assert response.status_code == 200
    assert response.mimetype == "audio/mpeg"
    assert response.data == b"ID3-audio"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_app.py -k "voice_transcribe or voice_speak" -q`

Expected: FAIL because the routes and injectable service factory do not exist.

- [ ] **Step 3: Implement routes without changing existing command semantics**

Add a lazy `get_voice_service()` factory so missing keys are reported per request. Limit uploaded audio to 2 MiB, reject empty files, use `audio.filename` only for format detection, and call `resolve_voice_intent` through the existing `/api/voice/command` path. Set `Cache-Control: no-store` on TTS responses. Do not persist uploaded audio.

- [ ] **Step 4: Run the focused and existing voice tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_app.py -k voice tests/test_voice.py -q`

Expected: all existing text-command tests and new audio route tests pass.

- [ ] **Step 5: Commit the task when Git is writable**

```powershell
git add app.py tests/test_app.py
git commit -m "feat: expose voice transcription and speech routes"
```

---

### Task 3: Mini program API helpers and complete cart page

**Files:**
- Modify: `wxapp/utils/api.js`
- Modify: `wxapp/pages/cart/index.js`
- Modify: `wxapp/pages/cart/index.wxml`
- Modify: `wxapp/pages/cart/index.wxss`
- Test: `tests/test_wxapp.py`

**Interfaces:**
- `api.upload(path, filePath, name) -> Promise<object>` uses `wx.uploadFile` and preserves server error codes.
- `api.download(path) -> Promise<string>` uses `wx.downloadFile` and returns a temporary local file path.
- Cart page methods: `clearCart`, `loadProducts`, `sendDemoSnapshot`, `sendEmptySnapshot`, `startVoiceRecording`, `stopVoiceRecording`, `submitVoiceText`, `playVoiceReply`.

- [ ] **Step 1: Add failing static contracts**

```python
def test_cart_page_has_web_parity_controls():
    source = read("pages/cart/index.js")
    template = read("pages/cart/index.wxml")
    for text in (
        "/api/cart/clear", "/api/products", "/api/snapshot",
        "getRecorderManager", "wx.uploadFile", "voiceReply", "sendEmptySnapshot",
    ):
        assert text in source
    for text in (
        'bindtap="clearCart"', 'bindtap="sendEmptySnapshot"',
        'bindtap="startVoiceRecording"', 'bindtap="submitVoiceText"',
    ):
        assert text in template
```

- [ ] **Step 2: Run the new contract test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_wxapp.py -k web_parity_controls -q`

Expected: FAIL because the current cart page has no voice recorder, clear button, or simulator.

- [ ] **Step 3: Implement API helpers and page behavior**

Keep existing visibility tokens and video request barrier. Add `/api/products` loading with retry status, vision-only simulator rows, complete snapshot submission, clear-cart mutation barrier, recorder lifecycle cleanup in `onHide`/`onUnload`, upload error handling, transcript submission to `/api/voice/command`, and TTS download/playback. Keep the video loop independent from voice requests and disable only duplicate voice submissions while one is active.

- [ ] **Step 4: Run all wxapp contract tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_wxapp.py -q`

Expected: all mini program static contracts pass, including no `setInterval` and background polling cleanup.

- [ ] **Step 5: Commit the task when Git is writable**

```powershell
git add wxapp/utils/api.js wxapp/pages/cart tests/test_wxapp.py
git commit -m "feat: bring cart controls, simulator, and voice into mini program"
```

---

### Task 4: Status, order, and settings parity verification

**Files:**
- Modify: `wxapp/pages/cart/index.wxml` and `wxapp/pages/cart/index.wxss` if status fields are missing
- Modify: `wxapp/pages/orders/index.js` and `wxapp/pages/order-detail/index.js` only when a parity contract fails
- Modify: `tests/test_wxapp.py`

**Interfaces:**
- Cart status fields include `device.connected`, `device.responsive`, `device.inference_ok`, `device.port`, `device.wifi_ip`, `device.video_metrics`, `state.mode`, and `state.message`.
- Orders use `/api/orders` and `/api/orders/<order_number>`; no direct database access.
- Settings uses `/api/video/control` and displays measured `actual_fps`, not only `target_fps`.

- [ ] **Step 1: Add explicit parity assertions**

Assert that templates contain device status labels, WiFi IP/FPS fields, order detail navigation, clear/checkout controls, and USB fallback text. Assert all pages use `onShow`/`onHide` where polling exists.

- [ ] **Step 2: Run the contract tests to identify gaps**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_wxapp.py -q`

Expected: existing contracts pass or identify only the fields added in Task 3.

- [ ] **Step 3: Make the smallest UI/state changes needed**

Do not alter existing order caching or video sequencing. Keep labels short enough for the developer-tool viewport and show explicit `WiFi offline / USB fallback` state.

- [ ] **Step 4: Run the full Python suite and compile check**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp work\pytest-wxapp
.\.venv\Scripts\python.exe -m py_compile app.py voice.py voice_services.py wifi_video.py device\canmv_smart_cart.py
```

Expected: all tests pass and compilation exits with code 0.

- [ ] **Step 5: Commit the task when Git is writable**

```powershell
git add wxapp tests/test_wxapp.py
git commit -m "test: verify mini program feature parity"
```

---

### Task 5: Documentation and developer-tool acceptance

**Files:**
- Modify: `docs/wechat-mini-program-setup.md`
- Modify: `README.md`
- Test: `tests/test_wxapp.py` only for stable documentation/config contracts

- [ ] **Step 1: Document exact setup**

Document the project root, `python app.py`, `ipconfig`, `VIDEO_HOST`, `http://<PC-IP>:5000`, developer-tool local validation switches, optional Baidu environment variables, and the fact that secrets never go into `wxapp` or `/sdcard/main.py`.

- [ ] **Step 2: Document voice fallback and video checks**

Include `VOICE_NOT_CONFIGURED` behavior, microphone authorization, `/api/video/status` checks, `actual_fps`, `sequence`, `stale`, CRC/JPEG counters, and USB fallback behavior.

- [ ] **Step 3: Run documentation and secret scans**

Run:

```powershell
rg -n "real-hotspot-password|BAIDU_.*(KEY|SECRET)|WIFI_PASSWORD|PASSWORD|SSID" wxapp docs README.md
```

Expected: no real password or secret value appears in the mini program or shared docs.

- [ ] **Step 4: Commit the task when Git is writable**

```powershell
git add README.md docs/wechat-mini-program-setup.md
git commit -m "docs: document mini program and voice setup"
```

---

## Final Verification Checklist

- [ ] `pytest -q --basetemp work\pytest-wxapp` passes.
- [ ] `py_compile` passes for all Python modules, including the K230 script.
- [ ] WeChat DevTools imports `wxapp` with no JavaScript page errors.
- [ ] Server URL test succeeds with the computer LAN IPv4.
- [ ] WiFi video sequence increases and measured FPS is displayed; USB fallback works after WiFi stop.
- [ ] K230 recognition adds products; decrement, remove, clear and checkout work.
- [ ] Simulator adds a vision product and empty snapshot returns the cart to the expected clear state.
- [ ] Orders list and order detail both work.
- [ ] With Baidu keys configured, microphone transcription, command execution and audio playback work.
- [ ] Without Baidu keys, text command input works and the UI explains why microphone mode is unavailable.
- [ ] Leaving and returning to the cart page stops and resumes polling without duplicate requests.

## Rollback

If a mini program change breaks the demo, restore only the affected `wxapp` files. Do not roll back the K230 script for a mini program-only issue. If a backend voice route breaks the existing web console, unset the voice environment variables and retain the existing `/api/voice/command` text path while reverting only the new audio routes.
