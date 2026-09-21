# WeChat Real-Device Frame Loading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make LAN JPEG frames render in the real-device WeChat Mini Program without changing the K230 video stream.

**Architecture:** Fetch JPEG bytes through `wx.request`, which already reaches the LAN backend on the phone, and convert them to an in-memory Base64 image URL. Preserve serialized polling, generation guards, and double buffering.

**Tech Stack:** WeChat Mini Program JavaScript/WXML, Flask JPEG endpoint, pytest source-contract tests

## Global Constraints

- Do not alter K230 capture, inference, resolution, JPEG quality, or target FPS.
- Only one frame request may be in flight.
- Do not write video frames to the phone filesystem.
- A `204` response is not a reconnect failure.

---

### Task 1: Binary JPEG request helper

**Files:**
- Modify: `tests/test_wxapp.py`
- Modify: `wxapp/utils/api.js`

**Interfaces:**
- Produces: `requestBinary(path, options) -> Promise<{data, statusCode, headers}>`

- [ ] **Step 1: Write a failing source-contract test** requiring `responseType: "arraybuffer"`, response metadata, and exported `requestBinary`.
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_wxapp.py -k real_device_binary -q` **and confirm it fails because the helper is absent.**
- [ ] **Step 3: Implement `requestBinary`** using the existing URL normalization and error metadata conventions.
- [ ] **Step 4: Rerun the focused test and confirm it passes.**

### Task 2: In-memory frame rendering

**Files:**
- Modify: `tests/test_wxapp.py`
- Modify: `wxapp/pages/cart/index.js`

**Interfaces:**
- Consumes: `api.requestBinary(path, options)`
- Produces: Base64 JPEG URLs for the existing `videoUrlA` and `videoUrlB` buffers.

- [ ] **Step 1: Write a failing test** requiring `wx.arrayBufferToBase64`, a JPEG data URL, generation guards, and graceful `204` handling while prohibiting direct WiFi image URLs.
- [ ] **Step 2: Run the focused test and confirm the direct-URL implementation fails.**
- [ ] **Step 3: Replace direct frame URL assignment** with a serialized binary request and in-memory conversion.
- [ ] **Step 4: Run all Mini Program tests.**

### Task 3: Regression verification

**Files:**
- Test only

- [ ] **Step 1: Run** `.venv\Scripts\python.exe -m pytest tests/test_wxapp.py -q`.
- [ ] **Step 2: Run the full Python suite and JavaScript syntax checks available in the repository.**
- [ ] **Step 3: Run `git diff --check` and inspect the scoped diff.**
- [ ] **Step 4: Recompile the Mini Program and scan it on the iPhone for final hardware acceptance.**
