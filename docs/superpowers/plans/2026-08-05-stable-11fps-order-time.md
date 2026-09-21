# Stable 11 FPS and China Order Time Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make 11 FPS the coordinated default video target and display all order timestamps in China Standard Time.

**Architecture:** Keep order timestamps stored as SQLite UTC and convert only at the database serialization boundary. Add 11 FPS to the existing device/host control protocol and make it the default ceiling used by the K230 sender and serialized Mini Program polling loop.

**Tech Stack:** Python 3, SQLite, Flask, CanMV MicroPython source, WeChat Mini Program JavaScript/WXML, pytest.

## Global Constraints

- Preserve the current camera preview resolution, JPEG quality 60, YOLO input 224 x 224, latest-frame replacement, and reconnect behavior.
- Keep 10, 12, 15, and 20 FPS control values backward compatible.
- Store database timestamps in UTC and expose order timestamps as fixed UTC+8 using `YYYY-MM-DD HH:MM:SS`.
- Do not rewrite existing database rows.
- Real hardware acceptance requires ten minutes near 10.5-11.5 FPS with increasing sequence and no heartbeat, recognition, or UI freeze.

---

### Task 1: China Standard Time Order Serialization

**Files:**
- Modify: `tests/test_database.py`
- Modify: `database.py`

**Interfaces:**
- Consumes: SQLite `orders.created_at` strings in `YYYY-MM-DD HH:MM:SS` UTC format.
- Produces: `format_order_created_at(value: str) -> str`, returning UTC+8 display text or the original value when parsing fails.

- [ ] **Step 1: Write failing serialization tests**

Add tests that insert `2026-08-05 02:34:59` into an order and assert both `list_orders()` and `get_order()` return `2026-08-05 10:34:59`. Add a rollover case asserting `2026-08-05 20:30:00` becomes `2026-08-06 04:30:00`, and a malformed value case that remains unchanged.

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_database.py -q
```

Expected: the UTC+8 assertions fail because `_get_order()` currently returns the stored UTC string unchanged.

- [ ] **Step 3: Implement the conversion boundary**

In `database.py`, define fixed UTC and UTC+8 timezone objects and a helper equivalent to:

```python
def format_order_created_at(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return value
    localized = parsed.replace(tzinfo=timezone.utc).astimezone(CHINA_TIMEZONE)
    return localized.strftime("%Y-%m-%d %H:%M:%S")
```

Use it only for the `created_at` field returned by `_get_order()`.

- [ ] **Step 4: Run database tests and verify GREEN**

Run the command from Step 2. Expected: all database tests pass.

### Task 2: K230 and Host 11 FPS Protocol

**Files:**
- Modify: `tests/test_canmv_video_source.py`
- Modify: `tests/test_wifi_video.py`
- Modify: `tests/test_app.py`
- Modify: `device/canmv_smart_cart.py`
- Modify: `wifi_video.py`
- Modify: `app.py`

**Interfaces:**
- Consumes: `TARGET_FPS` control payload with integer `target_fps`.
- Produces: accepted target set `{10, 11, 12, 15, 20}`, default target 11, and runtime promotion `10 -> 11` when the ceiling is 11.

- [ ] **Step 1: Write failing device, receiver, and API tests**

Assert:

```python
assert namespace["VIDEO_DEFAULT_TARGET_FPS"] == 11
assert namespace["next_fps_level"](10, 1, 11) == 11
assert receiver.status()["target_fps"] == 11
assert receiver.send_control("TARGET_FPS", target_fps=11)["accepted"] is True
```

Add API assertions that 11 is accepted and an unsupported 13 remains rejected.

- [ ] **Step 2: Run focused tests and verify RED**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_canmv_video_source.py tests\test_wifi_video.py tests\test_app.py -q
```

Expected: failures show the current default is 12 and 11 is rejected.

- [ ] **Step 3: Implement protocol constants**

Apply these values consistently:

```python
VIDEO_RUNTIME_FPS_LEVELS = (8, 10, 11, 12, 15, 20)
VIDEO_TARGET_FPS_VALUES = (10, 11, 12, 15, 20)
VIDEO_DEFAULT_TARGET_FPS = 11
```

Use the set form in host files. Keep K230 `active_fps = 10`, pressure margin 0, and all existing adaptive promotion/demotion logic.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the command from Step 2. Expected: all focused protocol and API tests pass.

### Task 3: Mini Program 11 FPS Polling and Settings

**Files:**
- Modify: `tests/test_wxapp.py`
- Modify: `wxapp/pages/cart/index.js`
- Modify: `wxapp/pages/settings/index.js`
- Modify: `wxapp/pages/settings/index.wxml`

**Interfaces:**
- Consumes: `/api/video/status.target_fps` and settings radio selection.
- Produces: 11 FPS default polling delay of approximately 91 ms and an 11 FPS recommended setting.

- [ ] **Step 1: Write failing Mini Program source tests**

Assert both JavaScript pages declare an 11 FPS default, the settings template contains a checked 11 FPS option, and polling still uses recursive `setTimeout` without `setInterval`.

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_wxapp.py -q
```

Expected: default and settings assertions fail on the existing 12 FPS values.

- [ ] **Step 3: Implement Mini Program defaults and labels**

Set both JavaScript defaults to 11. Replace the normal settings choices with `10 FPS (stable)`, `11 FPS (recommended)`, and `12 FPS (high load)` while leaving higher values available through the API for compatibility testing.

- [ ] **Step 4: Run Mini Program tests and syntax checks**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_wxapp.py -q
node --check wxapp\pages\cart\index.js
node --check wxapp\pages\settings\index.js
```

Expected: tests and both syntax checks pass.

### Task 4: Documentation and Full Verification

**Files:**
- Modify: `README.md`
- Modify: `docs/k230-wifi-video-deployment.md`
- Modify: `docs/wechat-mini-program-setup.md`

**Interfaces:**
- Consumes: implemented 11 FPS and UTC+8 behavior.
- Produces: deployment instructions consistent with actual defaults and acceptance criteria.

- [ ] **Step 1: Update operational documentation**

Document 11 as the default/recommended target, 10 as the fallback, 12 as high load, and explain that order API timestamps are displayed in UTC+8 while SQLite remains UTC.

- [ ] **Step 2: Run the complete regression suite**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp .pytest-tmp\stable-11fps
```

Expected: zero failed tests.

- [ ] **Step 3: Verify source consistency and whitespace**

Run:

```powershell
rg -n "DEFAULT_TARGET_FPS = 12|default target of `12 FPS`|12 FPS.*recommended" device wifi_video.py app.py wxapp README.md docs
git diff --check
```

Expected: no stale 12 FPS default/recommended text in active code or deployment documentation, and no whitespace errors.

- [ ] **Step 4: Perform the real-board deployment gate**

Run `device/canmv_smart_cart.py` temporarily in CanMV IDE, then deploy it as `/sdcard/main.py`. Close CanMV IDE, start one Flask process, rebuild the Mini Program, select 11 FPS, and monitor `/api/video/status` for ten minutes before declaring hardware stability.
