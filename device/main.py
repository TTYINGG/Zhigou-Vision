from libs.PipeLine import PipeLine
from libs.AIBase import AIBase
from libs.AI2D import Ai2d
from libs.Utils import *
import os,sys,ujson,gc,math,time,struct
import ubinascii
from media.display import *
from media.media import *
from media.sensor import *
import nncase_runtime as nn
import ulab.numpy as np
import image
import aidemo


SHOPPING_LABELS = {
    "apple", "banana", "orange", "bottle", "cup",
    "sandwich", "pizza", "donut", "cake", "wine glass", "bowl",
    "broccoli", "carrot", "hot dog", "toothbrush", "book", "cell phone",
    "laptop", "mouse", "keyboard", "remote", "backpack", "handbag",
    "umbrella", "suitcase", "fork", "knife", "spoon", "scissors", "clock",
    "sports ball", "teddy bear"
}

CAMERA_PREVIEW_SIZE = (640, 480)
CAMERA_JPEG_QUALITY = 60
CAMERA_FRAME_INTERVAL_MS = 1000
HEARTBEAT_INTERVAL_MS = 2000
CAMERA_MAX_BYTES = 128 * 1024
CAMERA_TRANSPORT = "json-base64"
CART_MESSAGE_MODE = "scan-event"
GC_INTERVAL_LOOPS = 8
# The measured YOLO cost is about 20 ms on the current K230 setup. Keep
# recognition responsive without coupling it to the WiFi preview cadence.
INFERENCE_INTERVAL_MS = 100
# At a 100 ms inference cadence, six matching results provide about 0.6 s
# of confirmation while keeping the on-screen detection refresh responsive.
STABLE_FRAMES = 6
WIFI_CONFIG_PATH = "/sdcard/wifi_config.py"
WIFI_CONNECT_TIMEOUT_S = 10
WIFI_RETRY_INTERVAL_MS = 15000
VIDEO_PORT_DEFAULT = 8765
VIDEO_PROTOCOL_VERSION = 1
TYPE_JPEG = 1
TYPE_HEARTBEAT = 2
TYPE_CONTROL = 3
TYPE_CONTROL_ACK = 4
VIDEO_RUNTIME_FPS_LEVELS = (8, 10, 11, 12, 15, 20)
VIDEO_TARGET_FPS_VALUES = (10, 11, 12, 15, 20)
VIDEO_DEFAULT_TARGET_FPS = 11
VIDEO_CONTROL_COMMANDS = ("START", "STOP", "TARGET_FPS")
VIDEO_LENGTH_FORMAT = "!I"
VIDEO_RECORD_HEADER_FORMAT = "!BBIHHI"
VIDEO_LENGTH_BYTES = struct.calcsize(VIDEO_LENGTH_FORMAT)
VIDEO_HEADER_BYTES = struct.calcsize(VIDEO_RECORD_HEADER_FORMAT)
VIDEO_MAX_BODY_LENGTH = VIDEO_HEADER_BYTES + CAMERA_MAX_BYTES
VIDEO_CONNECT_TIMEOUT_MS = 3000
VIDEO_CONNECT_SETTLE_MS = 200
VIDEO_SOCKET_TIMEOUT_MS = 50
VIDEO_CONTROL_TIMEOUT_MS = 1
VIDEO_SEND_CHUNK_BYTES = 32768
VIDEO_RECV_CHUNK_BYTES = 4096
VIDEO_RECONNECT_BASE_MS = 500
VIDEO_RECONNECT_MAX_MS = 4000
VIDEO_PROMOTE_WINDOW = 4
VIDEO_HEARTBEAT_INTERVAL_MS = 2000
VIDEO_ENCODE_PRESSURE_MARGIN_MS = 0
UINT32_MASK = 0xFFFFFFFF
CRC32_TABLE = None


def frame_checksum(data):
    return sum(data) & 0xFFFFFFFF


def build_camera_header(jpeg_bytes):
    return "SCIMG/1 {} {:08x}\n".format(
        len(jpeg_bytes), frame_checksum(jpeg_bytes)
    ).encode("ascii")


def base64_ascii(data):
    encoded = ubinascii.b2a_base64(data)
    if isinstance(encoded, str):
        return encoded.strip()
    return bytes(encoded).strip().decode("ascii")


def build_camera_frame_message(jpeg_bytes):
    return ujson.dumps(
        {
            "type": "camera_frame",
            "encoding": "jpeg-base64",
            "byte_length": len(jpeg_bytes),
            "checksum": frame_checksum(jpeg_bytes),
            "width": CAMERA_PREVIEW_SIZE[0],
            "height": CAMERA_PREVIEW_SIZE[1],
            "image": base64_ascii(jpeg_bytes),
        }
    )


def extract_jpeg_bytes(compressed_image):
    to_bytes = getattr(compressed_image, "to_bytes", None)
    if callable(to_bytes):
        return bytes(to_bytes())
    bytearray_method = getattr(compressed_image, "bytearray", None)
    if callable(bytearray_method):
        return bytes(bytearray_method())
    return bytes(compressed_image)


def flush_standard_output():
    standard_output = getattr(sys, "stdout", None)
    flush = getattr(standard_output, "flush", None)
    if callable(flush):
        flush()


def gc_collect_due(loop_count):
    return int(loop_count) % GC_INTERVAL_LOOPS == 0


def wifi_credentials_pair(credentials):
    if credentials is None:
        return None
    if isinstance(credentials, tuple) and len(credentials) >= 2:
        return credentials[0], credentials[1]
    if isinstance(credentials, dict):
        ssid = credentials.get("ssid")
        password = credentials.get("password")
        if isinstance(ssid, str) and ssid and isinstance(password, str):
            return ssid, password
    return None


def video_endpoint(credentials):
    if not isinstance(credentials, dict):
        return None
    host = credentials.get("video_host")
    port = credentials.get("video_port")
    if not isinstance(host, str) or not host:
        return None
    try:
        port = int(port)
    except (TypeError, ValueError):
        return None
    if 1 <= port <= 65535:
        return host, port
    return None


