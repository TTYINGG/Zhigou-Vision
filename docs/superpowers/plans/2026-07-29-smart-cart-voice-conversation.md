# Smart Cart Local Voice Conversation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Understand safe Chinese paraphrases with product and quantity slots, and require a short-lived confirmation before voice checkout or clearing.

**Architecture:** Replace the string-only resolver with a typed local command parser driven by the current product catalog. Keep pending destructive actions in a focused in-memory store keyed by a browser conversation ID, then let the Flask route dispatch structured commands to existing runtime methods.

**Tech Stack:** Python 3 standard library, Flask JSON API, browser SpeechRecognition and speechSynthesis, vanilla JavaScript, pytest, Playwright.

## Global Constraints

- Intent parsing and business execution must not call a cloud LLM or external API.
- Browser speech-to-text may depend on browser/Windows services; typed input remains fully supported.
- Clear and checkout voice requests never execute on the first utterance; confirmation expires after 15 seconds.
- A standalone “确认” with no pending action never mutates data.
- Negations such as “不要结算”, “先别清空”, and “不用付款” take precedence over action words.
- Voice removal can reduce only `qr_quantity`; visual-only products instruct the user to remove the object from view.
- Existing physical checkout and clear buttons retain their current API behavior.
- Do not add continuous listening or a wake word.
- Preserve existing working-tree changes and stage only task files after reviewing diffs.

## File Structure

- Modify `voice.py`: structured command type, normalization, Chinese quantity parsing, catalog matching, intent resolution, response formatters.
- Create `voice_sessions.py`: thread-safe 15-second pending-action store.
- Create `tests/test_voice_sessions.py`: deterministic expiry and isolation tests.
- Modify `app.py`: structured voice dispatcher and confirmation execution.
- Modify `static/app.js` and `templates/index.html`: persistent conversation ID and visible voice state.
- Modify `tests/test_voice.py`, `tests/test_app.py`, and `tests/browser_dashboard.cjs`.
- Modify `README.md`: natural examples, confirmation flow, and browser limitation.

---

### Task 1: Structured Local Command Parser

**Files:**
- Modify: `voice.py:1-180`
- Test: `tests/test_voice.py`

**Interfaces:**
- Produces: immutable `VoiceCommand(intent, product_id=None, product_name=None, quantity=1, requires_confirmation=False, reason=None)`.
- Produces: `resolve_voice_command(text, products) -> VoiceCommand`.
- Preserves: cart, total, device, and checkout response formatter functions.

- [ ] **Step 1: Write failing slot, paraphrase, and safety tests**

```python
PRODUCTS = [
    {"id": 4, "sku": "1004", "recognition_label": "bottle", "name": "矿泉水/瓶装饮料"},
    {"id": 33, "sku": "9001", "recognition_label": "tablet", "name": "平板电脑"},
    {"id": 35, "sku": "9003", "recognition_label": "tissue", "name": "纸巾"},
]


@pytest.mark.parametrize("text", ["车里都有啥", "我拿了哪些东西", "现在买了什么"])
def test_summary_paraphrases(text):
    assert resolve_voice_command(text, PRODUCTS).intent == "cart_summary"


def test_remove_command_extracts_chinese_quantity_and_product():
    command = resolve_voice_command("帮我去掉两件纸巾", PRODUCTS)
    assert command == VoiceCommand(
        intent="remove_product", product_id=35, product_name="纸巾", quantity=2
    )


@pytest.mark.parametrize("text", ["不要结算", "先别清空购物车", "不用付款", "我不想下单"])
def test_negated_mutations_never_execute(text):
    command = resolve_voice_command(text, PRODUCTS)
    assert command.intent == "cancel"
    assert command.requires_confirmation is False


def test_product_dont_want_phrase_is_removal_but_negated_remove_is_cancel():
    assert resolve_voice_command("纸巾不要了", PRODUCTS).intent == "remove_product"
    assert resolve_voice_command("不要移除纸巾", PRODUCTS).intent == "cancel"


def test_ambiguous_product_returns_clarification():
    products = PRODUCTS + [{"id": 40, "sku": "9010", "recognition_label": "water bottle", "name": "矿泉水"}]
    command = resolve_voice_command("矿泉水不要了", products)
    assert command.intent == "clarify"
    assert command.reason == "匹配到多个商品：矿泉水/瓶装饮料、矿泉水瓶"
```

