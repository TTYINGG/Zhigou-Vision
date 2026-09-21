# Smart Cart Voice Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a browser-side voice assistant that can summarize the cart, report totals, clear the cart, and trigger checkout, while keeping the K230 vision loop unchanged.

**Architecture:** Put the intent parser and spoken-response formatter in a small Python helper module, expose one Flask voice-command endpoint, and let the browser handle speech capture plus text-to-speech. The K230 still only emits recognition snapshots and camera frames, so the new feature stays low-risk and does not add board-side audio work.

**Tech Stack:** Python 3, Flask, pytest, vanilla JavaScript, browser Web Speech API, browser `speechSynthesis`.

## Global Constraints

- Do not add any new workload to the K230 firmware.
- Do not replace the existing camera preview or cart workflow.
- Keep the voice feature limited to a small set of competition-safe commands.
- If voice recognition is unavailable, the page must still work with typed input.
- If speech playback is unavailable, the page must still show the response text.
- Avoid fragile cloud dependencies in the default path.
- Keep the K230 focused on vision only.

---

### Task 1: Add A Small Voice-Intent Core And Unit Tests

**Files:**
- Create: `voice.py`
- Create: `tests/test_voice.py`

**Interfaces:**
- Consumes: cart and device state dictionaries shaped like `CartRuntime.get_state()`.
- Produces: `normalize_voice_text(text)`, `resolve_voice_intent(text)`, `format_cart_summary(cart)`, `format_total_summary(cart)`, `format_device_summary(state)`, and `format_checkout_summary(order)`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from voice import (
    format_cart_summary,
    format_checkout_summary,
    format_device_summary,
    format_total_summary,
    normalize_voice_text,
    resolve_voice_intent,
)


def test_normalize_voice_text_strips_noise():
    assert normalize_voice_text("  现在购物车里有什么？  ") == "现在购物车里有什么"
    assert normalize_voice_text("总价多少！！") == "总价多少"


@pytest.mark.parametrize(
    "text,intent",
    [
        ("现在购物车里有什么", "cart_summary"),
        ("总价多少", "cart_total"),
        ("清空购物车", "clear_cart"),
        ("帮我结算", "checkout"),
        ("当前设备状态", "device_status"),
    ],
)
def test_resolve_voice_intent_recognizes_supported_commands(text, intent):
    assert resolve_voice_intent(text) == intent


def test_format_cart_summary_lists_items_and_total():
    cart = {
        "items": [
            {"name": "苹果", "quantity": 2},
            {"name": "香蕉", "quantity": 1},
        ],
        "total_display": "¥9.80",
    }
    assert format_cart_summary(cart) == "当前购物车有苹果2个、香蕉1个，总价¥9.80。"


def test_format_total_summary_handles_empty_cart():
    assert format_total_summary({"total_display": "¥0.00", "item_count": 0}) == "当前购物车为空，总价¥0.00。"


def test_format_device_summary_mentions_port_and_online_state():
    state = {"device": {"connected": True, "port": "COM3"}}
    assert format_device_summary(state) == "设备在线，端口COM3。"


def test_format_checkout_summary_mentions_order_number_and_total():
    order = {"order_number": "SC-20260728-123456-000001", "total_display": "¥12.00", "item_count": 3}
    assert format_checkout_summary(order) == "结算成功，订单号SC-20260728-123456-000001，共3件，合计¥12.00。"
```

- [ ] **Step 2: Run the test and verify it fails because the module is missing**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_voice.py -v -p no:cacheprovider
```

Expected: collection fails with `ModuleNotFoundError: No module named 'voice'`.

- [ ] **Step 3: Implement the helper module**

Create `voice.py` with a small, deterministic rule set:

