# K230 WiFi Video Deployment Runbook

This runbook is for the current smart-cart architecture. It is a deployment procedure, not a
hardware-success report.

## Architecture Contract

The transport boundaries are fixed:

| Path | Authority | Port/API | Failure behavior |
| --- | --- | --- | --- |
| K230 USB serial | Heartbeat, scan events, QR events, cart authority, low-rate JPEG fallback | USB CDC / configured COM port at `115200` baud | USB status is independent from WiFi video |
| K230 WiFi | Video frames only | TCP `8765` to the Windows PC | Video may be offline/reconnecting while USB remains online |
| Windows host | Flask, SQLite, TCP receiver, API bridge | Flask `0.0.0.0:5000` | The host serves browser and Mini Program clients |
| WeChat DevTools | Client UI and video polling | `http://<PC-IP>:5000` | Use the PC private LAN IPv4, never client-local `127.0.0.1` |

Keep the private device file on the K230:

```python
# /sdcard/wifi_config.py
WIFI_SSID = "your-ssid"
WIFI_PASSWORD = "your-password"
VIDEO_HOST = "<PC-private-LAN-IPv4>"
VIDEO_PORT = 8765
```

Never put a real SSID, password, token, or private IP in this repository or in a shared
screenshot. The PC endpoint is the Windows machine's current private LAN IPv4.

## Host Preparation

Install dependencies, including Pillow:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Pillow is required for Windows-side JPEG decoding and validation in `wifi_video.py`.

Find the USB port and PC LAN IPv4:

```powershell
[System.IO.Ports.SerialPort]::GetPortNames() | Sort-Object
ipconfig
```

Allow the demo on the Windows Private profile. Either allow Python through Windows Defender
Firewall for Private networks or create explicit inbound rules:

```powershell
New-NetFirewallRule -DisplayName "Smart Cart Flask 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Private
New-NetFirewallRule -DisplayName "Smart Cart K230 WiFi Video 8765" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private
```

These commands require an elevated PowerShell. Do not broaden them to the Public profile.

Start the current host exactly once:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
.\.venv\Scripts\Activate.ps1
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