- [ ] **Step 2: Run voice tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice.py -q -p no:cacheprovider`

Expected: FAIL because `VoiceCommand` and `resolve_voice_command` do not exist.

- [ ] **Step 3: Implement the command type and Chinese quantities**

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class VoiceCommand:
    intent: str
    product_id: int | None = None
    product_name: str | None = None
    quantity: int = 1
    requires_confirmation: bool = False
    reason: str | None = None


CHINESE_NUMBERS = {
    "一": 1, "两": 2, "二": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


def parse_quantity(text):
    digit = re.search(r"(?<!\d)(\d{1,2})(?:个|件|瓶|本|包|盒)?", text)
    if digit:
        value = int(digit.group(1))
        return value if 1 <= value <= 99 else None
    chinese = re.search(r"([一二两三四五六七八九十])(?:个|件|瓶|本|包|盒)", text)
    return CHINESE_NUMBERS.get(chinese.group(1), 1) if chinese else 1
```

- [ ] **Step 4: Implement catalog aliases and ordered intent resolution**

```python
STATIC_ALIASES = {
    "bottle": ("矿泉水", "瓶装水", "瓶装饮料"),
    "tablet": ("平板", "平板电脑"),
    "boxed milk": ("牛奶", "盒装牛奶"),
    "tissue": ("纸巾", "抽纸"),
    "potato chips": ("薯片", "袋装薯片"),
    "gel pen": ("中性笔", "笔"),
}


def _matching_products(text, products):
    matches = []
    for product in products:
        aliases = {product["name"], product["recognition_label"]}
        aliases.update(STATIC_ALIASES.get(product["recognition_label"], ()))
        if any(normalize_voice_text(alias) in text for alias in aliases):
            matches.append(product)
    return matches


def resolve_voice_command(text, products):
    normalized = normalize_voice_text(text)
    if not normalized:
        return VoiceCommand("help", reason="没有听到指令")
    matches = _matching_products(normalized, products)
    remove_negated = _contains_any(
        normalized, ("不要移除", "别移除", "不要删", "别删", "不用去掉", "不要拿掉")
    )
    remove_requested = _contains_any(
        normalized, ("去掉", "移除", "不要了", "删掉", "拿掉")
    )
    if remove_negated:
        return VoiceCommand("cancel")
    if remove_requested:
        if len(matches) != 1:
            names = "、".join(product["name"] for product in matches)
            reason = f"匹配到多个商品：{names}" if names else "请说明要移除哪件商品"
            return VoiceCommand("clarify", reason=reason)
        quantity = parse_quantity(normalized)
        if quantity is None:
            return VoiceCommand("clarify", reason="商品数量必须在1到99之间")
        product = matches[0]
        return VoiceCommand("remove_product", product["id"], product["name"], quantity)
    clear_negated = _contains_any(normalized, ("不要清空", "别清空", "不用清空", "先别清空"))
    explicit_clear = _contains_any(normalized, ("清空购物车", "清掉购物车"))
    if explicit_clear and not clear_negated:
        return VoiceCommand("clear_cart", requires_confirmation=True)
    if _has_mutation_negation(normalized):
        return VoiceCommand("cancel")
    if _contains_any(normalized, ("确认", "确定", "可以", "好的")):
        return VoiceCommand("confirm")
    if _contains_any(normalized, ("取消", "算了", "不用了")):
        return VoiceCommand("cancel")
    if _matches_clear_cart(normalized):
        return VoiceCommand("clear_cart", requires_confirmation=True)
    if _matches_checkout(normalized):
        return VoiceCommand("checkout", requires_confirmation=True)
    if _matches_cart_total(normalized):
        return VoiceCommand("cart_total")
    if _matches_cart_summary(normalized):
        return VoiceCommand("cart_summary")
    if _matches_device_status(normalized):
        return VoiceCommand("device_status")
    if "摄像" in normalized or "画面" in normalized:
        return VoiceCommand("camera_status")
    return VoiceCommand("help", reason="暂时没有理解这句话")
```