def load_wifi_credentials(path=WIFI_CONFIG_PATH):
    namespace = {}
    try:
        with open(path, "r") as config_file:
            exec(config_file.read(), namespace)
    except Exception:
        return None

    ssid = namespace.get("WIFI_SSID")
    password = namespace.get("WIFI_PASSWORD")
    if not isinstance(ssid, str) or not ssid:
        return None
    if not isinstance(password, str):
        return None
    config = {
        "ssid": ssid,
        "password": password,
        "video_host": None,
        "video_port": None,
    }
    video_host = namespace.get("VIDEO_HOST")
    video_port = namespace.get("VIDEO_PORT")
    if isinstance(video_host, str) and video_host:
        config["video_host"] = video_host
    try:
        video_port = int(video_port)
    except (TypeError, ValueError):
        video_port = None
    if video_port is not None and 1 <= video_port <= 65535:
        config["video_port"] = video_port
    return config


def connect_wifi(credentials, network_module=None, time_module=None, timeout_s=WIFI_CONNECT_TIMEOUT_S):
    credentials_pair = wifi_credentials_pair(credentials)
    if credentials_pair is None:
        return {"connected": False, "ifconfig": None, "status": None, "error": "missing_config"}

    try:
        if time_module is None:
            time_module = time
        if network_module is None:
            import network as network_module
        wlan = network_module.WLAN(network_module.STA_IF)
        active = getattr(wlan, "active", None)
        if callable(active):
            active(True)
        wlan.connect(credentials_pair[0], credentials_pair[1])

        start_time = time_module.time()
        while not wlan.isconnected():
            if time_module.time() - start_time > timeout_s:
                status = wlan.status() if hasattr(wlan, "status") else None
                return {"connected": False, "ifconfig": None, "status": status, "error": "timeout"}
            time_module.sleep(1)

        status = wlan.status() if hasattr(wlan, "status") else None
        return {
            "connected": True,
            "ifconfig": wlan.ifconfig(),
            "status": status,
            "error": None,
        }
    except Exception as exc:
        return {"connected": False, "ifconfig": None, "status": None, "error": str(exc)}


class WifiConnectionManager:
    def __init__(
        self,
        credentials,
        network_module=None,
        time_module=None,
        connect_timeout_ms=WIFI_CONNECT_TIMEOUT_S * 1000,
        retry_interval_ms=WIFI_RETRY_INTERVAL_MS,
    ):
        self.credentials = credentials
        self.network_module = network_module
        self.time = time_module or time
        self.connect_timeout_ms = connect_timeout_ms
        self.retry_interval_ms = retry_interval_ms
        self.wlan = None
        self.connecting = False
        self.connect_started_ms = None
        self.next_retry_ms = self.time.ticks_ms()
        self.status = {
            "connected": False,
            "ifconfig": None,
            "status": None,
            "error": "missing_config" if credentials is None else "not_started",
        }

    def _wlan_status(self):
        try:
            return self.wlan.status()
        except Exception:
            return None

    def _connected_status(self):
        return {
            "connected": True,
            "ifconfig": self.wlan.ifconfig(),
            "status": self._wlan_status(),
            "error": None,
        }

    def _schedule_retry(self, now_ms, error):
        self.connecting = False
        self.next_retry_ms = self.time.ticks_add(now_ms, self.retry_interval_ms)
        self.status = {
            "connected": False,
            "ifconfig": None,
            "status": self._wlan_status(),
            "error": error,
        }
        return self.status

    def _start_attempt(self, now_ms):
        credentials_pair = wifi_credentials_pair(self.credentials)
        if credentials_pair is None:
            self.status = {
                "connected": False,
                "ifconfig": None,
                "status": None,
                "error": "missing_config",
            }
            return self.status
        try:
            self.wlan.connect(credentials_pair[0], credentials_pair[1])
            self.connecting = True
            self.connect_started_ms = now_ms
            self.status = {
                "connected": False,
                "ifconfig": None,
                "status": self._wlan_status(),
                "error": "connecting",
            }
            return self.status
        except Exception as exc:
            return self._schedule_retry(now_ms, str(exc))

    def start(self):
        if self.credentials is None:
            return self.status
        try:
            if self.network_module is None:
                import network
                self.network_module = network
            self.wlan = self.network_module.WLAN(self.network_module.STA_IF)
            active = getattr(self.wlan, "active", None)
            if callable(active):
                active(True)
            if self.wlan.isconnected():
                self.status = self._connected_status()
                return self.status
            return self._start_attempt(self.time.ticks_ms())
        except Exception as exc:
            return self._schedule_retry(self.time.ticks_ms(), str(exc))

    def poll(self):
        if self.credentials is None:
            return self.status
        if self.wlan is None:
            return self.start()

        now_ms = self.time.ticks_ms()
        try:
            if self.wlan.isconnected():
                self.connecting = False
                self.status = self._connected_status()
                return self.status

            if self.connecting:
                elapsed_ms = self.time.ticks_diff(now_ms, self.connect_started_ms)
                if elapsed_ms <= self.connect_timeout_ms:
                    return self.status
                return self._schedule_retry(now_ms, "timeout")

            if self.time.ticks_diff(now_ms, self.next_retry_ms) >= 0:
                return self._start_attempt(now_ms)
            return self.status
        except Exception as exc:
            return self._schedule_retry(now_ms, str(exc))


def emit_wifi_status(status):
    print(
        ujson.dumps(
            {
                "type": "wifi_status",
                "connected": status["connected"],
                "ifconfig": status["ifconfig"],
                "status": status["status"],
                "error": status["error"],
            }
        )
    )
    flush_standard_output()


def setup_wifi_once():
    status = connect_wifi(load_wifi_credentials())
    emit_wifi_status(status)
    return status


def loads_json(payload):
    loads = getattr(ujson, "loads", None)
    if callable(loads):
        return loads(payload)
    return __import__("json").loads(payload)


def struct_pack(format_string, *values):
    return struct.pack(format_string, *values)


