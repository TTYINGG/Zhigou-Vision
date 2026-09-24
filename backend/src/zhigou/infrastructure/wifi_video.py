from collections import deque
from dataclasses import dataclass
from io import BytesIO
import json
import select
import socket
import struct
import threading
import time
import zlib

from PIL import Image, UnidentifiedImageError


TYPE_JPEG = 1
TYPE_HEARTBEAT = 2
TYPE_CONTROL = 3
TYPE_CONTROL_ACK = 4
PROTOCOL_VERSION = 1
UINT32_MASK = 0xFFFFFFFF
UINT32_HALF_RANGE = 0x80000000

LENGTH_HEADER = struct.Struct("!I")
RECORD_HEADER = struct.Struct("!BBIHHI")
MAX_BODY_LENGTH = 128 * 1024 + RECORD_HEADER.size
MAX_DECODED_PIXELS = 1920 * 1080
MAX_DECODED_DIMENSION = 4096
_RECORD_TYPES = {
    TYPE_JPEG,
    TYPE_HEARTBEAT,
    TYPE_CONTROL,
    TYPE_CONTROL_ACK,
}
_JPEG_STANDALONE_MARKERS = {0x01, 0xD8, 0xD9} | set(range(0xD0, 0xD8))
_JPEG_SOF_MARKERS = {
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
}
_CONTROL_COMMANDS = {"START", "STOP", "TARGET_FPS"}
_TARGET_FPS_VALUES = {10, 11, 12, 15, 20}
_DEFAULT_TARGET_FPS = 11
_SOCKET_POLL_INTERVAL = 0.2


class VideoProtocolError(ValueError):
    def __init__(self, message, completed_records=None):
        super().__init__(message)
        self.completed_records = tuple(completed_records or ())


@dataclass(frozen=True)
class VideoRecord:
    record_type: int
    version: int
    sequence: int
    width: int
    height: int
    payload_crc32: int
    payload: bytes


class VideoContentError(ValueError):
    pass


class VideoMarkerError(VideoContentError):
    pass


def decode_jpeg_bytes(payload):
    frame = bytes(payload)
    try:
        with Image.open(BytesIO(frame)) as image:
            validate_image_size(*image.size, source="decoded")
            image.load()
        with Image.open(BytesIO(frame)) as image:
            image.verify()
    except (Image.DecompressionBombError, OSError, SyntaxError, UnidentifiedImageError) as exc:
        raise VideoContentError(f"jpeg payload failed to decode: {exc}") from exc
    return frame


def validate_image_size(width, height, source="decoded"):
    if width <= 0 or height <= 0:
        raise VideoContentError(f"{source} jpeg dimensions must be positive")
    if width > MAX_DECODED_DIMENSION or height > MAX_DECODED_DIMENSION:
        raise VideoContentError(
            f"{source} jpeg dimensions exceed {MAX_DECODED_DIMENSION}px"
        )
    if width * height > MAX_DECODED_PIXELS:
        raise VideoContentError(
            f"{source} jpeg pixel count exceeds {MAX_DECODED_PIXELS}"
        )


def encode_record(record_type, sequence, width, height, payload):
    if record_type not in _RECORD_TYPES:
        raise VideoProtocolError(f"unsupported record type: {record_type}")
    if width < 0 or width > 0xFFFF or height < 0 or height > 0xFFFF:
        raise VideoProtocolError("record dimensions are outside the accepted range")

    payload = bytes(payload)
    body_length = RECORD_HEADER.size + len(payload)
    if body_length > MAX_BODY_LENGTH:
        raise VideoProtocolError("record body length exceeds the accepted maximum")

    header = RECORD_HEADER.pack(
        record_type,
        PROTOCOL_VERSION,
        sequence & UINT32_MASK,
        width,
        height,
        zlib.crc32(payload) & UINT32_MASK,
    )
    return LENGTH_HEADER.pack(body_length) + header + payload


