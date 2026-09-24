import base64
import binascii
from collections import deque
from datetime import datetime
import json
import threading
import time


CAMERA_HEADER_PREFIX = "SCIMG/1"
MAX_CAMERA_FRAME_BYTES = 128 * 1024


class CameraFrameError(ValueError):
    pass


def frame_checksum(data):
    return sum(data) & 0xFFFFFFFF


def parse_camera_header(line, max_frame_bytes=MAX_CAMERA_FRAME_BYTES):
    try:
        text = line.decode("ascii") if isinstance(line, bytes) else line
        if not isinstance(text, str):
            raise TypeError("camera header must be bytes or str")
        parts = text.strip().split()
        if len(parts) != 3 or parts[0] != CAMERA_HEADER_PREFIX:
            raise ValueError("invalid camera frame header")
        byte_length = int(parts[1], 10)
        checksum = int(parts[2], 16)
        if byte_length < 4 or byte_length > max_frame_bytes:
            raise ValueError("camera frame length is outside the accepted range")
        if checksum < 0 or checksum > 0xFFFFFFFF:
            raise ValueError("camera checksum is outside the accepted range")
        return byte_length, checksum
    except (TypeError, ValueError, UnicodeDecodeError) as exc:
        raise CameraFrameError(str(exc)) from exc


def _parse_checksum(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("camera checksum must be an integer")
    if isinstance(value, int):
        checksum = value
    elif isinstance(value, str):
        checksum = int(value, 16)
    else:
        raise ValueError("camera checksum must be an integer")
    if checksum < 0 or checksum > 0xFFFFFFFF:
        raise ValueError("camera checksum is outside the accepted range")
    return checksum


def parse_camera_frame_line(line, max_frame_bytes=MAX_CAMERA_FRAME_BYTES):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        if not isinstance(text, str):
            raise TypeError("camera frame line must be bytes or str")

        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise TypeError("camera frame payload must be an object")
        if payload.get("type") != "camera_frame":
            raise ValueError("camera frame payload type must be 'camera_frame'")
        if payload.get("encoding") != "jpeg-base64":
            raise ValueError("camera frame encoding must be 'jpeg-base64'")

        image_text = payload.get("image")
        if not isinstance(image_text, str) or not image_text:
            raise ValueError("camera frame image is missing")

        frame = base64.b64decode(image_text.encode("ascii"), validate=True)
        byte_length = payload.get("byte_length")
        if byte_length is not None:
            if (
                isinstance(byte_length, bool)
                or not isinstance(byte_length, int)
                or byte_length != len(frame)
            ):
                raise ValueError("camera frame byte length mismatch")

        return validate_camera_frame(
            frame,
            expected_checksum=_parse_checksum(payload.get("checksum")),
            max_frame_bytes=max_frame_bytes,
        )
    except (
        TypeError,
        ValueError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        binascii.Error,
    ) as exc:
        raise CameraFrameError(str(exc)) from exc


def validate_camera_frame(
    data, expected_checksum=None, max_frame_bytes=MAX_CAMERA_FRAME_BYTES
):
    frame = bytes(data)
    if len(frame) < 4 or len(frame) > max_frame_bytes:
        raise CameraFrameError("camera frame length is outside the accepted range")
    if not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
        raise CameraFrameError("camera frame does not contain valid JPEG markers")
    if expected_checksum is not None and frame_checksum(frame) != expected_checksum:
        raise CameraFrameError("camera frame checksum mismatch")
    return frame


def detect_jpeg_dimensions(data):
    frame = bytes(data)
    index = 2
    while index + 9 < len(frame):
        if frame[index] != 0xFF:
            index += 1
            continue
        marker = frame[index + 1]
        index += 2
        while marker == 0xFF and index < len(frame):
            marker = frame[index]
            index += 1
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            continue
        if index + 2 > len(frame):
            return None, None
        segment_length = int.from_bytes(frame[index:index + 2], "big")
        if segment_length < 2 or index + segment_length > len(frame):
            return None, None
        if marker in {
            0xC0, 0xC1, 0xC2, 0xC3,
            0xC5, 0xC6, 0xC7,
            0xC9, 0xCA, 0xCB,
            0xCD, 0xCE, 0xCF,
        }:
            if segment_length < 7:
                return None, None
            height = int.from_bytes(frame[index + 3:index + 5], "big")
            width = int.from_bytes(frame[index + 5:index + 7], "big")
            return width or None, height or None
        index += segment_length
    return None, None


class CameraFrameStore:
    def __init__(
        self,
        max_frame_bytes=MAX_CAMERA_FRAME_BYTES,
        clock=time.monotonic,
        stale_after_seconds=3.0,
        fps_window=5,
    ):
        self.max_frame_bytes = max_frame_bytes
        self._clock = clock
        self._stale_after_seconds = float(stale_after_seconds)
        self._intervals = deque(maxlen=max(1, int(fps_window)))
        self._lock = threading.RLock()
        self._frame = None
        self._sequence = 0
        self._received_at = None
        self._received_monotonic = None
        self._error = None
        self._width = None
        self._height = None

    def update(self, data):
        frame = validate_camera_frame(data, max_frame_bytes=self.max_frame_bytes)
        width, height = detect_jpeg_dimensions(frame)
        with self._lock:
            now = self._clock()
            if self._received_monotonic is not None:
                self._intervals.append(now - self._received_monotonic)
            self._frame = frame
            self._sequence += 1
            self._received_at = datetime.now().isoformat(timespec="seconds")
            self._received_monotonic = now
            self._error = None
            self._width = width
            self._height = height
            return self._status_locked(now)

    def record_error(self, message):
        with self._lock:
            self._error = str(message)

    def get_frame(self):
        with self._lock:
            if self._frame is None:
                return None
            return self._frame, self._sequence

    def status(self):
        with self._lock:
            return self._status_locked(self._clock())

    def _status_locked(self, now):
        average_interval = (
            sum(self._intervals) / len(self._intervals) if self._intervals else None
        )
        age = (
            now - self._received_monotonic
            if self._received_monotonic is not None
            else None
        )
        status = {
            "available": self._frame is not None,
            "sequence": self._sequence,
            "received_at": self._received_at,
            "byte_size": len(self._frame) if self._frame is not None else 0,
            "width": self._width,
            "height": self._height,
            "resolution": (
                f"{self._width} x {self._height}"
                if self._width and self._height
                else None
            ),
            "fps": (
                round(1.0 / average_interval, 2)
                if average_interval and average_interval > 0
                else 0.0
            ),
            "frame_interval_ms": (
                round(average_interval * 1000)
                if average_interval is not None
                else None
            ),
            "stale": bool(age is not None and age > self._stale_after_seconds),
            "error": self._error,
        }
        return status