- [ ] **Step 5: Run parser tests and commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice.py -q -p no:cacheprovider`

Expected: all parser and existing formatter tests PASS.

```powershell
git add voice.py tests/test_voice.py
git commit -m "feat: parse structured Chinese voice commands"
```

---

### Task 2: Expiring Per-Browser Confirmation Store

**Files:**
- Create: `voice_sessions.py`
- Create: `tests/test_voice_sessions.py`

**Interfaces:**
- Produces: `PendingVoiceAction(intent, created_at)` and `VoiceConversationStore.set/get/pop/cancel`.
- Uses: caller-provided monotonic clock; default TTL is 15 seconds.

- [ ] **Step 1: Write failing expiry and isolation tests**

```python
def test_pending_action_expires_after_fifteen_seconds():
    clock = FakeClock()
    store = VoiceConversationStore(clock=clock, ttl_seconds=15)
    store.set("browser-a", "checkout")
    assert store.get("browser-a").intent == "checkout"
    clock.advance(15.01)
    assert store.get("browser-a") is None


def test_pop_is_atomic_and_conversations_are_isolated():
    store = VoiceConversationStore()
    store.set("browser-a", "clear_cart")
    store.set("browser-b", "checkout")
    assert store.pop("browser-a").intent == "clear_cart"
    assert store.pop("browser-a") is None
    assert store.get("browser-b").intent == "checkout"
```

- [ ] **Step 2: Run tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice_sessions.py -q -p no:cacheprovider`

Expected: FAIL because the module does not exist.

- [ ] **Step 3: Implement the thread-safe store**

```python
from dataclasses import dataclass
import threading
import time


@dataclass(frozen=True)
class PendingVoiceAction:
    intent: str
    created_at: float


class VoiceConversationStore:
    def __init__(self, clock=time.monotonic, ttl_seconds=15):
        self.clock = clock
        self.ttl_seconds = float(ttl_seconds)
        self._pending = {}
        self._lock = threading.Lock()

    def _live(self, conversation_id):
        action = self._pending.get(conversation_id)
        if action and self.clock() - action.created_at <= self.ttl_seconds:
            return action
        self._pending.pop(conversation_id, None)
        return None

    def set(self, conversation_id, intent):
        action = PendingVoiceAction(intent, self.clock())
        with self._lock:
            self._pending[conversation_id] = action
        return action

    def get(self, conversation_id):
        with self._lock:
            return self._live(conversation_id)

    def pop(self, conversation_id):
        with self._lock:
            action = self._live(conversation_id)
            if action is not None:
                self._pending.pop(conversation_id, None)
            return action

    def cancel(self, conversation_id):
        with self._lock:
            return self._pending.pop(conversation_id, None)
```