class RecordParser:
    def __init__(self, max_body_length=MAX_BODY_LENGTH):
        self.max_body_length = int(max_body_length)
        self._buffer = bytearray()

    def feed(self, data):
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("video parser input must be bytes-like")

        self._buffer.extend(data)
        records = []

        while True:
            if len(self._buffer) < LENGTH_HEADER.size:
                break

            body_length = LENGTH_HEADER.unpack_from(self._buffer)[0]
            if (
                body_length < RECORD_HEADER.size
                or body_length > self.max_body_length
            ):
                raise VideoProtocolError(
                    f"invalid video record body length: {body_length}",
                    completed_records=records,
                )

            record_length = LENGTH_HEADER.size + body_length
            if len(self._buffer) < record_length:
                break

            body = bytes(self._buffer[LENGTH_HEADER.size:record_length])
            del self._buffer[:record_length]
            header = body[:RECORD_HEADER.size]
            payload = body[RECORD_HEADER.size:]
            record_type, version, sequence, width, height, payload_crc32 = (
                RECORD_HEADER.unpack(header)
            )

            if version != PROTOCOL_VERSION:
                raise VideoProtocolError(
                    f"unsupported video protocol version: {version}",
                    completed_records=records,
                )
            if record_type not in _RECORD_TYPES:
                raise VideoProtocolError(
                    f"unsupported video record type: {record_type}",
                    completed_records=records,
                )
            if body_length != RECORD_HEADER.size + len(payload):
                raise VideoProtocolError(
                    "video record body length does not match header and payload",
                    completed_records=records,
                )

            records.append(
                VideoRecord(
                    record_type=record_type,
                    version=version,
                    sequence=sequence,
                    width=width,
                    height=height,
                    payload_crc32=payload_crc32,
                    payload=payload,
                )
            )

        return records