Replace `COM3` with the actual detected port. The process owns Flask `5000` and video TCP
`8765`. Verify locally:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/state
Invoke-RestMethod http://127.0.0.1:5000/api/video/status
```

## WeChat DevTools

Import `wxapp/` and set the Mini Program base URL to:

```text
http://<PC-IP>:5000
```

In DevTools **Details > Local Settings**, disable validation of:

- legal request domains;
- web-view business domains;
- TLS version;
- HTTPS certificates.

These disabled checks and local HTTP are for the demo only. Production requires an approved HTTPS
request domain and certificate.

## Video API Smoke Checks

The current API contract is:

```text
GET  /api/video/status
GET  /api/video/latest
GET  /api/video/stream
POST /api/video/control
```

The current K230 device script starts video automatically after the TCP connection is
established. The initial test does not require a `START` request; `START` and `STOP` remain
available for optional remote control after the stream is working.

`/api/video/status` is non-blocking and exposes the requested `enabled` switch, receiver stage,
sequence, stale state, target FPS, measured FPS, connection peer, and error counters.

`/api/video/latest` returns the latest validated JPEG. A client may send
`?sequence=<last-sequence>`; the server returns `204` when that sequence is still current and a
JPEG when a newer frame exists.

`/api/video/stream` yields multipart MJPEG-style frames for browser or diagnostic clients. The
WeChat Mini Program uses status plus latest-frame polling so it can stop work outside the
foreground.

`/api/video/control` accepts JSON commands:

```json
{"command":"START"}
{"command":"STOP"}
{"command":"TARGET_FPS","target_fps":11}
```

Only `10`, `11`, `12`, `15`, and `20` are accepted as target FPS values. The device begins streaming
at an active `10 FPS` with a default `11 FPS` target. Healthy deliveries promote it to `11 FPS`;
transport pressure may demote it to `10` or the internal `8 FPS` floor before it recovers. `12 FPS`
is a high-load option, while `15 FPS` and `20 FPS` remain compatibility/test targets.
`/api/video/status` reports the selected target separately from measured FPS; record the measured
value rather than assuming the target was reached.

The USB fallback remains the existing `/api/camera/frame` path. A video-only outage must not
change `/api/state` USB connectivity or stop scan events.

## Safe Device Gate

### Preserve rollback first

Before touching the candidate deployment, copy the known-good startup file on the device to:

```text
/sdcard/main_backup.py
```

Keep that backup on the device until the complete physical acceptance is finished.

### Temporary CanMV IDE run

1. Open the candidate `device/main.py` in CanMV IDE.
2. Run it temporarily from the IDE.
3. Confirm the camera starts, LCD output appears, YOLO inference runs, and the terminal has no
   traceback.
4. Confirm USB heartbeat and scan events still arrive.
5. Confirm `/sdcard/wifi_config.py` is private and contains the PC's current LAN IPv4 in
   `VIDEO_HOST`, with port `8765`.
6. Confirm the K230 connects to the host's TCP `8765` receiver and `/api/video/status` changes
   from disconnected/reconnecting to a connected or streaming state.
7. Confirm the latest JPEG changes as the video sequence increases.

An IDE Run only proves temporary execution. It is not proof that `/sdcard/main.py` will boot.

### Three cold boots

Before replacing the stable boot script:

1. Stop the IDE run.
2. Restart or power-cycle the K230 without clicking IDE Run.
3. Confirm LCD and YOLO start automatically.
4. Confirm USB heartbeat and scan-to-cart behavior.
5. Confirm WiFi connection/reconnect and TCP video.
6. Repeat the complete check for three cold boots.

Every boot must be free of black screens, traceback output, restart loops, missing LCD/YOLO, USB
regressions, and video-only failures that interfere with cart operation.

### Ten-minute and weak-network checks

After three cold boots, run the complete system for at least 10 minutes. Record:

- target FPS and measured FPS for `10`, default `11`, and, if attempted, high-load `12`;
- JPEG dimensions, average size, and video latency;
- accepted frames, overwritten/dropped frames, sequence gaps, duplicate/out-of-order frames;
- CRC errors and JPEG decode/content errors;
- TCP disconnects, reconnect time, and whether the latest-frame path recovers;
- USB heartbeat age, scan-event delivery, cart mutations, and checkout responsiveness.

During the same session, create a weak-network or temporary WiFi disconnect. The required result
is that WiFi video becomes offline/reconnecting while USB remains online and scan/heartbeat
authority continues. Restore the network and verify video reconnects without restarting Flask.

### Foreground/background checks

In WeChat DevTools:

1. Open the cart page and confirm `/api/state` and `/api/video/status` are active.
2. Navigate away or background the Mini Program.
3. Confirm polling timers stop and no overlapping requests accumulate.
4. Return to the cart page.
5. Confirm a fresh status request resumes, newer video sequences load, and USB status is still
   independent from WiFi video status.

### Commit only after the gate

Only after the temporary run, three cold boots, 10-minute metrics, weak-network test, reconnect
test, and foreground/background test pass may the tested complete script replace:

```text
/sdcard/main.py
```

This documentation task does not authorize an automatic device write and does not claim that
physical hardware tests passed.

## Stable 11 FPS Acceptance

1. Run `device/main.py` temporarily in CanMV IDE; do not overwrite `/sdcard/main.py` yet.
2. Confirm LCD output, YOLO recognition, WiFi IP, and TCP connection without a traceback.
3. Start Flask and confirm `/api/video/status` reports 640 x 480, target 11, and fresh increasing sequences.
4. Open WeChat Developer Tools and a real-phone preview with domain validation disabled for LAN development.
5. Run for 10 minutes. Normal measured FPS should remain primarily within 10.5-11.5, with no growing delay queue.
6. Put the Mini Program in the background and foreground repeatedly; verify only one polling loop remains active.
7. Disable and restore WiFi; verify automatic reconnect and a fresh frame replaces the reconnect placeholder.
8. Verify recognition, decrement, remove, checkout, text query, order list, and order detail while video is active.
9. Only after every check passes, back up the board script as `/sdcard/main_backup.py` and deploy the verified script as `/sdcard/main.py`.

After this profile passes, 12 FPS may be tested as a separate high-load experiment. Keep 11 FPS as
the default unless another 10-minute run proves 12 FPS equally stable on the physical board.

## Rollback

Immediately restore `/sdcard/main_backup.py` as `/sdcard/main.py` when any of the following occurs:

- black screen after reboot;
- CanMV traceback or restart loop;
- LCD or YOLO does not start;
- USB heartbeat or scan-to-cart behavior regresses;
- WiFi video blocks or destabilizes the main loop;
- measured video behavior is unstable or the 10-minute test fails.

After rollback, reboot without IDE Run, confirm the stable USB path, close CanMV IDE, and only then
restart Flask. Keep the failed candidate off `/sdcard/main.py` until its traceback and metrics are
understood.

## Troubleshooting

### Port 5000 or 8765 is occupied

```powershell
netstat -ano | findstr ":5000 :8765"
Get-CimInstance Win32_Process -Filter "ProcessId = <PID>" | Select-Object ProcessId, Name, CommandLine
```

Stop the stale Flask/demo process from its owning terminal. Close duplicate `python app.py`
sessions before restarting. If COM is busy, also close CanMV IDE, serial monitors, and terminal
programs that opened the USB port.

### PC IP changed

Run `ipconfig`, update `VIDEO_HOST` in the private `/sdcard/wifi_config.py`, and update the
Mini Program base URL to `http://<new-PC-IP>:5000`. Confirm the new address is on the same private
network and that Windows Firewall still allows Private-profile TCP `5000` and `8765`.

### Device video is offline while USB is online

Treat this as a video-path problem, not a scan/heartbeat problem:

1. Query `/api/state` and confirm the USB device and recent heartbeat are still online.
2. Query `/api/video/status` and inspect `stage`, `start_error`, `peer_host`, `peer_port`,
   `actual_fps`, `stale`, `disconnects`, `socket_errors`, and reconnect state.
3. Confirm the private `/sdcard/wifi_config.py` has the current PC LAN IPv4 and `VIDEO_PORT = 8765`.
4. Confirm the Windows Private firewall rules and same-network placement.
5. Confirm Flask is the current process and the receiver is listening on `8765`.
6. Leave the cart running on USB fallback while WiFi reconnects.

Do not disable USB authority, change scan transport, or overwrite `/sdcard/main.py` to repair a
video-only outage.

## Hardware Boundary

Automated tests can validate protocol framing, Flask APIs, Mini Program source, and host-side
error isolation. They cannot prove K230 boot, LCD output, YOLO inference, real WiFi throughput,
actual `10/11/12/15 FPS`, weak-network recovery, or physical USB behavior. Those remain pending until
the target device completes this runbook.
