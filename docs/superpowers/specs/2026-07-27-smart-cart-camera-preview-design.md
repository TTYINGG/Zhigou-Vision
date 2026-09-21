# Smart Cart Camera Preview And Catalog Expansion Design

## Status

Approved by the user on 2026-07-27.

## Goals

1. Show a real, recent K230 camera image in the browser dashboard while the board remains connected to the computer by USB.
2. Preserve reliable shopping-cart updates from the existing K230 recognition snapshots.
3. Expand the product catalog using only labels already supported by the deployed YOLOv8 COCO model.
4. Make the dashboard device status accurately distinguish serial connectivity, recognition data, and camera-frame availability.

## Constraints And Non-Goals

- The Lushan Pi K230 is USB-connected and does not provide a Wi-Fi or LAN video stream.
- The page will show a low-frame-rate live preview, not a smooth video stream.
- The project continues to use the existing YOLOv8 COCO model. It will not recognize arbitrary product brands, packaging, or unsupported categories such as tablets.
- Existing cart data and historical orders must be retained.

## Architecture

The K230 keeps its current recognition loop and LCD overlay. The computer-side Flask process remains the sole owner of the COM port.

The USB serial link carries two independent message types:

1. A newline-delimited JSON recognition snapshot, unchanged from the current protocol.
2. A length-delimited JPEG camera-frame packet, sent at a deliberately low rate.

The Python serial reader parses both types. Recognition snapshots update the cart. A new, thread-safe in-memory camera-frame store retains only the newest valid JPEG. Flask exposes the latest JPEG and camera metadata; the page refreshes the JPEG independently from the normal state polling.

This separation means a bad or delayed image does not block the cart API, and a camera-frame failure does not mark the serial device offline.

## Serial Protocol

### Recognition Snapshot

The existing payload stays unchanged:

```text
{"type":"snapshot","items":{"apple":1,"bowl":1}}\n
```

### Camera Frame

The preferred frame packet is:

```text
SCIMG/1 <jpeg-byte-length> <sum32-hex>\n
<exactly jpeg-byte-length binary JPEG bytes>
```

`sum32` is the unsigned 32-bit sum of JPEG byte values, encoded as hexadecimal. It is intentionally lightweight so it can be calculated on the K230 without an extra dependency.

The reader must enforce a maximum frame size, validate the length, checksum, and JPEG start/end markers, and discard invalid frames. It must never interpret JPEG bytes as JSON lines. A read timeout while receiving a frame discards that frame and resumes searching for the next protocol header.

The initial K230 configuration is conservative:

- JPEG target size: about 160 x 120 pixels.
- JPEG quality: 35.
- Frame interval: 5 seconds.
- Maximum accepted JPEG size on the computer: 64 KiB.

These are named settings rather than fixed assumptions. Real-board testing may increase the resolution or shorten the interval only after confirming that cart snapshots remain responsive and the COM port remains connected.

## Backend Changes

### Camera Frame Store

Introduce a small synchronized component responsible for one job: storing and returning the latest valid JPEG and metadata. It holds:

- JPEG bytes.
- Incrementing sequence number.
- Receipt time.
- Byte size.
- Last frame error, if any.

It has no database responsibility and does not persist images to disk.

### API

- `GET /api/camera/frame`: returns the newest JPEG with no-cache headers. It returns a clear no-frame response before the first valid image arrives.
- `GET /api/state`: adds a `camera` section with availability, sequence number, timestamp, byte size, and last error.

The existing API routes, checkout behavior, cart synchronization, and serial snapshot schema remain compatible.

### Device Connection Contract

`device.connected` means the configured or discovered serial port is currently open in the Python serial reader. It is set true immediately after a successful COM-port open and false only on an open/read failure, close, or USB removal.

`device.last_seen_at` records the latest valid recognition snapshot separately. Camera receipt metadata is separate again under `camera`.

HTTP simulator snapshots must remain labeled as simulator data and must not set a real USB device online. Conversely, JPEG transfer errors must only affect `camera.error`, not `device.connected`.

The state response continues to expose server identity and serial-reader diagnostics so the UI can identify a different running project copy or incorrect process.

## Frontend Changes

The current static image in the visual-acquisition panel becomes an image element backed by `/api/camera/frame`.