class LatestFrameStore:
    def __init__(
        self,
        clock=time.monotonic,
        stale_after_seconds=5.0,
        fps_window=None,
        jpeg_decoder=decode_jpeg_bytes,
        fps_window_seconds=3.0,
    ):
        self._clock = clock
        self._stale_after_seconds = float(stale_after_seconds)
        self._jpeg_decoder = jpeg_decoder
        self._fps_window_seconds = max(0.5, float(fps_window_seconds))
        sample_limit = None
        if fps_window is not None:
            sample_limit = max(2, int(fps_window) + 1)
        self._frame_times = deque(maxlen=sample_limit)
        self._lock = threading.RLock()
        self._frame = None
        self._sequence = 0
        self._last_record_sequence = None
        self._last_frame_monotonic = None
        self._last_record_monotonic = None
        self._last_heartbeat_monotonic = None
        self._last_frame_received_at = None
        self._last_record_received_at = None
        self._last_heartbeat_received_at = None
        self._width = None
        self._height = None
        self._accepted_frames = 0
        self._overwritten_frames = 0
        self._duplicate_frames = 0
        self._out_of_order_frames = 0
        self._dropped_frames = 0
        self._crc_errors = 0
        self._jpeg_content_errors = 0
        self._jpeg_marker_errors = 0

    def accept(self, record, received_at=None):
        if not isinstance(record, VideoRecord):
            raise TypeError("record must be a VideoRecord")
        if record.version != PROTOCOL_VERSION:
            raise VideoProtocolError(
                f"unsupported video protocol version: {record.version}"
            )
        if record.record_type not in _RECORD_TYPES:
            raise VideoProtocolError(
                f"unsupported video record type: {record.record_type}"
            )

        now = self._clock()
        event_time = now if received_at is None else received_at
        with self._lock:
            if (zlib.crc32(record.payload) & UINT32_MASK) != record.payload_crc32:
                self._crc_errors += 1
                return False

            self._last_record_monotonic = now
            self._last_record_received_at = event_time
            sequence_state = self._consume_record_sequence(record.sequence)

            if record.record_type == TYPE_HEARTBEAT:
                self._last_heartbeat_monotonic = now
                self._last_heartbeat_received_at = event_time
                return sequence_state == "advanced"

            if sequence_state != "advanced":
                return False

            if record.record_type != TYPE_JPEG:
                return True

            try:
                validate_image_size(record.width, record.height, source="declared")
                frame = validate_jpeg_payload(record.payload)
                frame = self._jpeg_decoder(frame)
            except VideoMarkerError:
                self._jpeg_marker_errors += 1
                return False
            except VideoContentError:
                self._jpeg_content_errors += 1
                return False

            if self._frame is not None:
                self._overwritten_frames += 1

            self._frame_times.append(now)
            self._prune_frame_times_locked(now)

            self._frame = frame
            self._sequence = record.sequence
            self._last_frame_monotonic = now
            self._last_frame_received_at = event_time
            self._width = record.width
            self._height = record.height
            self._accepted_frames += 1
            return True

    def get_frame(self):
        snapshot = self.get_frame_snapshot()
        if snapshot is None:
            return None
        return snapshot[0], snapshot[1]

    def get_frame_snapshot(self):
        with self._lock:
            if self._frame is None:
                return None
            return self._frame, self._sequence, self._width, self._height

    def begin_connection(self):
        with self._lock:
            self._last_record_sequence = None
            self._frame_times.clear()

    def status(self, now=None):
        with self._lock:
            current_time = self._clock() if now is None else now
            fps, average_interval = self._frame_rate_locked(current_time)
            age = (
                current_time - self._last_record_monotonic
                if self._last_record_monotonic is not None
                else None
            )
            return {
                "available": self._frame is not None,
                "sequence": self._sequence,
                "last_record_sequence": self._last_record_sequence,
                "byte_size": len(self._frame) if self._frame is not None else 0,
                "width": self._width,
                "height": self._height,
                "resolution": (
                    f"{self._width} x {self._height}"
                    if self._width and self._height
                    else None
                ),
                "actual_fps": round(fps, 2),
                "frame_interval_ms": (
                    round(average_interval * 1000)
                    if average_interval is not None
                    else None
                ),
                "stale": bool(
                    age is not None and age > self._stale_after_seconds
                ),
                "last_record_monotonic": self._last_record_monotonic,
                "last_frame_monotonic": self._last_frame_monotonic,
                "last_heartbeat_monotonic": self._last_heartbeat_monotonic,
                "last_frame_received_at": self._last_frame_received_at,
                "last_record_received_at": self._last_record_received_at,
                "last_heartbeat_received_at": self._last_heartbeat_received_at,
                "accepted_frames": self._accepted_frames,
                "overwritten_frames": self._overwritten_frames,
                "duplicate_frames": self._duplicate_frames,
                "out_of_order_frames": self._out_of_order_frames,
                "dropped_frames": self._dropped_frames,
                "crc_errors": self._crc_errors,
                "jpeg_content_errors": self._jpeg_content_errors,
                "jpeg_marker_errors": self._jpeg_marker_errors,
            }

    def _prune_frame_times_locked(self, latest_time):
        cutoff = latest_time - self._fps_window_seconds
        while self._frame_times and self._frame_times[0] < cutoff:
            self._frame_times.popleft()

    def _frame_rate_locked(self, current_time=None):
        if len(self._frame_times) < 2:
            return 0.0, None
        if (
            current_time is not None
            and current_time - self._frame_times[-1] > self._fps_window_seconds
        ):
            return 0.0, None
        elapsed = self._frame_times[-1] - self._frame_times[0]
        if elapsed <= 0:
            return 0.0, None
        fps = (len(self._frame_times) - 1) / elapsed
        return fps, 1.0 / fps

    def _consume_record_sequence(self, sequence):
        if self._last_record_sequence is None:
            self._last_record_sequence = sequence
            return "advanced"

        comparison = self._compare_sequence(sequence, self._last_record_sequence)
        if comparison == 0:
            self._duplicate_frames += 1
            return "duplicate"
        if comparison < 0:
            self._out_of_order_frames += 1
            return "out_of_order"

        self._dropped_frames += max(0, comparison - 1)
        self._last_record_sequence = sequence
        return "advanced"

    @staticmethod
    def _compare_sequence(current, previous):
        difference = (current - previous) & UINT32_MASK
        if difference == 0:
            return 0
        if difference < UINT32_HALF_RANGE:
            return difference
        return -1