- [ ] **Step 4: Run tests and commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice_sessions.py -q -p no:cacheprovider`

Expected: all session tests PASS.

```powershell
git add voice_sessions.py tests/test_voice_sessions.py
git commit -m "feat: store expiring voice confirmations"
```

---

### Task 3: Flask Voice Dispatcher And Confirmed Actions

**Files:**
- Modify: `app.py:23-29,422-619`
- Test: `tests/test_app.py:323-435`

**Interfaces:**
- Consumes: body `{"text":str,"conversation_id":str}` and `resolve_voice_command(text, database.list_products())`.
- Produces: response fields `intent`, `action`, `confirmation_required`, `text`, and `state`.

- [ ] **Step 1: Write failing multi-turn API tests**

```python
def test_voice_checkout_requires_confirmation_and_runs_once(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    first = client.post("/api/voice/command", json={"text": "帮我结账", "conversation_id": "browser-a"})
    assert first.status_code == 200
    assert first.get_json()["confirmation_required"] is True
    assert first.get_json()["state"]["cart"]["item_count"] == 1

    confirmed = client.post("/api/voice/command", json={"text": "确认", "conversation_id": "browser-a"})
    assert confirmed.status_code == 201
    assert confirmed.get_json()["action"] == "checkout"

    repeated = client.post("/api/voice/command", json={"text": "确认", "conversation_id": "browser-a"})
    assert repeated.status_code == 200
    assert repeated.get_json()["action"] == "none"


def test_voice_cancel_discards_pending_clear(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    client.post("/api/voice/command", json={"text": "清空购物车", "conversation_id": "browser-a"})
    canceled = client.post("/api/voice/command", json={"text": "取消", "conversation_id": "browser-a"})
    assert canceled.get_json()["action"] == "cancel"
    assert canceled.get_json()["state"]["cart"]["item_count"] == 1
```

- [ ] **Step 2: Run API tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q -p no:cacheprovider`

Expected: FAIL because checkout currently executes immediately and conversation IDs are ignored.

- [ ] **Step 3: Wire the store and structured resolver**

```python
voice_sessions = VoiceConversationStore()
app.extensions["voice_sessions"] = voice_sessions

def voice_payload(command, text, state, action="none", confirmation_required=False):
    return {
        "intent": command.intent,
        "action": action,
        "confirmation_required": confirmation_required,
        "text": text,
        "state": add_server_identity(state),
    }
```

Validate `conversation_id` with `re.fullmatch(r"[A-Za-z0-9_-]{8,64}", value)` and return 400 for invalid IDs. Resolve products from `database.list_products()` on each command so renamed products and aliases remain current.

- [ ] **Step 4: Dispatch confirmations, cancellation, removal, and queries**

```python
command = resolve_voice_command(text, database.list_products())
if command.intent == "cancel":
    voice_sessions.cancel(conversation_id)
    return jsonify(voice_payload(command, "已取消。", runtime.get_state(), action="cancel"))

if command.intent == "confirm":
    pending = voice_sessions.pop(conversation_id)
    if pending is None:
        return jsonify(voice_payload(command, "当前没有需要确认的操作。", runtime.get_state()))
    if pending.intent == "checkout":
        result = runtime.checkout()
        return jsonify(voice_payload(command, format_checkout_summary(result["order"]), result, action="checkout")), 201
    result = runtime.clear_cart()
    return jsonify(voice_payload(command, "购物车已清空，请移走镜头中的商品。", result, action="clear_cart"))

if command.requires_confirmation:
    voice_sessions.set(conversation_id, command.intent)
    cart = runtime.get_state()["cart"]
    verb = "结算" if command.intent == "checkout" else "清空购物车"
    text = f"当前共{cart['item_count']}件，合计{cart['total_display']}，确认{verb}吗？"
    return jsonify(voice_payload(command, text, runtime.get_state(), confirmation_required=True))

if command.intent == "remove_product":
    result = runtime.remove_qr_item(command.product_id, command.quantity)
    return jsonify(voice_payload(command, f"已移除{command.product_name}{command.quantity}件。", result, action="remove_product"))
```

Keep explicit branches for `cart_summary`, `cart_total`, `device_status`, `camera_status`, `clarify`, and `help`. Convert runtime `ValueError` to a spoken response with unchanged state and HTTP 409 only when the command could not be executed.

- [ ] **Step 5: Run API and full voice tests, then commit**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice.py tests\test_voice_sessions.py tests\test_app.py -q -p no:cacheprovider`

Expected: all selected tests PASS.

```powershell
git add app.py tests/test_app.py
git commit -m "feat: confirm destructive voice actions"
```

---

### Task 4: Browser Conversation Identity And Voice State

**Files:**
- Modify: `static/app.js:1-44,304-438`
- Modify: `templates/index.html:128-143`
- Modify: `static/style.css`
- Test: `tests/test_app.py`
- Test: `tests/browser_dashboard.cjs`

**Interfaces:**
- Produces: stable browser `conversation_id`, DOM ID `voice-state`, and visible “等待确认” state.

- [ ] **Step 1: Write failing frontend contract and browser tests**

```python
def test_voice_frontend_sends_conversation_id_and_shows_confirmation_state(client):
    html = client.get("/").get_data(as_text=True)
    assert 'id="voice-state"' in html
    source = Path("static/app.js").read_text(encoding="utf-8")
    assert "conversation_id" in source
    assert "confirmation_required" in source
    assert "localStorage" in source
```

In Playwright, route the first command to return `confirmation_required: true`, assert the UI says “等待确认”, then route “确认” to `action: checkout` and assert the state returns to “完成”.

- [ ] **Step 2: Run frontend contract tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q -p no:cacheprovider`

Expected: FAIL because no conversation ID or state element exists.

- [ ] **Step 3: Add a stable browser conversation ID**

```javascript
function getVoiceConversationId() {
  const key = "smart-cart-voice-conversation";
  let value = window.localStorage.getItem(key);
  if (!value) {
    value = `browser_${crypto.randomUUID().replaceAll("-", "")}`;
    window.localStorage.setItem(key, value);
  }
  return value;
}

const voiceConversationId = getVoiceConversationId();

async function requestVoiceCommand(text) {
  return requestJson("/api/voice/command", {
    method: "POST",
    body: JSON.stringify({ text, conversation_id: voiceConversationId }),
  });
}
```

- [ ] **Step 4: Render voice lifecycle without changing the microphone fallback**

```html
<span id="voice-state" class="voice-state">就绪</span>
```

```javascript
function setVoiceState(label, className = "") {
  const state = byId("voice-state");
  state.textContent = label;
  state.className = `voice-state ${className}`.trim();
}

// In sendVoiceCommand:
setVoiceState("处理中", "voice-processing");
const response = await requestVoiceCommand(commandText);
setVoiceState(response.confirmation_required ? "等待确认" : "完成",
  response.confirmation_required ? "voice-confirming" : "voice-complete");
```

Preserve `SpeechRecognition.lang = "zh-CN"`, `continuous = false`, typed Enter submission, speechSynthesis, and the existing “请使用文字输入” fallback.

- [ ] **Step 5: Add fixed voice-state styling and run browser tests**

```css
.voice-state {
  min-width: 72px;
  text-align: center;
}

.voice-confirming { color: #8a5a00; }
.voice-complete { color: #167044; }
.voice-processing { color: #315f75; }
```

Run: `.venv\Scripts\python.exe -m pytest tests\test_app.py -q -p no:cacheprovider`

Run: `node tests\browser_dashboard.cjs`

Expected: tests PASS and desktop/mobile checks show no voice toolbar overlap.

- [ ] **Step 6: Commit browser conversation UX**

```powershell
git add static/app.js templates/index.html static/style.css tests/test_app.py tests/browser_dashboard.cjs
git commit -m "feat: show voice confirmation state"
```

---

### Task 5: Voice Documentation And Regression Gate

**Files:**
- Modify: `README.md`

**Interfaces:**
- Produces: exact supported examples and offline boundary.

- [ ] **Step 1: Document natural commands and confirmation**

```markdown
- 查询：`车里都有啥`、`我拿了哪些东西`、`现在合计多少`
- 状态：`开发板连上了吗`、`摄像画面正常吗`
- 扫码商品：`去掉两件纸巾`、`平板电脑不要了`
- 结算：说 `帮我结账` 后，系统播报金额并等待 `确认` 或 `取消`
- 清空：说 `全部不要了，清空购物车` 后仍需再次确认

语义解析在本机完成；Chrome/Edge 的语音转文字是否完全离线取决于浏览器与
Windows。比赛现场始终可以在同一输入框键入自然语言。
```

- [ ] **Step 2: Run complete automated verification**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-voice-final -p no:cacheprovider`

Run: `.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py qr_codes.py voice.py voice_sessions.py`

Run: `git diff --check`

Expected: all tests PASS; compileall and diff check exit 0.

- [ ] **Step 3: Perform the spoken acceptance set**

```text
PASS only if at least ten differently worded commands cover summary, total, device,
camera, QR removal, negated checkout, checkout confirmation, canceled checkout,
clear confirmation, and a meaningless phrase without an unintended mutation.
```

- [ ] **Step 4: Commit voice documentation**

```powershell
git add README.md
git commit -m "docs: explain local voice confirmations"
```