- The dashboard polls normal state once per second, as today.
- It refreshes the JPEG only when the reported camera sequence changes, adding a cache-busting query value.
- The visual panel displays the real K230 image, last receipt time, and a compact camera status.
- Before the first frame, or after a frame error, it keeps a stable placeholder and shows the camera status without changing device connectivity.
- Device status remains based strictly on `device.connected`; it shows the COM port separately from the recognition source and camera status.

## Product Catalog Expansion

The catalog expansion must stay within the labels already provided by the deployed COCO model. It must not add `tablet`, `water`, or other unsupported recognition labels. A tablet may be classified by COCO as a laptop or cell phone, but the application must not claim that this is reliable tablet recognition.

The existing `bottle` product remains the same recognition class and price, but its Chinese display name becomes `矿泉水/瓶装饮料`. COCO cannot distinguish mineral water from every other bottled drink.

The K230 `SHOPPING_LABELS` and the database default product catalog gain these supported labels:

| Recognition label | Display name | Demo price |
| --- | --- | --- |
| `wine glass` | 红酒杯 | 12.00 yuan |
| `bowl` | 碗 | 8.00 yuan |
| `broccoli` | 西兰花 | 6.50 yuan |
| `carrot` | 胡萝卜 | 3.00 yuan |
| `hot dog` | 热狗 | 10.00 yuan |
| `toothbrush` | 牙刷 | 6.00 yuan |
| `book` | 书本 | 28.00 yuan |
| `cell phone` | 手机 | 2999.00 yuan |
| `laptop` | 笔记本电脑 | 5999.00 yuan |
| `mouse` | 鼠标 | 59.00 yuan |
| `keyboard` | 键盘 | 129.00 yuan |
| `remote` | 遥控器 | 39.00 yuan |
| `backpack` | 双肩包 | 89.00 yuan |
| `handbag` | 手提包 | 159.00 yuan |
| `umbrella` | 雨伞 | 39.00 yuan |
| `suitcase` | 行李箱 | 299.00 yuan |
| `fork` | 叉子 | 8.00 yuan |
| `knife` | 餐刀 | 12.00 yuan |
| `spoon` | 勺子 | 8.00 yuan |
| `scissors` | 剪刀 | 15.00 yuan |
| `clock` | 时钟 | 59.00 yuan |
| `sports ball` | 运动球 | 79.00 yuan |
| `teddy bear` | 玩具熊 | 69.00 yuan |

Together with the nine existing labels, the final catalog contains 32 COCO-supported recognition labels. The database initialization path inserts missing labels while preserving existing rows, cart contents, and all historical orders. It updates the `bottle` display name without changing its stored price. The product simulator obtains the expanded catalog through the existing products API.

## Error Handling

- Invalid image header, invalid length, checksum mismatch, bad JPEG markers, or frame timeout: discard only the image frame and record `camera.error`.
- Invalid JSON snapshot: ignore it as before; keep the serial reader running.
- Serial-port discovery/open/read failure: set the serial status offline with a specific error and retry automatically.
- Reconnection: after a successful port open, set online and show the active port before the first new item is recognized.
- Camera frame unavailable: never clear the cart or change the device status to offline.

## Testing And Acceptance

### Automated Tests

1. Parse valid JSON snapshots unchanged.
2. Parse a valid JPEG frame, including fragmented serial reads.
3. Reject oversized frames, bad checksums, truncated frames, and invalid JPEG markers without stopping subsequent snapshot parsing.
4. Verify camera API behavior before and after a valid frame arrives.
5. Verify state includes camera metadata.
6. Verify new products are visible in a newly initialized and an existing database without deleting orders.
7. Verify serial connection status is true on a successful port open, remains true after a camera-frame error, becomes false on a read/open error, and returns true after reconnection.

### Real-Board Acceptance

1. Start the Flask app with the correct COM port while K230 is USB-connected. The page shows `Online / COMx` within the normal polling interval even before an item is recognized.
2. Scan a supported item. The cart and total update, and the page remains online.
3. The visual panel receives real K230 camera images at the configured low rate.
4. Deliberately skip or corrupt a frame. The page reports a camera problem but keeps the device online and the cart functional.
5. Unplug the USB cable. The page reports offline. Reconnect it and confirm automatic recovery to online.
6. Adjust image interval, resolution, and quality only after recording image size, update latency, and any impact on recognition responsiveness.

## Deployment

The finalized K230 script is copied to `/sdcard/main.py` and started independently by rebooting the board. The PC starts the Flask app with the existing serial environment variables and opens the local dashboard. The K230 script and `app.py` must be updated as a matched protocol pair.
