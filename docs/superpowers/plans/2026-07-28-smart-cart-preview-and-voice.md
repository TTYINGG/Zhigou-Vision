# Smart Cart Clear Preview And Flexible Voice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide a clearer K230 browser preview without changing YOLO input and accept safe Chinese voice paraphrases.

**Architecture:** Add an independent K230 channel-1 packed RGB preview to a small `PipeLine` subclass while leaving channel 2 at `224 x 224` for recognition. Extend the existing offline voice resolver with ordered keyword groups and explicit safeguards for destructive intents.

**Tech Stack:** CanMV K230 MicroPython, YOLOv8, USB JSON Lines/Base64 JPEG, Python 3, Flask, pytest, AST-based device tests.

## Global Constraints

- AI input stays exactly `224 x 224` on channel 2.
- Preview is exactly `480 x 360`, `Sensor.RGB888`, channel 1, JPEG quality `60`, interval `3000` ms, and maximum `128 KiB`.
- Existing JSON Base64 camera transport remains compatible with the PC serial reader.
- No cloud service, LLM, or additional K230 audio workload is introduced.
- `clear_cart` and `checkout` require explicit action words; `我不买了` must not mutate the cart.
- Existing uncommitted project changes must be preserved.

---

### Task 1: Independent K230 Preview Channel

**Files:**
- Modify: `tests/test_snapshot_stabilizer.py`
- Modify: `device/canmv_smart_cart.py`

**Interfaces:**
- Consumes: CanMV `PipeLine`, `Sensor`, `CAM_CHN_ID_1`, current `build_camera_frame_message()` and `extract_jpeg_bytes()`.
- Produces: `SmartCartPipeLine.create()`, `capture_camera_preview(pipeline) -> bytes`, and `CAMERA_PREVIEW_SIZE == (480, 360)`.

- [ ] **Step 1: Write failing device structure and behavior tests**

Add tests that assert the constants are `(480, 360)`, quality `60`, interval `3000`, and transport metadata reports `480 x 360`. Parse the device AST to assert `SmartCartPipeLine.create()` configures `CAM_CHN_ID_1` with `Sensor.RGB888`, the main loop instantiates `SmartCartPipeLine`, and preview capture calls `pipeline.sensor.snapshot(chn=CAM_CHN_ID_1)` while AI `rgb888p_size` remains `[224, 224]`.

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py -q --basetemp=work\pytest-camera-red -p no:cacheprovider`

Expected: failures show the old `(224, 224)` preview and missing `SmartCartPipeLine`/channel-1 capture.

- [ ] **Step 3: Implement the independent preview channel**

Add `SmartCartPipeLine(PipeLine)` using the official `PipeLine.create()` lifecycle, with channel 1 configured before `sensor.run()`:

```python
self.sensor.set_framesize(
    width=CAMERA_PREVIEW_SIZE[0],
    height=CAMERA_PREVIEW_SIZE[1],
    chn=CAM_CHN_ID_1,
)
self.sensor.set_pixformat(Sensor.RGB888, chn=CAM_CHN_ID_1)
```

Capture packed preview frames independently:

```python
def capture_camera_preview(pipeline):
    preview = pipeline.sensor.snapshot(chn=CAM_CHN_ID_1)
    return extract_jpeg_bytes(preview.compress(quality=CAMERA_JPEG_QUALITY))
```

Replace only the preview encoding call in the timed block. Keep `img = pl.get_frame()` and all YOLO processing unchanged.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run: `.venv\Scripts\python.exe -m pytest tests\test_snapshot_stabilizer.py tests\test_serial.py tests\test_camera_frames.py -q --basetemp=work\pytest-camera-green -p no:cacheprovider`

Expected: all selected tests pass.

### Task 2: Safe Natural Voice Paraphrases

**Files:**
- Modify: `tests/test_voice.py`
- Modify: `voice.py`

**Interfaces:**
- Consumes: `normalize_voice_text(text) -> str` and existing intent names.
- Produces: `resolve_voice_intent(text) -> str | None` with exact aliases plus ordered keyword matching.

- [ ] **Step 1: Write failing paraphrase and safety tests**

Add parameterized positive cases for all six required paraphrases. Add negative cases including `我不买了`, `不要了`, `清楚购物车里有什么`, empty input, and unrelated speech; each must resolve to `None`.

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice.py -q --basetemp=work\pytest-voice-red -p no:cacheprovider`

Expected: paraphrase cases fail because exact aliases do not match.

- [ ] **Step 3: Implement ordered keyword-group matching**

Keep the existing aliases and add small helper predicates based on `any(keyword in text for keyword in group)`. Resolve explicit clear and checkout verbs first, then total-price language, cart-content language, and device connection language. Require both destructive verb and target for `clear_cart`; never infer a destructive intent from vague refusal language.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run: `.venv\Scripts\python.exe -m pytest tests\test_voice.py tests\test_app.py -q --basetemp=work\pytest-voice-green -p no:cacheprovider`

Expected: all selected tests pass.

### Task 3: Documentation And Full Verification

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: final device constants and accepted voice examples.
- Produces: deployment and judge-demo instructions matching the implementation.

- [ ] **Step 1: Update user documentation**

Document that `224 x 224` is the AI channel, `480 x 360` is the low-rate browser preview channel, and physical deployment requires replacing `/sdcard/main.py`. Update voice examples to include natural paraphrases and state that dangerous actions require explicit verbs.

- [ ] **Step 2: Run the complete automated suite**

Run: `.venv\Scripts\python.exe -m pytest tests -q --basetemp=work\pytest-final -p no:cacheprovider`

Expected: all tests pass.

- [ ] **Step 3: Run syntax and diff checks**

Run: `.venv\Scripts\python.exe -m compileall app.py camera_frames.py database.py device\canmv_smart_cart.py voice.py`

Run: `git diff --check`

Expected: compilation succeeds; diff check reports no content errors. Existing line-ending warnings may remain informational.