```python
import re


SUPPORTED_INTENTS = {
    "cart_summary": ("现在购物车里有什么", "购物车里有什么", "当前购物车有什么"),
    "cart_total": ("总价多少", "一共多少钱", "多少钱"),
    "clear_cart": ("清空购物车", "清空"),
    "checkout": ("帮我结算", "结算", "下单"),
    "device_status": ("当前设备状态", "设备状态", "有没有连接"),
}


def normalize_voice_text(text):
    text = (text or "").strip()
    text = re.sub(r"[？?！!。,.，、]+$", "", text)
    return re.sub(r"\s+", "", text)


def resolve_voice_intent(text):
    normalized = normalize_voice_text(text)
    for intent, aliases in SUPPORTED_INTENTS.items():
        if normalized in {normalize_voice_text(alias) for alias in aliases}:
            return intent
    return None


def format_cart_summary(cart):
    items = [item for item in cart.get("items", []) if int(item.get("quantity", 0)) > 0]
    if not items:
        return format_total_summary(cart)
    parts = [f"{item['name']}{item['quantity']}个" for item in items]
    return f"当前购物车有{'、'.join(parts)}，总价{cart.get('total_display', '¥0.00')}。"


def format_total_summary(cart):
    item_count = int(cart.get("item_count", 0) or 0)
    total_display = cart.get("total_display", "¥0.00")
    if item_count <= 0:
        return f"当前购物车为空，总价{total_display}。"
    return f"当前购物车共{item_count}件，总价{total_display}。"


def format_device_summary(state):
    device = state.get("device", {})
    if device.get("connected"):
        port = device.get("port") or "未知端口"
        return f"设备在线，端口{port}。"
    return "设备当前离线。"


def format_checkout_summary(order):
    return (
        f"结算成功，订单号{order['order_number']}，"
        f"共{order['item_count']}件，合计{order['total_display']}。"
    )
```