def validate_jpeg_payload(data):
    frame = bytes(data)
    if len(frame) < 4 or frame[:2] != b"\xff\xd8" or frame[-2:] != b"\xff\xd9":
        raise VideoMarkerError("jpeg payload does not contain valid boundary markers")

    saw_sof = False
    saw_sos = False
    index = 2

    while index < len(frame):
        if frame[index] != 0xFF:
            raise VideoMarkerError("jpeg payload lost marker alignment")

        marker_start = index
        index += 1
        while index < len(frame) and frame[index] == 0xFF:
            index += 1
        if index >= len(frame):
            raise VideoMarkerError("jpeg payload ended after marker prefix")

        marker = frame[index]
        index += 1

        if marker == 0xD9:
            if index != len(frame):
                raise VideoMarkerError("jpeg payload has trailing bytes after EOI")
            if not saw_sof or not saw_sos:
                raise VideoMarkerError("jpeg payload is missing required structure")
            return frame

        if marker == 0x00:
            raise VideoMarkerError("jpeg payload has an unexpected stuffed byte")

        if marker in _JPEG_STANDALONE_MARKERS:
            continue

        if index + 2 > len(frame):
            raise VideoMarkerError("jpeg payload is missing a segment length")
        segment_length = int.from_bytes(frame[index:index + 2], "big")
        if segment_length < 2:
            raise VideoMarkerError("jpeg payload has an invalid segment length")
        segment_end = index + segment_length
        if segment_end > len(frame):
            raise VideoMarkerError("jpeg payload segment overruns the buffer")

        if marker in _JPEG_SOF_MARKERS:
            saw_sof = True
        if marker == 0xDA:
            saw_sos = True
            index = _scan_entropy_data(frame, segment_end)
            if index <= marker_start:
                raise VideoMarkerError("jpeg payload entropy scan did not advance")
            continue

        index = segment_end

    raise VideoMarkerError("jpeg payload is missing an EOI marker")


def _scan_entropy_data(frame, index):
    while index < len(frame):
        if frame[index] != 0xFF:
            index += 1
            continue

        marker_index = index + 1
        while marker_index < len(frame) and frame[marker_index] == 0xFF:
            marker_index += 1
        if marker_index >= len(frame):
            raise VideoMarkerError("jpeg payload ended inside scan data")

        marker = frame[marker_index]
        if marker == 0x00 or 0xD0 <= marker <= 0xD7:
            index = marker_index + 1
            continue

        return index

    raise VideoMarkerError("jpeg payload scan data never reached a marker")