def struct_unpack_from(format_string, buffer, offset=0):
    unpack_from = getattr(struct, "unpack_from", None)
    if callable(unpack_from):
        return unpack_from(format_string, buffer, offset)
    size = struct.calcsize(format_string)
    return struct.unpack(format_string, bytes(buffer[offset:offset + size]))


def crc32_bytes(data, ubinascii_module=None):
    if ubinascii_module is None:
        ubinascii_module = ubinascii
    crc32 = getattr(ubinascii_module, "crc32", None)
    if callable(crc32):
        return crc32(bytes(data)) & UINT32_MASK
    return crc32_bytes_fallback(data)


def crc32_bytes_fallback(data):
    global CRC32_TABLE
    table = CRC32_TABLE
    if table is None:
        generated = []
        for value in range(256):
            crc = value
            for _ in range(8):
                if crc & 1:
                    crc = 0xEDB88320 ^ (crc >> 1)
                else:
                    crc >>= 1
            generated.append(crc & UINT32_MASK)
        table = tuple(generated)
        CRC32_TABLE = table

    crc = UINT32_MASK
    for value in bytes(data):
        crc = table[(crc ^ value) & 0xFF] ^ (crc >> 8)
    return crc ^ UINT32_MASK


def pack_video_record(record_type, sequence, width, height, payload):
    payload = bytes(payload)
    body_length = VIDEO_HEADER_BYTES + len(payload)
    header = struct_pack(
        VIDEO_RECORD_HEADER_FORMAT,
        int(record_type),
        VIDEO_PROTOCOL_VERSION,
        int(sequence) & UINT32_MASK,
        int(width),
        int(height),
        crc32_bytes(payload),
    )
    return struct_pack(VIDEO_LENGTH_FORMAT, body_length) + header + payload


def parse_video_records(buffer, max_records=2):
    records = []
    while len(buffer) >= VIDEO_LENGTH_BYTES and len(records) < max_records:
        body_length = struct_unpack_from(VIDEO_LENGTH_FORMAT, buffer)[0]
        if body_length < VIDEO_HEADER_BYTES or body_length > VIDEO_MAX_BODY_LENGTH:
            raise ValueError("invalid_record_length")

        record_length = VIDEO_LENGTH_BYTES + body_length
        if len(buffer) < record_length:
            break

        body = bytes(buffer[VIDEO_LENGTH_BYTES:record_length])
        del buffer[:record_length]
        record_type, version, sequence, width, height, payload_crc32 = (
            struct_unpack_from(VIDEO_RECORD_HEADER_FORMAT, body)
        )
        payload = body[VIDEO_HEADER_BYTES:]
        if version != VIDEO_PROTOCOL_VERSION:
            raise ValueError("invalid_protocol_version")
        if record_type not in (TYPE_HEARTBEAT, TYPE_JPEG, TYPE_CONTROL, TYPE_CONTROL_ACK):
            raise ValueError("invalid_record_type")
        if crc32_bytes(payload) != payload_crc32:
            raise ValueError("invalid_record_crc32")
        records.append(
            {
                "record_type": record_type,
                "sequence": sequence,
                "width": width,
                "height": height,
                "payload": payload,
            }
        )
    return records


def next_fps_level(current_fps, direction, ceiling=20):
    allowed = [
        level
        for level in VIDEO_RUNTIME_FPS_LEVELS
        if level <= max(10, int(ceiling))
    ]
    if not allowed:
        return 8
    if current_fps not in allowed:
        current_fps = min(allowed, key=lambda level: abs(level - current_fps))
    index = allowed.index(current_fps)
    if direction > 0:
        index = min(index + 1, len(allowed) - 1)
    elif direction < 0:
        index = max(index - 1, 0)
    return allowed[index]


def emit_wifi_video_log(payload):
    print(ujson.dumps(payload))
    flush_standard_output()


def safe_video_sender_poll(video_sender, wifi_connected):
    try:
        return video_sender.poll(wifi_connected=wifi_connected)
    except Exception as exc:
        video_sender.log(
            {
                "type": "wifi_video_status",
                "stage": "poll_error",
                "error": str(exc),
            }
        )
        close_socket = getattr(video_sender, "close_socket", None)
        if callable(close_socket):
            close_socket()
        return video_sender.status()


def open_video_socket(host, port, timeout_ms):
    socket_module = None
    try:
        socket_module = __import__("usocket")
    except ImportError:
        socket_module = __import__("socket")

    sock = socket_module.socket()
    settimeout = getattr(sock, "settimeout", None)
    if callable(settimeout):
        settimeout(float(VIDEO_CONNECT_TIMEOUT_MS) / 1000.0)
    connect = getattr(sock, "connect", None)
    if callable(connect):
        connect((host, int(port)))
    if callable(settimeout):
        settimeout(float(timeout_ms) / 1000.0)
    return sock


def socket_send(sock, data):
    write = getattr(sock, "write", None)
    if callable(write):
        return write(data)
    send = getattr(sock, "send", None)
    if callable(send):
        return send(data)
    raise OSError("video socket cannot send")


def socket_recv(sock, size):
    recv = getattr(sock, "recv", None)
    if callable(recv):
        return recv(size)
    read = getattr(sock, "read", None)
    if callable(read):
        return read(size)
    raise OSError("video socket cannot receive")


def socket_error_tokens(exc):
    tokens = []
    args = getattr(exc, "args", ())
    if isinstance(args, tuple):
        tokens.extend(args)
    elif args is not None:
        tokens.append(args)
    text = str(exc)
    if text:
        tokens.append(text)
    return tokens


def is_socket_control_idle_error(exc):
    # EAGAIN/EWOULDBLOCK and timeout mean that no control record is ready.
    # ENOTCONN is a transport failure and must trigger socket recovery.
    numeric_codes = {11, 110}
    string_markers = (
        "timed out",
        "timeout",
        "eagain",
        "ewouldblock",
        "would block",
    )
    for token in socket_error_tokens(exc):
        if isinstance(token, int) and token in numeric_codes:
            return True
        if isinstance(token, str):
            lowered = token.lower()
            for marker in string_markers:
                if marker in lowered:
                    return True
    return False