- [ ] **Step 4: Run the test and verify it passes**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_voice.py -v -p no:cacheprovider
```

Expected: PASS with exit code 0.

- [ ] **Step 5: Commit the voice core**

```powershell
git add voice.py tests/test_voice.py
git commit -m "feat: add voice intent helpers"
```

---

### Task 2: Expose A Flask Voice Command Endpoint

**Files:**
- Modify: `app.py`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: `resolve_voice_intent`, `format_cart_summary`, `format_total_summary`, `format_device_summary`, `format_checkout_summary`.
- Produces: `POST /api/voice/command` and spoken-response JSON shaped like `{intent, action, text, state}`.

- [ ] **Step 1: Write the failing endpoint tests**

Add tests that exercise the existing Flask app:

```python
def test_voice_command_returns_cart_summary(client):
    client.post("/api/snapshot", json={"items": {"apple": 2, "banana": 1}})
    response = client.post("/api/voice/command", json={"text": "现在购物车里有什么"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "cart_summary"
    assert payload["action"] == "none"
    assert payload["text"] == "当前购物车有苹果2个、香蕉1个，总价¥9.50。"
    assert payload["state"]["cart"]["item_count"] == 3


def test_voice_command_can_clear_cart(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    response = client.post("/api/voice/command", json={"text": "清空购物车"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "clear_cart"
    assert payload["action"] == "clear_cart"
    assert payload["text"] == "购物车已清空。"
    assert payload["state"]["cart"]["items"] == []


def test_voice_command_can_checkout(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    response = client.post("/api/voice/command", json={"text": "帮我结算"})

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["intent"] == "checkout"
    assert payload["action"] == "checkout"
    assert payload["state"]["mode"] == "awaiting_clear"
    assert payload["text"].startswith("结算成功，订单号SC-")
```

- [ ] **Step 2: Run the endpoint tests and verify they fail**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py -v -p no:cacheprovider
```

Expected: FAIL because `/api/voice/command` does not exist yet.

- [ ] **Step 3: Wire the endpoint into `app.py`**

Add one route that reuses the existing runtime and database logic:

```python
from voice import (
    format_cart_summary,
    format_checkout_summary,
    format_device_summary,
    format_total_summary,
    resolve_voice_intent,
)


@app.post("/api/voice/command")
def api_voice_command():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "request body must be an object with a text member"}), 400

    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        return jsonify({"error": "request body must be an object with a text member"}), 400

    intent = resolve_voice_intent(text)
    if intent is None:
        state = add_server_identity(runtime.get_state())
        return jsonify(
            {
                "intent": "help",
                "action": "none",
                "text": "我只支持：现在购物车里有什么、总价多少、清空购物车、帮我结算、当前设备状态。",
                "state": state,
            }
        )

    if intent == "cart_summary":
        state = add_server_identity(runtime.get_state())
        return jsonify({"intent": intent, "action": "none", "text": format_cart_summary(state["cart"]), "state": state})

    if intent == "cart_total":
        state = add_server_identity(runtime.get_state())
        return jsonify({"intent": intent, "action": "none", "text": format_total_summary(state["cart"]), "state": state})

    if intent == "device_status":
        state = add_server_identity(runtime.get_state())
        return jsonify({"intent": intent, "action": "none", "text": format_device_summary(state), "state": state})

    if intent == "clear_cart":
        state = add_server_identity(runtime.clear_cart())
        return jsonify({"intent": intent, "action": "clear_cart", "text": "购物车已清空。", "state": state})

    if intent == "checkout":
        try:
            result = runtime.checkout()
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        state = add_server_identity(result)
        return jsonify(
            {
                "intent": intent,
                "action": "checkout",
                "text": format_checkout_summary(result["order"]),
                "state": state,
            }
        ), 201

    return jsonify({"error": "unsupported voice command"}), 400
```

- [ ] **Step 4: Run the Flask tests and verify they pass**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py -v -p no:cacheprovider
```

Expected: PASS with exit code 0.

- [ ] **Step 5: Commit the backend route**

```powershell
git add app.py tests/test_app.py
git commit -m "feat: add voice command endpoint"
```

---

### Task 3: Add The Dashboard Voice UI, Browser Speech Capture, And TTS

**Files:**
- Modify: `templates/index.html`
- Modify: `static/app.js`
- Modify: `static/style.css`
- Modify: `tests/browser_dashboard.cjs`
- Modify: `tests/test_app.py`

**Interfaces:**
- Consumes: `POST /api/voice/command`, current cart state, and the browser `SpeechRecognition`/`speechSynthesis` APIs when available.
- Produces: a voice strip with a mic toggle, transcript display, response display, typed fallback input, and spoken replies.

- [ ] **Step 1: Write the browser-facing contract test**

Extend the frontend contract check so the page must include the new voice controls:

```python
for element_id in (
    "voice-toggle",
    "voice-input",
    "voice-send",
    "voice-transcript",
    "voice-response",
):
    assert f'id="{element_id}"' in html

source = Path(__file__).parents[1].joinpath("static", "app.js").read_text(encoding="utf-8")
assert "/api/voice/command" in source
assert "speechSynthesis" in source
assert "SpeechRecognition" in source or "webkitSpeechRecognition" in source
```

Add one Playwright check that uses the typed fallback so the test does not need a real microphone:

```javascript
async function verifyVoiceCommandPanel(page) {
  await page.route("**/api/voice/command", async (route) => {
    const payload = route.request().postDataJSON();
    assert(payload.text === "当前设备状态", `Unexpected voice payload: ${JSON.stringify(payload)}`);
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        intent: "device_status",
        action: "none",
        text: "设备在线，端口COM3。",
        state: {
          mode: "shopping",
          device: { connected: true, port: "COM3", last_snapshot: {}, last_snapshot_source: "serial", error: null },
          message: "Cart updated from the latest snapshot.",
          unknown_labels: [],
          cart: { items: [], item_count: 0, total_cents: 0, total_display: "¥0.00" },
          orders: [],
          ignored: false,
          camera: { available: false, sequence: 0, received_at: null, byte_size: 0, error: null },
        },
      }),
    });
  });

  await page.fill("#voice-input", "当前设备状态");
  await page.click("#voice-send");
  await page.waitForFunction(() => document.querySelector("#voice-response").textContent.includes("设备在线"));
}
```

Call `verifyVoiceCommandPanel(page)` once after the dashboard loads.

- [ ] **Step 2: Run the frontend contract test and verify it fails**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py -v -p no:cacheprovider
```

Expected: FAIL because the voice strip does not exist yet.

- [ ] **Step 3: Add the voice strip to the dashboard markup**

Add a compact voice section near the cart panel in `templates/index.html`:

```html
<section class="panel voice-panel" aria-labelledby="voice-heading">
  <div class="section-head">
    <div>
      <p class="eyebrow">VOICE ASSISTANT</p>
      <h2 id="voice-heading">语音交互</h2>
    </div>
    <span class="section-code">04</span>
  </div>
  <div class="voice-toolbar">
    <button id="voice-toggle" class="button button-secondary" type="button">开始听写</button>
    <input id="voice-input" class="voice-input" type="text" value="" placeholder="输入或说出指令">
    <button id="voice-send" class="button button-primary" type="button">发送</button>
  </div>
  <p id="voice-transcript" class="voice-line">等待语音输入。</p>
  <p id="voice-response" class="voice-line voice-response">系统会在这里朗读回复。</p>
</section>
```

- [ ] **Step 4: Implement speech capture, typed fallback, and browser TTS**

Add the voice flow to `static/app.js`:

```javascript
let voiceRecognition = null;

function supportsSpeechRecognition() {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function speakVoiceText(text) {
  if (!("speechSynthesis" in window)) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "zh-CN";
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
}

async function sendVoiceCommand(text) {
  const response = await requestJson("/api/voice/command", {
    method: "POST",
    body: JSON.stringify({ text }),
  });
  byId("voice-transcript").textContent = text;
  byId("voice-response").textContent = response.text;
  speakVoiceText(response.text);
  renderState(response.state || lastState);
}

function bindVoiceActions() {
  const toggle = byId("voice-toggle");
  const input = byId("voice-input");
  const send = byId("voice-send");

  const submitTypedCommand = () => {
    const text = input.value.trim();
    if (!text || mutationInFlight) return;
    void sendVoiceCommand(text).catch((error) => showToast(error.message));
  };

  if (!supportsSpeechRecognition()) {
    toggle.disabled = true;
    toggle.textContent = "浏览器不支持";
  } else {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    voiceRecognition = new SpeechRecognition();
    voiceRecognition.lang = "zh-CN";
    voiceRecognition.interimResults = false;
    voiceRecognition.continuous = false;

    voiceRecognition.onresult = (event) => {
      const transcript = event.results[0][0].transcript || "";
      input.value = transcript;
      void sendVoiceCommand(transcript).catch((error) => showToast(error.message));
    };

    voiceRecognition.onerror = () => {
      byId("voice-transcript").textContent = "语音识别失败，请改用键盘输入。";
    };

    toggle.addEventListener("click", () => {
      byId("voice-transcript").textContent = "正在聆听...";
      voiceRecognition.start();
    });
  }

  send.addEventListener("click", submitTypedCommand);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") submitTypedCommand();
  });
}
```

Call `bindVoiceActions()` from `initialize()` before the first state refresh.

- [ ] **Step 5: Style the voice strip so it stays compact and does not fight the main panels**

Add the following CSS to `static/style.css`:

```css
.voice-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}

.voice-toolbar {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
}

.voice-input {
  min-width: 0;
  min-height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line-strong);
  border-radius: 4px;
  font: inherit;
}

.voice-line {
  min-height: 22px;
  color: var(--muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.voice-response {
  color: var(--ink);
  font-weight: 700;
}

@media (max-width: 959px) {
  .voice-toolbar {
    grid-template-columns: 1fr;
  }
}
```

- [ ] **Step 6: Run the frontend and browser tests**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_app.py -v -p no:cacheprovider
node tests\browser_dashboard.cjs
```

Expected: pytest PASS and the browser test passes the voice panel check without breaking the existing camera, cart, and checkout checks.

- [ ] **Step 7: Commit the dashboard voice UI**

```powershell
git add templates/index.html static/app.js static/style.css tests/test_app.py tests/browser_dashboard.cjs
git commit -m "feat: add browser voice assistant UI"
```

---

### Task 4: Document The New Voice Flow And Verify Everything Together

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: the final voice route, browser UI, and existing shopping workflow.
- Produces: operator instructions for when to use the mic, when typed input is enough, and how voice behaves when unavailable.

- [ ] **Step 1: Write the documentation updates**

Add a short section to the README:

```markdown
## Voice Assistant

The dashboard includes a small voice strip for competition demos. Use it to ask:

- 现在购物车里有什么
- 总价多少
- 清空购物车
- 帮我结算
- 当前设备状态

The voice assistant runs in the browser. If speech recognition is unavailable, type the command into the input box and press Enter. If speech playback is unavailable, the response text still appears on screen.
```

- [ ] **Step 2: Run the full regression suite**

Run:

```powershell
.venv\Scripts\python.exe -m pytest tests -v -p no:cacheprovider
.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py voice.py
git diff --check
```

Expected: all tests pass, all compilation checks pass, and there are no whitespace errors.

- [ ] **Step 3: Commit the documentation**

```powershell
git add README.md
git commit -m "docs: describe voice assistant workflow"
```

---

## Self-Review

- Spec coverage: the plan covers browser voice capture, backend intent routing, cart summary, total summary, clear cart, checkout, typed fallback, browser TTS, and documentation.
- Placeholder scan: no unfinished placeholder markers remain in the plan.
- Type consistency: the helper signatures in `voice.py`, the Flask route shape, and the browser payload `{text}` all match across tasks.
- Scope check: this stays within one subsystem and does not touch the K230 runtime.
