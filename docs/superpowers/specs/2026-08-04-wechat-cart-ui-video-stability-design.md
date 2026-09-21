# WeChat Smart Cart UI And Video Stability Design

## Context

The WeChat Mini Program already supports the main smart-cart workflow, but the cart page currently looks like a technical console instead of a customer-facing shopping application. Device metrics dominate the first screen, labels mix Chinese and English, video overlays cover the camera image, and the total price has excessive visual weight.

The video path is also bursty. The K230 currently advertises a 20 FPS scheduler target, while observed delivery is generally about 8-11 FPS at 640 x 480. The Flask receiver calculates actual FPS from only five frame intervals, so the displayed value can jump sharply. The Mini Program then uses this noisy value to change its polling delay, which amplifies visible jitter.

## Goals

- Make the Mini Program feel like a modern customer-facing shopping application.
- Preserve the existing cart, checkout, order history, order detail, settings, and voice workflows.
- Preserve 640 x 480 WiFi video and JPEG quality 60.
- Prioritize a stable, low-latency 10 FPS experience over an unstable 20 FPS target.
- Distinguish device, WiFi, video, and USB states so one failed transport does not mark the whole system incorrectly.
- Keep technical diagnostics available without placing them in the primary shopping flow.

## Non-Goals

- This change does not increase the YOLO model input beyond 224 x 224.
- This change does not add new recognition classes or alter product pricing.
- This change does not promise stable 12-20 FPS without physical-board acceptance testing.
- This change does not make the WeChat Developer Tools shell part of the Mini Program UI. Only the phone simulator and real-phone page are user-facing.

## Chosen Approach

Use a customer-first cart layout and a latest-frame video architecture. Keep the K230 preview clear at 640 x 480, cap the normal operating target near 10 FPS, smooth host measurements over about three seconds, and poll serially from the Mini Program at a stable cadence. Technical diagnostics move to Settings.

## Page Structure

### Cart Page

The cart page is ordered by customer importance:

1. A compact title row labeled `智能购物车` with a small device-status indicator.
2. One concise status line for camera, WiFi, and smoothed video FPS.
3. A full-width 4:3 live image without status badges covering the frame.
4. The current cart, where each row contains product name, unit price, quantity controls, and subtotal.
5. A persistent checkout area above the tab bar showing item count, total amount, and `立即结算`.

All customer-facing labels are Chinese. The page uses unframed sections and dividers instead of stacking multiple diagnostic cards. Empty-cart and reconnecting states occupy stable dimensions so they do not shift surrounding content.

### Orders Page

The orders page retains order history. Selecting an order opens its existing detail page. A completed checkout may navigate directly to that same detail route using the order ID.

### Settings Page

Settings retains server configuration and voice controls. A `设备详情` section contains COM port, device heartbeat, WiFi IP, video peer, resolution, target FPS, measured FPS, frame size, dropped-frame counters, and protocol errors. These values remain available for competition diagnosis but are removed from the shopping page.

## Video Data Flow

1. K230 captures the dedicated 640 x 480 preview channel and encodes JPEG at quality 60.
2. K230 sends frame records through the existing WiFi protocol while YOLO continues to use the independent 224 x 224 inference channel.
3. Flask validates the record and replaces the latest-frame slot. It never queues old frames for later display.
4. `/api/video/latest` returns only the newest accepted JPEG.
5. The Mini Program requests one frame at a time. The next request is scheduled only after the current request and image load finish or fail.
6. `onHide` and `onUnload` stop polling. `onShow` starts a fresh generation so callbacks from the previous page lifecycle cannot overwrite current state.

## Frame Scheduling And Measurement

- The normal K230 target is 10 FPS at 640 x 480.
- Network backpressure may reduce the active target to 8 FPS.
- Recovery raises the active target gradually back to 10 FPS.
- Automatic promotion to 20 FPS is disabled for the normal profile.
- Flask computes displayed FPS from a rolling time window of approximately three seconds rather than the most recent five intervals.
- The Mini Program does not derive its next polling delay from instantaneous measured FPS. It uses a stable 10 FPS target with serialized requests and latest-frame semantics.
- A later 12 FPS profile may be enabled only after the 10 FPS profile passes physical-board stability testing.

## State And Error Handling

The UI treats these states independently:

- `设备`: serial device connection and heartbeat.
- `WiFi`: K230 network connectivity and IP information.
- `视频`: WiFi video socket and freshness of the latest accepted frame.
- `USB 备用画面`: low-rate fallback availability.

A short WiFi interruption retains the last valid frame for a limited freshness period. Once stale, the page shows `视频重连中` instead of presenting an old or gray frame as live video. If USB fallback is available, it may be shown with an explicit `备用模式` label. Recovery switches back to WiFi only after a valid fresh WiFi frame loads successfully.

Development may continue to use LAN HTTP with domain validation disabled in WeChat Developer Tools and real-device debugging. A distributable Mini Program requires HTTPS and a configured legal request/download domain.

## Testing

### Automated Tests

- Receiver FPS remains smooth across bursty frame arrival patterns.
- The latest-frame store overwrites old frames and does not create a backlog.
- Mini Program polling is serialized and independent of instantaneous FPS.
- Polling stops on `onHide` and `onUnload`, then restarts safely on `onShow`.
- Failed requests use bounded retry backoff and recover after a valid frame.
- WiFi, USB, device, and stale-video states map to the correct Chinese labels.
- Cart add, decrement, remove, clear, checkout, order list, and order detail workflows remain intact.
- Layout contracts are checked at representative small, standard, and large phone widths.
- All Mini Program JavaScript files pass syntax checks and the full Python test suite passes.

### Physical Acceptance

Run the temporary device script from CanMV IDE before replacing `/sdcard/main.py`. Then test the complete system for ten continuous minutes with the K230, Flask host, WeChat Developer Tools, and a real phone where available.

Acceptance requires:

- 640 x 480 fresh frames remain readable.
- Measured delivery stays primarily within 9-11 FPS under normal hotspot conditions.
- The display does not accumulate latency or continue showing queued old frames.
- Disconnecting and restoring WiFi recovers automatically.
- Repeated Mini Program foreground/background transitions do not create duplicate polling loops.
- YOLO recognition, cart mutation, voice, checkout, and order detail remain functional while video is active.
- K230 LCD and startup remain free of black-screen regressions.

## Deployment And Rollback

Desktop tests do not prove K230 media behavior. The updated device script must first run temporarily in CanMV IDE without a traceback. Only after physical acceptance may it replace `/sdcard/main.py`. Keep `/sdcard/main_backup.py` available for immediate rollback.

## Future FPS Increase

After the stable 10 FPS profile passes the ten-minute acceptance test, test 12 FPS as a separate profile. Promote it only if clarity, recognition, thermals, reconnect behavior, and latency remain acceptable. Do not restore automatic 20 FPS promotion based only on short benchmark bursts.