class WifiVideoSender:
    def __init__(
        self,
        credentials,
        socket_factory=None,
        time_module=None,
        usb_logger=None,
        allow_fps20=True,
        socket_timeout_ms=VIDEO_SOCKET_TIMEOUT_MS,
        reconnect_base_ms=VIDEO_RECONNECT_BASE_MS,
        reconnect_max_ms=VIDEO_RECONNECT_MAX_MS,
        max_send_bytes=VIDEO_SEND_CHUNK_BYTES,
        auto_start=False,
    ):
        self.credentials = credentials if isinstance(credentials, dict) else None
        self.time = time_module or time
        self.socket_factory = socket_factory or open_video_socket
        self.usb_logger = usb_logger or emit_wifi_video_log
        self.allow_fps20 = bool(allow_fps20)
        self.socket_timeout_ms = int(socket_timeout_ms)
        self.reconnect_base_ms = int(reconnect_base_ms)
        self.reconnect_max_ms = int(reconnect_max_ms)
        self.max_send_bytes = int(max_send_bytes)
        self.endpoint = video_endpoint(self.credentials)
        self.network_enabled = self.endpoint is not None
        self.socket = None
        self.stage = "disabled" if not self.network_enabled else "disconnected"
        self.streaming = bool(auto_start)
        self.target_fps = VIDEO_DEFAULT_TARGET_FPS
        self.active_fps = 10
        self.sequence = 0
        self.pending_frame = None
        self.pending_control_ack = None
        self.outbound_record = None
        self.outbound_record_type = None
        self.outbound_frame_started_ms = None
        self.send_offset = 0
        self.reconnect_delay_ms = self.reconnect_base_ms
        self.reconnect_at_ms = self.time.ticks_ms()
        self.socket_ready_ms = self.reconnect_at_ms
        self.first_write_pending = False
        self.last_heartbeat_ms = self.time.ticks_ms()
        self.next_frame_ms = self.time.ticks_ms()
        self.control_buffer = bytearray()
        self.healthy_frames = 0
        self.replaced_frames = 0
        self.dropped_frames = 0
        self.sent_frames = 0
        self.consecutive_failures = 0
        self.last_pressure_reason = None

    def status(self):
        return {
            "enabled": self.network_enabled,
            "network_enabled": self.network_enabled,
            "stage": self.stage,
            "streaming": self.streaming,
            "target_fps": self.target_fps,
            "active_fps": self.active_fps,
            "reconnect_at_ms": self.reconnect_at_ms,
            "reconnect_delay_ms": self.reconnect_delay_ms,
            "pending_frame_bytes": len(self.pending_frame["payload"]) if self.pending_frame else 0,
            "replaced_frames": self.replaced_frames,
            "dropped_frames": self.dropped_frames,
            "sent_frames": self.sent_frames,
            "consecutive_failures": self.consecutive_failures,
            "serial_fallback_due": self.serial_fallback_due(),
        }

    def serial_fallback_due(self):
        return not (
            self.network_enabled
            and self.socket is not None
            and self.streaming
        )

    def frame_due(self, now_ms=None):
        if now_ms is None:
            now_ms = self.time.ticks_ms()
        return (
            self.network_enabled
            and self.socket is not None
            and self.streaming
            and self.time.ticks_diff(now_ms, self.next_frame_ms) >= 0
        )

    def submit_frame(
        self,
        jpeg_bytes,
        encode_ms,
        width=None,
        height=None,
        frame_started_ms=None,
    ):
        if not self.network_enabled or not self.streaming:
            return False
        payload = bytes(jpeg_bytes)
        if len(payload) < 4 or len(payload) > CAMERA_MAX_BYTES:
            return False
        if width is None:
            width = CAMERA_PREVIEW_SIZE[0]
        if height is None:
            height = CAMERA_PREVIEW_SIZE[1]
        if frame_started_ms is None:
            frame_started_ms = self.time.ticks_ms()
        if self.pending_frame is not None:
            self.replaced_frames += 1
            self.apply_pressure("frame_replaced")
        if encode_ms > self.frame_interval_ms() + VIDEO_ENCODE_PRESSURE_MARGIN_MS:
            self.apply_pressure("encode_pressure")
        self.pending_frame = {
            "payload": payload,
            "width": int(width),
            "height": int(height),
            "encode_ms": int(encode_ms),
            "frame_started_ms": int(frame_started_ms),
        }
        return True

    def poll(self, wifi_connected=True):
        now_ms = self.time.ticks_ms()
        connected_now = False
        if not self.network_enabled:
            self.stage = "disabled"
            return self.status()
        if not wifi_connected:
            self.close_socket()
            self.stage = "backoff"
            self.reconnect_at_ms = self.time.ticks_add(now_ms, self.reconnect_delay_ms)
            return self.status()
        if self.socket is None:
            if self.time.ticks_diff(now_ms, self.reconnect_at_ms) < 0:
                self.stage = "backoff"
                return self.status()
            self.connect(now_ms)
            connected_now = self.socket is not None
        if self.socket is None:
            return self.status()

        if self.time.ticks_diff(now_ms, self.socket_ready_ms) < 0:
            return self.status()

        if self.first_write_pending:
            self.first_write_pending = False
            try:
                self.flush_outbound(now_ms)
            except Exception as exc:
                self.schedule_reconnect(now_ms, str(exc), drop_frame=True)
            return self.status()

        if connected_now:
            try:
                self.flush_outbound(now_ms)
            except Exception as exc:
                self.schedule_reconnect(now_ms, str(exc), drop_frame=True)
            return self.status()

        try:
            self.receive_controls()
        except OSError as exc:
            if is_socket_control_idle_error(exc):
                pass
            else:
                self.schedule_reconnect(now_ms, str(exc), drop_frame=False)
                return self.status()
        except Exception as exc:
            self.record_control_error("poll", exc)

        try:
            self.flush_outbound(now_ms)
        except OSError as exc:
            self.schedule_reconnect(now_ms, str(exc), drop_frame=True)
        except Exception as exc:
            self.schedule_reconnect(now_ms, str(exc), drop_frame=True)
        return self.status()

    def connect(self, now_ms):
        try:
            self.socket = self.socket_factory(
                self.endpoint[0],
                self.endpoint[1],
                self.socket_timeout_ms,
            )
            settimeout = getattr(self.socket, "settimeout", None)
            if callable(settimeout):
                settimeout(float(self.socket_timeout_ms) / 1000.0)
            self.stage = "connected"
            self.reconnect_delay_ms = self.reconnect_base_ms
            self.socket_ready_ms = self.time.ticks_add(
                now_ms, VIDEO_CONNECT_SETTLE_MS
            )
            self.first_write_pending = True
            self.last_heartbeat_ms = self.time.ticks_add(
                now_ms, -VIDEO_HEARTBEAT_INTERVAL_MS
            )
            self.log({"type": "wifi_video_status", "stage": self.stage})
        except Exception as exc:
            self.socket = None
            self.schedule_reconnect(now_ms, str(exc))

    def receive_controls(self):
        settimeout = getattr(self.socket, "settimeout", None)
        restore_timeout = callable(settimeout)
        if restore_timeout:
            settimeout(float(VIDEO_CONTROL_TIMEOUT_MS) / 1000.0)
        try:
            try:
                chunk = socket_recv(self.socket, VIDEO_RECV_CHUNK_BYTES)
            except BlockingIOError:
                return
            except OSError as exc:
                if is_socket_control_idle_error(exc):
                    return
                raise
            # K230 may report a receive timeout as None or b"". Heartbeat writes
            # remain authoritative for detecting a genuinely closed peer.
            if not chunk:
                return
            self.control_buffer.extend(chunk)
            try:
                records = parse_video_records(self.control_buffer)
            except ValueError as exc:
                self.record_control_error("parse", exc)
                self.control_buffer = bytearray()
                return
            for record in records:
                if record["record_type"] != TYPE_CONTROL:
                    continue
                try:
                    self.handle_control_record(record)
                except Exception as exc:
                    self.record_control_error("json", exc)
                    self.control_buffer = bytearray()
        finally:
            if restore_timeout:
                settimeout(float(self.socket_timeout_ms) / 1000.0)

    def handle_control_record(self, record):
        payload = loads_json(record["payload"].decode("utf-8"))
        command = payload.get("command")
        accepted = command in VIDEO_CONTROL_COMMANDS
        response = {
            "accepted": bool(accepted),
            "command": command,
            "command_sequence": record["sequence"],
        }
        if accepted and command == "START":
            self.streaming = True
            self.next_frame_ms = self.time.ticks_ms()
        elif accepted and command == "STOP":
            self.streaming = False
        elif accepted and command == "TARGET_FPS":
            value = payload.get("value")
            if value not in VIDEO_TARGET_FPS_VALUES:
                accepted = False
                response["accepted"] = False
                response["reason"] = "invalid_target_fps"
            else:
                self.target_fps = value
                if self.active_fps > self.fps_ceiling():
                    self.active_fps = self.fps_ceiling()
                response["target_fps"] = value
        if not accepted and "reason" not in response:
            response["reason"] = "unsupported_command"
        self.pending_control_ack = {
            "sequence": record["sequence"],
            "payload": response,
        }
        control_log = {"type": "wifi_video_control"}
        control_log.update(response)
        self.log(control_log)

    def flush_outbound(self, now_ms):
        if self.outbound_record is None:
            self.prepare_outbound_record(now_ms)
        if self.outbound_record is None:
            return
        remaining = self.outbound_record[self.send_offset:]
        chunk = remaining[:self.max_send_bytes]
        written = socket_send(self.socket, chunk)
        if written is None:
            written = len(chunk)
        if written <= 0:
            raise OSError("video socket wrote zero bytes")
        self.send_offset += written
        if self.send_offset < len(self.outbound_record):
            return

        completed_type = self.outbound_record_type
        self.outbound_record = None
        self.outbound_record_type = None
        frame_started_ms = self.outbound_frame_started_ms
        self.outbound_frame_started_ms = None
        self.send_offset = 0

        if completed_type == TYPE_JPEG:
            self.sent_frames += 1
            self.healthy_frames += 1
            self.consecutive_failures = 0
            if self.healthy_frames >= VIDEO_PROMOTE_WINDOW:
                next_level = next_fps_level(self.active_fps, 1, self.fps_ceiling())
                if next_level != self.active_fps:
                    self.active_fps = next_level
                self.healthy_frames = 0
            schedule_base_ms = (
                frame_started_ms if frame_started_ms is not None else now_ms
            )
            next_frame_ms = self.time.ticks_add(
                schedule_base_ms, self.frame_interval_ms()
            )
            if self.time.ticks_diff(now_ms, next_frame_ms) >= self.frame_interval_ms():
                next_frame_ms = self.time.ticks_add(
                    now_ms, self.frame_interval_ms()
                )
            self.next_frame_ms = next_frame_ms
        else:
            self.consecutive_failures = 0

    def prepare_outbound_record(self, now_ms):
        if self.pending_control_ack is not None:
            payload = ujson.dumps(self.pending_control_ack["payload"]).encode("utf-8")
            self.outbound_record = pack_video_record(
                TYPE_CONTROL_ACK,
                self.next_sequence(),
                0,
                0,
                payload,
            )
            self.outbound_record_type = TYPE_CONTROL_ACK
            self.pending_control_ack = None
            self.send_offset = 0
            return
        if self.time.ticks_diff(now_ms, self.last_heartbeat_ms) >= VIDEO_HEARTBEAT_INTERVAL_MS:
            self.last_heartbeat_ms = now_ms
            self.outbound_record = pack_video_record(
                TYPE_HEARTBEAT,
                self.next_sequence(),
                0,
                0,
                b"",
            )
            self.outbound_record_type = TYPE_HEARTBEAT
            self.send_offset = 0
            return
        if self.streaming and self.pending_frame is not None:
            frame = self.pending_frame
            self.outbound_record = pack_video_record(
                TYPE_JPEG,
                self.next_sequence(),
                frame["width"],
                frame["height"],
                frame["payload"],
            )
            self.outbound_record_type = TYPE_JPEG
            self.outbound_frame_started_ms = frame["frame_started_ms"]
            self.pending_frame = None
            self.send_offset = 0

    def frame_interval_ms(self):
        return int(round(1000.0 / max(1, self.active_fps)))

    def fps_ceiling(self):
        if self.target_fps < 20:
            return self.target_fps
        return 20 if self.allow_fps20 else 15

    def next_sequence(self):
        self.sequence = (self.sequence + 1) & UINT32_MASK
        if self.sequence == 0:
            self.sequence = 1
        return self.sequence

    def apply_pressure(self, reason):
        self.last_pressure_reason = reason
        self.healthy_frames = 0
        self.active_fps = next_fps_level(self.active_fps, -1, self.fps_ceiling())

    def schedule_reconnect(self, now_ms, error, drop_frame=False):
        if drop_frame and (
            self.outbound_record_type == TYPE_JPEG or self.pending_frame is not None
        ):
            self.dropped_frames += 1
            self.apply_pressure("send_failure")
        self.consecutive_failures += 1
        self.close_socket()
        self.stage = "backoff"
        self.reconnect_at_ms = self.time.ticks_add(now_ms, self.reconnect_delay_ms)
        self.reconnect_delay_ms = min(
            self.reconnect_max_ms,
            self.reconnect_delay_ms * 2,
        )
        self.outbound_record = None
        self.outbound_record_type = None
        self.outbound_frame_started_ms = None
        self.send_offset = 0
        self.log(
            {
                "type": "wifi_video_status",
                "stage": self.stage,
                "error": error,
            }
        )

    def close_socket(self):
        if self.socket is not None:
            close = getattr(self.socket, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        self.socket = None
        self.control_buffer = bytearray()
        self.first_write_pending = False

    def record_control_error(self, stage, exc):
        self.log(
            {
                "type": "wifi_video_control_error",
                "stage": stage,
                "error": str(exc),
            }
        )

    def log(self, payload):
        if callable(self.usb_logger):
            self.usb_logger(payload)


def write_raw_serial(data):
    standard_output = getattr(sys, "stdout", None)
    output = getattr(standard_output, "buffer", None)
    if output is not None:
        offset = 0
        while offset < len(data):
            written = output.write(data[offset:])
            if written is None:
                offset = len(data)
                break
            if written <= 0:
                raise OSError("raw USB serial output wrote no data")
            offset += written
        flush = getattr(output, "flush", None)
        if callable(flush):
            flush()
        return

    raw_write = getattr(os, "write", None)
    if raw_write is None:
        raise OSError("raw USB serial output is unavailable")
    offset = 0
    while offset < len(data):
        written = raw_write(1, data[offset:])
        if written <= 0:
            raise OSError("raw USB serial output wrote no data")
        offset += written


def write_camera_packet(jpeg_bytes):
    write_raw_serial(build_camera_header(jpeg_bytes) + jpeg_bytes)


def write_camera_frame(jpeg_bytes):
    if CAMERA_TRANSPORT == "raw-binary":
        write_camera_packet(jpeg_bytes)
        return
    print(build_camera_frame_message(jpeg_bytes))
    flush_standard_output()


class AdaptiveJpegQuality:
    def __init__(self, initial=60, minimum=50, maximum=75):
        self.value = initial
        self.minimum = minimum
        self.maximum = maximum
        self.pressure_count = 0
        self.headroom_count = 0

    def update(self, elapsed_ms, frame_size, allow_upgrade=True):
        pressured = elapsed_ms >= CAMERA_FRAME_INTERVAL_MS or frame_size > 96 * 1024
        headroom = elapsed_ms <= 400 and frame_size < 48 * 1024
        self.pressure_count = self.pressure_count + 1 if pressured else 0
        self.headroom_count = (
            self.headroom_count + 1 if allow_upgrade and headroom else 0
        )
        if self.pressure_count >= 2:
            self.value = max(self.minimum, self.value - 5)
            self.pressure_count = 0
        elif allow_upgrade and self.headroom_count >= 3:
            self.value = min(self.maximum, self.value + 5)
            self.headroom_count = 0
        return self.value


def capture_camera_preview(pipeline, quality):
    preview = pipeline.sensor.snapshot(chn=CAM_CHN_ID_1)
    return extract_jpeg_bytes(preview.compress(quality=quality))


class SmartCartPipeLine(PipeLine):
    def create(self, sensor=None, hmirror=None, vflip=None):
        os.exitpoint(os.EXITPOINT_ENABLE)
        nn.shrink_memory_pool()
        self.sensor = Sensor() if sensor is None else sensor
        self.sensor.reset()
        if hmirror is True or hmirror is False:
            self.sensor.set_hmirror(hmirror)
        if vflip is True or vflip is False:
            self.sensor.set_vflip(vflip)
        self.sensor.set_framesize(w=self.display_size[0], h=self.display_size[1])
        self.sensor.set_pixformat(PIXEL_FORMAT_YUV_SEMIPLANAR_420)
        self.sensor.set_framesize(
            width=self.rgb888p_size[0], height=self.rgb888p_size[1], chn=CAM_CHN_ID_2
        )
        self.sensor.set_pixformat(PIXEL_FORMAT_RGB_888_PLANAR, chn=CAM_CHN_ID_2)
        self.sensor.set_framesize(
            width=CAMERA_PREVIEW_SIZE[0], height=CAMERA_PREVIEW_SIZE[1], chn=CAM_CHN_ID_1
        )
        self.sensor.set_pixformat(Sensor.RGB888, chn=CAM_CHN_ID_1)
        self.osd_img = image.Image(
            self.display_size[0], self.display_size[1], image.ARGB8888
        )
        bind_info = self.sensor.bind_info(x=0, y=0, chn=CAM_CHN_ID_0)
        Display.bind_layer(**bind_info, layer=Display.LAYER_VIDEO1)
        if self.display_mode == "hdmi":
            Display.init(Display.LT9611, to_ide=True)
        else:
            Display.init(Display.ST7701, to_ide=True)
        MediaManager.init()
        self.sensor.run()


class SnapshotStabilizer:
    def __init__(self, stable_frames=5):
        self.stable_frames = stable_frames
        self.candidate = None
        self.count = 0
        self.last_sent = None

    def update(self, snapshot):
        if snapshot == self.candidate:
            self.count += 1
        else:
            self.candidate = snapshot.copy()
            self.count = 1
        if self.count >= self.stable_frames and snapshot != self.last_sent:
            self.last_sent = snapshot.copy()
            return snapshot
        return None


class ScanEventTracker:
    def __init__(self, session_id):
        self.session_id = str(session_id)
        self.visible_counts = {}
        self.sequence = 0

    def update(self, stable_snapshot):
        events = []
        for label in sorted(stable_snapshot):
            quantity = stable_snapshot[label]
            previous = self.visible_counts.get(label, 0)
            for _ in range(max(0, quantity - previous)):
                self.sequence += 1
                events.append(
                    {
                        "label": label,
                        "event_id": "{}-{}".format(self.session_id, self.sequence),
                    }
                )
        self.visible_counts = stable_snapshot.copy()
        return events


def count_shopping_items(res, labels):
    """Return a sparse authoritative count of visible shopping labels."""
    frame_counts = {}

    if res is None:
        return frame_counts

    try:
        class_indices = res[1]
    except (IndexError, TypeError):
        return frame_counts

    if class_indices is None:
        return frame_counts

    try:
        class_iterator = iter(class_indices)
    except TypeError:
        return frame_counts

    for class_index in class_iterator:
        try:
            class_index = int(class_index)
        except (TypeError, ValueError):
            continue
        if class_index < 0 or class_index >= len(labels):
            continue
        label = labels[class_index]
        if label in SHOPPING_LABELS:
            frame_counts[label] = frame_counts.get(label, 0) + 1
    return frame_counts


class ObjectDetectionApp(AIBase):
    def __init__(self,kmodel_path,labels,model_input_size,max_boxes_num,confidence_threshold=0.5,nms_threshold=0.2,rgb888p_size=[224,224],display_size=[1920,1080],debug_mode=0):
        super().__init__(kmodel_path,model_input_size,rgb888p_size,debug_mode)
        self.kmodel_path=kmodel_path
        self.labels=labels
        self.model_input_size=model_input_size
        self.confidence_threshold=confidence_threshold
        self.nms_threshold=nms_threshold
        self.max_boxes_num=max_boxes_num
        self.rgb888p_size=[ALIGN_UP(rgb888p_size[0],16),rgb888p_size[1]]
        self.display_size=[ALIGN_UP(display_size[0],16),display_size[1]]
        self.debug_mode=debug_mode
        self.color_four=get_colors(len(self.labels))
        self.x_factor = float(self.rgb888p_size[0])/self.model_input_size[0]
        self.y_factor = float(self.rgb888p_size[1])/self.model_input_size[1]
        self.ai2d=Ai2d(debug_mode)
        self.ai2d.set_ai2d_dtype(nn.ai2d_format.NCHW_FMT,nn.ai2d_format.NCHW_FMT,np.uint8, np.uint8)

    def config_preprocess(self,input_image_size=None):
        with ScopedTiming("set preprocess config",self.debug_mode > 0):
            ai2d_input_size=input_image_size if input_image_size else self.rgb888p_size
            top,bottom,left,right,self.scale=letterbox_pad_param(self.rgb888p_size,self.model_input_size)
            self.ai2d.pad([0,0,0,0,top,bottom,left,right], 0, [128,128,128])
            self.ai2d.resize(nn.interp_method.tf_bilinear, nn.interp_mode.half_pixel)
            self.ai2d.build([1,3,ai2d_input_size[1],ai2d_input_size[0]],[1,3,self.model_input_size[1],self.model_input_size[0]])

    def preprocess(self,input_np):
        with ScopedTiming("preprocess",self.debug_mode > 0):
            return [nn.from_numpy(input_np)]

    def postprocess(self,results):
        with ScopedTiming("postprocess",self.debug_mode > 0):
            new_result=results[0][0].transpose()
            det_res = aidemo.yolov8_det_postprocess(new_result.copy(),[self.rgb888p_size[1],self.rgb888p_size[0]],[self.model_input_size[1],self.model_input_size[0]],[self.display_size[1],self.display_size[0]],len(self.labels),self.confidence_threshold,self.nms_threshold,self.max_boxes_num)
            return det_res

    def draw_result(self,pl,dets):
        with ScopedTiming("display_draw",self.debug_mode >0):
            if dets:
                pl.osd_img.clear()
                for i in range(len(dets[0])):
                    x, y, w, h = map(lambda x: int(round(x, 0)), dets[0][i])
                    pl.osd_img.draw_rectangle(x,y, w, h, color=self.color_four[dets[1][i]],thickness=4)
                    pl.osd_img.draw_string_advanced( x , y-50,32," " + self.labels[dets[1][i]] + " " + str(round(dets[2][i],2)) , color=self.color_four[dets[1][i]])
            else:
                pl.osd_img.clear()


if __name__=="__main__":
    display_mode="lcd"
    display_size=[800,480]
    rgb888p_size=[224,224]
    kmodel_path="/sdcard/examples/kmodel/yolov8n_224.kmodel"
    labels = ["person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush"]
    confidence_threshold = 0.3
    nms_threshold = 0.4
    max_boxes_num = 30

    pl = None
    ob_det = None
    try:
        private_config = load_wifi_credentials()
        wifi_manager = WifiConnectionManager(private_config)
        wifi_status = wifi_manager.start()
        emit_wifi_status(wifi_status)
        video_sender = WifiVideoSender(private_config, auto_start=True)
        pl=SmartCartPipeLine(rgb888p_size=rgb888p_size,display_mode=display_mode, display_size=display_size)
        pl.create()
        display_size=pl.get_display_size()
        ob_det=ObjectDetectionApp(kmodel_path,labels=labels,model_input_size=[224,224],max_boxes_num=max_boxes_num,confidence_threshold=confidence_threshold,nms_threshold=nms_threshold,rgb888p_size=rgb888p_size,display_size=display_size,debug_mode=0)
        ob_det.config_preprocess()
        stabilizer = SnapshotStabilizer(stable_frames=STABLE_FRAMES)
        event_tracker = ScanEventTracker(session_id=time.ticks_ms())
        quality = AdaptiveJpegQuality()
        last_camera_frame_ms = time.ticks_add(
            time.ticks_ms(), -CAMERA_FRAME_INTERVAL_MS
        )
        last_heartbeat_ms = time.ticks_add(
            time.ticks_ms(), -HEARTBEAT_INTERVAL_MS
        )
        loop_count = 0
        video_metrics = {
            "loop_ms": 0,
            "frame_get_ms": 0,
            "inference_ms": 0,
            "jpeg_encode_ms": 0,
            "display_ms": 0,
            "active_fps": 10,
            "target_fps": VIDEO_DEFAULT_TARGET_FPS,
            "sent_frames": 0,
        }
        last_inference_ms = time.ticks_add(
            time.ticks_ms(), -INFERENCE_INTERVAL_MS
        )

        while True:
            with ScopedTiming("total",0):
                loop_started_ms = time.ticks_ms()
                loop_count += 1
                frame_get_started_ms = loop_started_ms
                img=pl.get_frame()
                now_ms = time.ticks_ms()
                video_metrics["frame_get_ms"] = time.ticks_diff(
                    now_ms, frame_get_started_ms
                )
                if time.ticks_diff(now_ms, last_inference_ms) >= INFERENCE_INTERVAL_MS:
                    last_inference_ms = now_ms
                    inference_started_ms = now_ms
                    res=ob_det.run(img)
                    video_metrics["inference_ms"] = time.ticks_diff(
                        time.ticks_ms(), inference_started_ms
                    )
                    ob_det.draw_result(pl,res)
                    frame_counts = count_shopping_items(res, labels)
                    stable = stabilizer.update(frame_counts)
                    if stable is not None:
                        if CART_MESSAGE_MODE == "scan-event":
                            for event in event_tracker.update(stable):
                                event["type"] = "scan_event"
                                print(ujson.dumps(event))
                                flush_standard_output()
                        else:
                            print(ujson.dumps({"type": "snapshot", "items": stable}))
                            flush_standard_output()
                now_ms = time.ticks_ms()
                safe_video_sender_poll(video_sender, wifi_connected=wifi_status["connected"])
                if video_sender.frame_due(now_ms):
                    started_ms = time.ticks_ms()
                    try:
                        jpeg_bytes = capture_camera_preview(pl, quality.value)
                        encode_ms = time.ticks_diff(time.ticks_ms(), started_ms)
                        video_metrics["jpeg_encode_ms"] = encode_ms
                        if 4 <= len(jpeg_bytes) <= CAMERA_MAX_BYTES:
                            video_sender.submit_frame(
                                jpeg_bytes,
                                encode_ms=encode_ms,
                                width=CAMERA_PREVIEW_SIZE[0],
                                height=CAMERA_PREVIEW_SIZE[1],
                                frame_started_ms=started_ms,
                            )
                        # Keep WiFi video quality stable. Repeatedly raising JPEG
                        # quality makes later frames slower without improving the
                        # transport cadence; pressure is handled by the sender.
                        quality.update(encode_ms, len(jpeg_bytes), allow_upgrade=False)
                        safe_video_sender_poll(video_sender, wifi_connected=wifi_status["connected"])
                    except Exception as video_exc:
                        video_sender.log(
                            {
                                "type": "wifi_video_status",
                                "stage": "capture_error",
                                "error": str(video_exc),
                            }
                        )
                now_ms = time.ticks_ms()
                if time.ticks_diff(now_ms, last_heartbeat_ms) >= HEARTBEAT_INTERVAL_MS:
                    last_heartbeat_ms = now_ms
                    wifi_status = wifi_manager.poll()
                    video_status = video_sender.status()
                    video_metrics["active_fps"] = video_status["active_fps"]
                    video_metrics["target_fps"] = video_status["target_fps"]
                    video_metrics["sent_frames"] = video_status["sent_frames"]
                    print(
                        ujson.dumps(
                            {
                                "type": "heartbeat",
                                "uptime_ms": now_ms,
                                "inference_ok": True,
                                "camera_enabled": True,
                                "qr_enabled": False,
                                "wifi_connected": wifi_status["connected"],
                                "wifi_ip": wifi_status["ifconfig"][0] if wifi_status["ifconfig"] else None,
                                "wifi_status": wifi_status["status"],
                                "wifi_error": wifi_status["error"],
                                "video_metrics": video_metrics,
                            }
                        )
                    )
                    flush_standard_output()
                if time.ticks_diff(now_ms, last_camera_frame_ms) >= CAMERA_FRAME_INTERVAL_MS:
                    last_camera_frame_ms = now_ms
                    started_ms = time.ticks_ms()
                    if video_sender.serial_fallback_due():
                        try:
                            jpeg_bytes = capture_camera_preview(pl, quality.value)
                            if 4 <= len(jpeg_bytes) <= CAMERA_MAX_BYTES:
                                write_camera_frame(jpeg_bytes)
                            quality.update(
                                time.ticks_diff(time.ticks_ms(), started_ms),
                                len(jpeg_bytes),
                            )
                        except Exception as camera_exc:
                            print(ujson.dumps({"type": "camera_error", "message": str(camera_exc)}))
                            flush_standard_output()
                display_started_ms = time.ticks_ms()
                pl.show_image()
                video_metrics["display_ms"] = time.ticks_diff(
                    time.ticks_ms(), display_started_ms
                )
                video_metrics["loop_ms"] = time.ticks_diff(
                    time.ticks_ms(), loop_started_ms
                )
                if gc_collect_due(loop_count):
                    gc.collect()
    finally:
        try:
            if ob_det is not None:
                ob_det.deinit()
        finally:
            if pl is not None:
                pl.destroy()