class WiFiVideoReceiver:
    def __init__(self, host="0.0.0.0", port=8765, stale_after=5.0):
        self._host = host
        self._port = int(port)
        self._frame_store = LatestFrameStore(stale_after_seconds=stale_after)
        self._state_lock = threading.RLock()
        self._frame_condition = threading.Condition()
        self._client_write_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._server_socket = None
        self._server_thread = None
        self._active_client = None
        self._active_client_address = None
        self._bound_address = (self._host, self._port)
        self._stage = "stopped"
        self._total_connections = 0
        self._replaced_connections = 0
        self._disconnects = 0
        self._protocol_errors = 0
        self._socket_errors = 0
        self._controls_sent = 0
        self._control_send_errors = 0
        self._enabled = False
        self._last_control_ack = None
        self._pending_control = None
        self._latest_control_command = None
        self._control_sequence = 0
        self._target_fps = _DEFAULT_TARGET_FPS
        self._active_connection_generation = 0
        self._start_error = None

    @property
    def address(self):
        with self._state_lock:
            return self._bound_address

    def start(self):
        with self._state_lock:
            running = self._server_thread is not None and self._server_thread.is_alive()
            if running:
                return

            server_socket = None
            try:
                server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server_socket.bind((self._host, self._port))
                server_socket.listen()
                server_socket.setblocking(False)

                self._stop_event.clear()
                self._server_socket = server_socket
                self._bound_address = server_socket.getsockname()
                self._stage = "disconnected"
                self._start_error = None
                self._server_thread = threading.Thread(
                    target=self._run,
                    name="WiFiVideoReceiver",
                    daemon=True,
                )
                self._server_thread.start()
            except (OSError, RuntimeError) as exc:
                self._stop_event.set()
                self._server_socket = None
                self._server_thread = None
                self._active_client = None
                self._active_client_address = None
                self._stage = "error"
                self._start_error = str(exc)
                self._close_socket(server_socket)
                raise

    def stop(self):
        with self._state_lock:
            thread = self._server_thread
            server_socket = self._server_socket
            client_socket = self._active_client
            self._stop_event.set()
            self._server_thread = None
            self._server_socket = None
            self._active_client = None
            self._active_client_address = None
            self._clear_control_state_locked()
            self._enabled = False
            self._stage = "stopped"

        self._close_socket(client_socket)
        self._close_socket(server_socket)
        with self._frame_condition:
            self._frame_condition.notify_all()

        if thread is not None:
            thread.join(timeout=2.0)

    def status(self):
        frame_status = self._frame_store.status()
        with self._state_lock:
            peer_host = None
            peer_port = None
            if self._active_client_address is not None:
                peer_host, peer_port = self._active_client_address
            return {
                **frame_status,
                "host": self._bound_address[0],
                "port": self._bound_address[1],
                "address": self._bound_address,
                "stage": self._stage,
                "running": bool(
                    self._server_thread is not None
                    and self._server_thread.is_alive()
                    and self._server_socket is not None
                    and not self._stop_event.is_set()
                ),
                "start_error": self._start_error,
                "connected": self._active_client is not None,
                "peer_host": peer_host,
                "peer_port": peer_port,
                "total_connections": self._total_connections,
                "replaced_connections": self._replaced_connections,
                "disconnects": self._disconnects,
                "protocol_errors": self._protocol_errors,
                "socket_errors": self._socket_errors,
                "controls_sent": self._controls_sent,
                "control_send_errors": self._control_send_errors,
                "enabled": self._enabled,
                "target_fps": self._target_fps,
                "last_control_ack": self._last_control_ack,
                "pending_control": self._pending_control,
                "latest_control_command": self._latest_control_command,
                "connection_generation": self._active_connection_generation,
            }

    def get_frame(self):
        snapshot = self.get_frame_snapshot()
        if snapshot is None:
            return None
        return snapshot[0], snapshot[1]

    def get_frame_snapshot(self):
        return self._frame_store.get_frame_snapshot()

    def wait_for_frame(self, after_sequence, timeout):
        snapshot = self.wait_for_frame_snapshot(after_sequence, timeout)
        if snapshot is None:
            return None
        return snapshot[0], snapshot[1]

    def wait_for_frame_snapshot(self, after_sequence, timeout):
        timeout_seconds = max(0.0, float(timeout))
        deadline = time.monotonic() + timeout_seconds

        with self._frame_condition:
            while True:
                snapshot = self._frame_store.get_frame_snapshot()
                if snapshot is not None and self._sequence_is_newer(
                    snapshot[1], after_sequence
                ):
                    return snapshot

                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._stop_event.is_set():
                    return None
                self._frame_condition.wait(remaining)

    def send_control(self, command, target_fps=None):
        if command not in _CONTROL_COMMANDS:
            return {
                "accepted": False,
                "command": command,
                "reason": "unsupported_command",
            }

        if command == "TARGET_FPS":
            if target_fps not in _TARGET_FPS_VALUES:
                return {
                    "accepted": False,
                    "command": command,
                    "reason": "invalid_target_fps",
                }
        elif target_fps is not None:
            return {
                "accepted": False,
                "command": command,
                "reason": "target_fps_not_allowed",
            }

        with self._client_write_lock:
            with self._state_lock:
                client_socket = self._active_client
                if client_socket is None:
                    return {
                        "accepted": False,
                        "command": command,
                        "reason": "offline",
                    }
                self._control_sequence = (self._control_sequence + 1) & UINT32_MASK
                sequence = self._control_sequence
                generation = self._active_connection_generation

            payload_object = {"command": command}
            if command == "TARGET_FPS":
                payload_object["value"] = target_fps
            payload = json.dumps(
                payload_object,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("utf-8")
            record = encode_record(TYPE_CONTROL, sequence, 0, 0, payload)

            try:
                client_socket.sendall(record)
            except OSError:
                with self._state_lock:
                    self._control_send_errors += 1
                self._disconnect_client(client_socket, socket_error=True)
                return {
                    "accepted": False,
                    "command": command,
                    "reason": "offline",
                }

            with self._state_lock:
                self._controls_sent += 1
                self._pending_control = {
                    "command": command,
                    "target_fps": target_fps,
                    "sequence": sequence,
                    "connection_generation": generation,
                }
                self._latest_control_command = dict(self._pending_control)
                self._last_control_ack = None
                if command == "START":
                    self._enabled = True
                    self._stage = "connected"
                elif command == "STOP":
                    self._enabled = False
                    self._stage = "connected"
                elif command == "TARGET_FPS":
                    self._target_fps = target_fps

        response = {
            "accepted": True,
            "command": command,
        }
        if command == "TARGET_FPS":
            response["target_fps"] = target_fps
        return response

    def _run(self):
        parser = None
        client_socket = None

        while not self._stop_event.is_set():
            with self._state_lock:
                server_socket = self._server_socket
            if server_socket is None:
                break

            readable = ()
            exceptional = ()
            watched = [server_socket]
            if client_socket is not None:
                watched.append(client_socket)

            try:
                readable, _, exceptional = select.select(
                    watched,
                    (),
                    watched,
                    _SOCKET_POLL_INTERVAL,
                )
            except (OSError, ValueError):
                if self._stop_event.is_set():
                    break
                if client_socket is not None:
                    self._disconnect_client(client_socket, socket_error=True)
                    client_socket = None
                    parser = None
                continue

            if server_socket in readable:
                accepted = self._accept_latest_client(server_socket)
                if accepted is not None:
                    client_socket, parser = accepted

            if client_socket is not None and client_socket in exceptional:
                self._disconnect_client(client_socket, socket_error=True)
                client_socket = None
                parser = None
                continue

            if client_socket is None or client_socket not in readable:
                continue

            try:
                data = client_socket.recv(65536)
            except BlockingIOError:
                continue
            except OSError:
                self._disconnect_client(client_socket, socket_error=True)
                client_socket = None
                parser = None
                continue

            if not data:
                self._disconnect_client(client_socket)
                client_socket = None
                parser = None
                continue

            try:
                records = parser.feed(data)
            except VideoProtocolError as exc:
                for record in exc.completed_records:
                    self._handle_record(record, client_socket)
                self._disconnect_client(client_socket, protocol_error=True)
                client_socket = None
                parser = None
                continue

            for record in records:
                self._handle_record(record, client_socket)

    def _accept_latest_client(self, server_socket):
        newest_socket = None
        newest_address = None

        while True:
            try:
                client_socket, address = server_socket.accept()
            except BlockingIOError:
                break
            except OSError:
                break

            client_socket.settimeout(_SOCKET_POLL_INTERVAL)
            if newest_socket is not None:
                self._close_socket(newest_socket)
            newest_socket = client_socket
            newest_address = address

        if newest_socket is None:
            return None

        self._replace_client(newest_socket, newest_address)
        return newest_socket, RecordParser()

    def _handle_record(self, record, client_socket):
        accepted = self._frame_store.accept(record)
        if record.record_type == TYPE_CONTROL_ACK and accepted:
            self._record_control_ack(record, client_socket)

        if record.record_type == TYPE_JPEG and accepted:
            with self._state_lock:
                if self._active_client is client_socket:
                    self._enabled = True
                    self._stage = "streaming"
            with self._frame_condition:
                self._frame_condition.notify_all()
            return

        if accepted and record.record_type in {TYPE_HEARTBEAT, TYPE_CONTROL_ACK, TYPE_CONTROL}:
            with self._state_lock:
                if (
                    self._active_client is client_socket
                    and (not self._enabled or self._stage != "streaming")
                ):
                    self._stage = "connected"

    def _replace_client(self, client_socket, address):
        previous_socket = None
        self._frame_store.begin_connection()
        with self._client_write_lock:
            with self._state_lock:
                previous_socket = self._active_client
                if previous_socket is not None:
                    self._replaced_connections += 1
                self._active_connection_generation = (
                    self._active_connection_generation + 1
                ) & UINT32_MASK
                self._active_client = client_socket
                self._active_client_address = address
                self._clear_control_state_locked()
                self._total_connections += 1
                self._stage = "connected"
            self._close_socket(previous_socket)

    def _disconnect_client(self, client_socket, protocol_error=False, socket_error=False):
        with self._client_write_lock:
            with self._state_lock:
                if protocol_error:
                    self._protocol_errors += 1
                if socket_error:
                    self._socket_errors += 1

                current_socket = self._active_client
                if client_socket is not None and current_socket not in {None, client_socket}:
                    close_target = client_socket
                else:
                    close_target = current_socket
                    if close_target is not None:
                        self._disconnects += 1
                    self._active_client = None
                    self._active_client_address = None
                    self._clear_control_state_locked()
                    if self._server_socket is None or self._stop_event.is_set():
                        self._stage = "stopped"
                    elif self._total_connections > 0:
                        self._stage = "reconnecting"
                    else:
                        self._stage = "disconnected"
            self._close_socket(close_target)

    def _record_control_ack(self, record, client_socket):
        try:
            payload = record.payload.decode("utf-8")
            decoded = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return

        command_sequence = decoded.get("command_sequence")
        if isinstance(command_sequence, bool) or not isinstance(command_sequence, int):
            return

        with self._state_lock:
            pending_control = self._pending_control
            active_generation = self._active_connection_generation
            active_client = self._active_client
            if (
                pending_control is None
                or active_client is not client_socket
                or pending_control["connection_generation"] != active_generation
                or command_sequence != pending_control["sequence"]
            ):
                return

        with self._state_lock:
            if (
                self._pending_control is None
                or self._active_client is not client_socket
                or self._pending_control["connection_generation"] != self._active_connection_generation
                or command_sequence != self._pending_control["sequence"]
            ):
                return
            self._last_control_ack = decoded
            if decoded.get("accepted") is True:
                command = decoded.get("command")
                if command == "START":
                    self._enabled = True
                elif command == "STOP":
                    self._enabled = False
                    self._stage = "connected"
            self._pending_control = None

    def _clear_control_state_locked(self):
        self._pending_control = None
        self._latest_control_command = None
        self._last_control_ack = None

    @staticmethod
    def _close_socket(sock):
        if sock is None:
            return
        try:
            sock.close()
        except OSError:
            pass

    @staticmethod
    def _sequence_is_newer(sequence, previous):
        if previous is None:
            return True
        return LatestFrameStore._compare_sequence(sequence, previous) > 0
