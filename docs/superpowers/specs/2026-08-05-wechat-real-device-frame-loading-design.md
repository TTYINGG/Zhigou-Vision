# WeChat Real-Device Frame Loading Design

## Problem

The real-device WeChat Mini Program can call JSON APIs on the LAN Flask server, but its native `image` component fails when given a direct `http://<LAN-IP>:5000/api/video/latest` URL. The browser remains unaffected. The Mini Program therefore reports `WiFi frame request failed` even while `/api/video/status` reports a healthy stream.

## Design

Add a binary request helper to `wxapp/utils/api.js` that uses `wx.request` with `responseType: "arraybuffer"`. The cart page will request each JPEG through this helper, convert the returned `ArrayBuffer` with `wx.arrayBufferToBase64`, and assign a `data:image/jpeg;base64,...` URL to the inactive image buffer. The existing `bindload` event will atomically make that buffer visible.

The current serialized polling, generation guards, double buffering, backoff, and `onHide`/`onUnload` cleanup remain authoritative. A `204 No Content` response means no new frame and schedules another status check without entering the reconnecting state. Transport or decode failures retain the existing reconnect behavior.

## Performance Constraints

- Do not change K230 capture, inference, JPEG resolution, quality, or target FPS.
- Never allow more than one frame request in flight.
- Keep only the two display buffers; do not persist frames to the filesystem.
- Continue using the latest-frame endpoint so delayed frames are discarded.
- Report source FPS separately from phone rendering behavior.

## Verification

- Static Mini Program tests require `responseType: "arraybuffer"`, Base64 conversion, and no direct HTTP image URL for WiFi frames.
- Existing lifecycle, backoff, double-buffer, API, browser, and backend tests must remain green.
- Final acceptance requires a real iPhone scan because desktop tests cannot reproduce WeChat's native LAN image policy.
