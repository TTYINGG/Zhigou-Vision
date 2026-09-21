# Smart Cart Clear Preview And Flexible Voice Design

## Status

Approved by the user on 2026-07-28.

## Goals

1. Keep YOLO recognition on the proven `224 x 224` input while making the browser camera image materially clearer.
2. Keep USB serial traffic and K230 memory usage conservative enough for stable recognition and cart updates.
3. Accept common Chinese paraphrases for the five existing voice intents without adding a cloud or large-language-model dependency.
4. Prevent vague speech from accidentally clearing or checking out the cart.

## Camera Architecture

The K230 sensor uses separate hardware channels for separate jobs:

- Channel 0 remains the LCD/display channel owned by `PipeLine`.
- Channel 2 remains the planar `RGBP888` AI channel at `224 x 224`.
- Channel 1 becomes a packed `RGB888` preview channel at `480 x 360`.

`SmartCartPipeLine` subclasses the board's existing `PipeLine` and preserves its lifecycle. Its `create()` method configures channel 1 before `sensor.run()`. The recognition loop continues to call `get_frame()` for channel 2. Every 3 seconds it snapshots channel 1, compresses that packed image as JPEG at quality 60, and sends the existing Base64 JSON camera message.

The preview must never be built from the AI planar array. Recognition and preview failures remain isolated: a preview encoding failure reports `camera_error` but does not stop YOLO, clear the cart, or mark an open serial port offline.

## Camera Limits

- AI input: exactly `224 x 224` on channel 2.
- Browser preview: exactly `480 x 360` on channel 1.
- Preview pixel format: `Sensor.RGB888`.
- JPEG quality: `60`.
- Preview interval: `3000` ms.
- Maximum encoded JPEG accepted by the device sender: `128 KiB`.
- Transport: existing newline-delimited JSON with Base64 JPEG.

These values prioritize readable still previews while keeping the update rate deliberately low. They are not intended to provide smooth video.

## Voice Intent Architecture

Voice interpretation remains deterministic and offline on the Flask computer. Resolution has two stages:

1. Exact aliases continue to work.
2. A keyword-group matcher recognizes common fillers and paraphrases after punctuation and whitespace normalization.

Intent precedence is `clear_cart`, `checkout`, `cart_total`, `cart_summary`, then `device_status`, so a phrase containing both a cart subject and an explicit action is handled consistently.

### Required Paraphrases

- `帮我看看购物车现在有啥呀` -> `cart_summary`
- `我都买了哪些东西` -> `cart_summary`
- `这些东西总共要付多少钱` -> `cart_total`
- `把购物车里面的东西清掉` -> `clear_cart`
- `可以帮我买单吗` -> `checkout`
- `开发板现在连上了吗` -> `device_status`

### Safety Rules

- `clear_cart` requires both an explicit destructive verb such as `清空`, `清掉`, `删掉`, or `移除`, and a cart/item target such as `购物车`, `商品`, `东西`, or `物品`.
- `checkout` requires an explicit payment/order verb such as `结算`, `买单`, `付款`, `支付`, or `下单`.
- Vague phrases such as `我不买了`, `不要了`, or unrelated speech resolve to no intent and do not mutate state.
- Unknown commands retain the existing help response and typed-input fallback.

## Acceptance

1. Automated tests prove that AI capture remains `224 x 224`, channel 1 is configured as packed `RGB888` at `480 x 360`, and preview snapshots come from channel 1.
2. Camera message metadata reports `480 x 360` and JPEG quality is 60.
3. All required paraphrases resolve to the intended intent; safety-negative phrases resolve to `None`.
4. Existing cart, serial, camera store, Flask API, frontend, and voice tests remain green.
5. The device script compiles under CPython syntax checks. Final physical clarity and K230 runtime stability are confirmed after replacing `/sdcard/main.py` on the board.
