import pytest

from zhigou.infrastructure.camera_frames import (
    MAX_CAMERA_FRAME_BYTES,
    CameraFrameError,
    CameraFrameStore,
    frame_checksum,
    parse_camera_frame_line,
    parse_camera_header,
    validate_camera_frame,
)


JPEG = b"\xff\xd8camera-frame\x00\x0a\xff\xd9"
JPEG_320_240 = (
    b"\xff\xd8"
    b"\xff\xe0\x00\x04xx"
    b"\xff\xc0\x00\x11\x08\x00\xf0\x01\x40\x03\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    b"\xff\xd9"
)


class FakeClock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value


def test_header_and_jpeg_validation_accept_a_valid_frame():
    checksum = frame_checksum(JPEG)
    assert parse_camera_header(f"SCIMG/1 {len(JPEG)} {checksum:08x}\n") == (
        len(JPEG),
        checksum,
    )
    assert validate_camera_frame(JPEG, checksum) == JPEG


def test_host_accepts_frames_up_to_the_device_128_kib_limit():
    frame = b"\xff\xd8" + b"x" * (128 * 1024 - 4) + b"\xff\xd9"

    assert len(frame) > 96 * 1024
    assert len(frame) == 128 * 1024
    assert MAX_CAMERA_FRAME_BYTES == 128 * 1024
    assert validate_camera_frame(frame) == frame


def test_base64_json_camera_frame_line_accepts_a_valid_frame():
    line = (
        '{"type":"camera_frame","encoding":"jpeg-base64",'
        f'"byte_length":{len(JPEG)},"checksum":{frame_checksum(JPEG)},'
        '"image":"/9hjYW1lcmEtZnJhbWUACv/Z"}\n'
    )

    assert parse_camera_frame_line(line) == JPEG


@pytest.mark.parametrize(
    "line",
    [
        b'{"type":"camera_frame","encoding":"raw","image":"aaaa"}\n',
        b'{"type":"camera_frame","encoding":"jpeg-base64","image":"not base64"}\n',
        b'{"type":"camera_frame","encoding":"jpeg-base64","byte_length":99,"image":"/9g="}\n',
    ],
)
def test_base64_json_camera_frame_line_rejects_invalid_frames(line):
    with pytest.raises(CameraFrameError):
        parse_camera_frame_line(line)


@pytest.mark.parametrize(
    "line",
    [b"SCIMG/2 12 00000000\n", b"SCIMG/1 nope 00000000\n", b"SCIMG/1 131073 0\n"],
)
def test_header_rejects_invalid_or_oversized_frames(line):
    with pytest.raises(CameraFrameError):
        parse_camera_header(line)


def test_validation_rejects_bad_checksum_and_bad_jpeg_markers():
    with pytest.raises(CameraFrameError, match="checksum"):
        validate_camera_frame(JPEG, frame_checksum(JPEG) + 1)
    with pytest.raises(CameraFrameError, match="JPEG"):
        validate_camera_frame(b"not-a-jpeg")


def test_store_keeps_latest_frame_and_error_is_separate():
    store = CameraFrameStore()
    assert store.get_frame() is None
    assert store.status() == {
        "available": False,
        "sequence": 0,
        "received_at": None,
        "byte_size": 0,
        "width": None,
        "height": None,
        "resolution": None,
        "fps": 0.0,
        "frame_interval_ms": None,
        "stale": False,
        "error": None,
    }

    first = store.update(JPEG)
    assert first["sequence"] == 1
    assert first["available"] is True
    assert store.get_frame() == (JPEG, 1)

    store.record_error("checksum mismatch")
    status = store.status()
    assert status["available"] is True
    assert status["sequence"] == 1
    assert status["error"] == "checksum mismatch"


def test_store_reports_detected_jpeg_dimensions():
    store = CameraFrameStore()

    status = store.update(JPEG_320_240)

    assert status["width"] == 320
    assert status["height"] == 240
    assert status["resolution"] == "320 x 240"


def test_camera_store_reports_rolling_fps_and_staleness():
    clock = FakeClock()
    store = CameraFrameStore(clock=clock, stale_after_seconds=3.0, fps_window=5)
    store.update(JPEG_320_240)
    clock.value += 1.0
    store.update(JPEG_320_240)

    live = store.status()

    assert live["fps"] == 1.0
    assert live["frame_interval_ms"] == 1000
    assert live["stale"] is False

    clock.value += 3.1

    assert store.status()["stale"] is True


def test_camera_store_keeps_only_the_latest_frame_and_bounds_fps_history():
    clock = FakeClock()
    store = CameraFrameStore(clock=clock, fps_window=3)

    for step in (0.5, 1.0, 0.5, 0.5):
        clock.value += step
        store.update(JPEG_320_240)

    assert store.get_frame() == (JPEG_320_240, 4)
    assert store.status()["fps"] == 1.5
