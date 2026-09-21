# WeChat Mini Program And K230 WiFi Video Setup

This guide describes the current demo architecture. USB and WiFi are separate paths:

- USB serial remains authoritative for heartbeat, scan events, cart updates, and the low-rate JPEG
  fallback.
- K230 WiFi is video-only. The K230 connects to the Windows host by framed TCP on port `8765`.
- Flask and SQLite remain the only business backend. Flask listens on `0.0.0.0:5000`.
- A WiFi video failure must not change the USB device state to offline.

The repository does not contain real WiFi credentials. Keep the private device file at
`/sdcard/wifi_config.py` and use placeholders in all shared material:

```python
WIFI_SSID = "your-ssid"
WIFI_PASSWORD = "your-password"
VIDEO_HOST = "<PC-private-LAN-IPv4>"
VIDEO_PORT = 8765
```

`VIDEO_HOST` is the Windows PC's private LAN IPv4 address, not the K230 address and not
`127.0.0.1`.

## 1. Install And Start The Windows Host

From PowerShell:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The requirements file installs Flask, pyserial, pytest, and Pillow. Pillow is required by the
Windows TCP video receiver to decode and validate incoming JPEG frames.

Find the actual USB COM port:

```powershell
[System.IO.Ports.SerialPort]::GetPortNames() | Sort-Object
```

Start the production host with the actual port:

```powershell
cd "C:\Users\Administrator\Documents\Codex\2026-07-21\j-k"
.\.venv\Scripts\Activate.ps1
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUDRATE = "115200"
python app.py
```

The process starts Flask on `0.0.0.0:5000` and the WiFi video receiver on `0.0.0.0:8765`.
On the PC, verify the backend with `http://127.0.0.1:5000/api/state`. For another device, use
the PC's private LAN IPv4.

## 2. Allow Private-Network Traffic

In Windows Defender Firewall, allow Python on the **Private** network profile. The demo needs
inbound TCP `5000` for Flask and TCP `8765` for the K230 video socket. If explicit rules are
needed, run these in an elevated PowerShell:

```powershell
New-NetFirewallRule -DisplayName "Smart Cart Flask 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Private
New-NetFirewallRule -DisplayName "Smart Cart K230 WiFi Video 8765" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private
```

Do not open the rules on the Public profile for this local demo. Keep the PC, K230, and DevTools
client on the same private network.

## 3. Import And Configure WeChat DevTools

1. Open WeChat DevTools and import the `wxapp` directory.
2. For this local demo, open **Details > Local Settings** and disable validation of the legal
   request domain, web-view business domain, TLS version, and HTTPS certificate.
3. In the Mini Program Settings page, save this base URL:

```text
http://<PC-IP>:5000
```

`<PC-IP>` must be the Windows private LAN IPv4 address from `ipconfig`. Never use
`http://127.0.0.1:5000` in the Mini Program because that address points to the DevTools or phone
client itself.
4. Use **Test** in the Settings page. Then check that USB status and WiFi video status are shown
separately.

Disabling domain/TLS checks and using local HTTP are demo-only settings. A production Mini Program
requires an approved HTTPS request domain and certificate.

## 4. Current Video API

The Mini Program uses the following Flask endpoints:

| Method | Endpoint | Meaning |
| --- | --- | --- |
| `GET` | `/api/video/status` | Current `enabled` switch, TCP receiver stage, stale state, sequence, target FPS, measured FPS, and counters |
| `GET` | `/api/video/latest` | Latest validated JPEG; use `?sequence=<last-sequence>` to avoid reloading the same frame |
| `GET` | `/api/video/stream` | Multipart stream of newer frames for browser/diagnostic clients |
| `POST` | `/api/video/control` | `START`, `STOP`, or `TARGET_FPS` control for the active K230 video socket |

`TARGET_FPS` accepts `10`, `11`, `12`, `15`, or `20`. The device starts at an active `10 FPS` with a
default target of `11 FPS`, then promotes or demotes based on delivery pressure. `12 FPS` is a
high-load option; `15 FPS` and `20 FPS` are compatibility/test targets. The Mini Program serializes
image decoding and paces requests from the selected target while displaying measured FPS from
`/api/video/status`.

The cart page falls back to the USB preview path when WiFi video is offline, stale, reconnecting,
or unavailable. USB device status from `/api/state` remains independent from video status.

SQLite stores order timestamps in UTC. The Flask order APIs convert both existing and future order
timestamps to China Standard Time (UTC+8), so Mini Program order lists and details use the same
`YYYY-MM-DD HH:MM:SS` display value.

## 5. Text Query And Speech Compatibility

The normal Mini Program demo uses the text query field, not a microphone. The recording buttons are
hidden, and typed requests are sent to `POST /api/voice/command`; Flask handles them with the local
intent parser. This path does not call a paid provider and does not require any speech API key.

The existing speech compatibility endpoints remain available for explicitly configured clients.
The Mini Program keeps their implementation dormant so the feature can be restored without changing
the cart contract. Flask calls Baidu ASR when the four optional environment variables are configured:

```powershell
$env:BAIDU_ASR_API_KEY = "your-asr-api-key"
$env:BAIDU_ASR_SECRET_KEY = "your-asr-secret-key"
$env:BAIDU_TTS_API_KEY = "your-tts-api-key"
$env:BAIDU_TTS_SECRET_KEY = "your-tts-secret-key"
python app.py
```

Never put these values in `wxapp/`, `/sdcard/main.py`, or a committed document. Without the keys,
text commands through `POST /api/voice/command` remain available; explicitly invoked microphone
transcription reports `VOICE_NOT_CONFIGURED`. The retained `GET /api/voice/speak?text=...` endpoint
can provide audio to a configured compatibility client, but the normal text-query path never calls it.

The upload is capped at 2 MiB and is not written to disk. The server returns `INVALID_AUDIO`,
`VOICE_NOT_CONFIGURED`, or `VOICE_PROVIDER_ERROR` so the client can show the correct recovery
action instead of changing device or video status.

## 6. Frame Rate And Display Expectations

Moving from the browser dashboard to the Mini Program does not change K230 camera capture, YOLO
inference, JPEG encoding, or the TCP sender. The authoritative device-side value is
`/api/video/status.actual_fps`. The Mini Program uses serialized short requests to
`/api/video/latest`, only requests a newer sequence, and pauses both state and video polling in
`onHide`/`onUnload`; it never uses `setInterval` or an MJPEG long connection.

There are therefore two measurements:

- **Source FPS:** frames accepted by Flask from K230, shown as `actual_fps`.
- **Client display FPS:** frames actually decoded and painted by DevTools or a phone, affected by
  JPEG size, WiFi quality, request latency, and the client device.

The Mini Program must not be claimed to display the exact source FPS until a real acceptance run
records both values. A source result such as 9.7 FPS should remain 9.7 FPS after migration; a lower
client display result indicates client/network rendering pressure and does not mean the K230 sender
was slowed. Check `sequence`, `stale`, `crc_errors`, `jpeg_content_errors`, and reconnect counters
alongside both FPS values.

## 7. Safe Device Deployment Gate

Keep the known-good file on the device:

```text
/sdcard/main_backup.py
```

Before replacing `/sdcard/main.py`:

1. Run the candidate `device/main.py` temporarily from CanMV IDE.
2. Verify camera capture, LCD output, YOLO inference, USB heartbeat, scan-to-cart behavior, WiFi
   association, and the TCP video receiver.
3. Stop the temporary run, reboot without clicking IDE Run, and confirm the same behavior from the
   device startup path.
4. Close CanMV IDE, serial monitors, and other COM clients before starting Flask.
5. Perform three cold boots with no black screen, traceback, restart loop, or recognition regression.
6. Run for at least 10 minutes and record measured FPS, frame latency, sequence gaps, CRC/JPEG
   errors, reconnects, and weak-network behavior.
7. In DevTools, hide the Mini Program and bring it back to the foreground. Confirm state/video
   polling stops in the background and resumes in the foreground without overlapping requests.
8. Only after every check passes, copy the tested complete script to `/sdcard/main.py`.

If the screen is black, a traceback appears, the board restarts, LCD/YOLO/USB regresses, or video
is unstable, stop and restore `/sdcard/main_backup.py`. No hardware success claim is valid until
the physical checks above are complete.

## 6. Troubleshooting

### Flask or video port is occupied

Check both ports:

```powershell
netstat -ano | findstr ":5000 :8765"
```

Use the displayed PID to identify the process:

```powershell
Get-CimInstance Win32_Process -Filter "ProcessId = <PID>" | Select-Object ProcessId, Name, CommandLine
```

Stop the stale Flask process or old demo session from its own terminal, then start the current
project once. Do not run a second `python app.py` while the first process owns either port.

### The PC IP changed

Run `ipconfig` again and find the current private LAN IPv4. Update `VIDEO_HOST` in the private
`/sdcard/wifi_config.py`, restart the K230 or allow its reconnect loop to retry, and update the
Mini Program base URL to `http://<new-PC-IP>:5000`. Do not commit the private configuration.

### Video is offline but USB is online

This is an expected independent state during a WiFi outage. Check:

1. `/api/state` still reports the USB device connected and heartbeat recent.
2. `/api/video/status` for `stage`, `start_error`, `peer_host`, `actual_fps`, and reconnect/error
   counters.
3. `VIDEO_HOST` is the PC's current private LAN IPv4 and `VIDEO_PORT` is `8765`.
4. Windows Firewall allows Python/TCP `8765` on the Private profile.
5. The K230 and PC are on the same network.
6. The USB fallback preview remains available through the cart page.

Do not replace `/sdcard/main.py` or change scan/heartbeat transport to fix a video-only outage.
