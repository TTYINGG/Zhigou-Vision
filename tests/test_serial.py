import app as app_module
import threading
import pytest

from app import (
    SerialSnapshotReader,
    create_app,
    parse_heartbeat_line,
    parse_qr_event_line,
    parse_scan_event_line,
    parse_snapshot_line,
    parse_wifi_status_line,
    serial,
)
from camera_frames import CameraFrameStore, frame_checksum


@pytest.fixture(autouse=True)
def clear_active_serial_reader():
    cleanup = getattr(app_module, "_cleanup_active_serial_reader", None)
    if cleanup is not None:
        cleanup()
    yield
    cleanup = getattr(app_module, "_cleanup_active_serial_reader", None)
    if cleanup is not None:
        cleanup()
    assert getattr(app_module, "_active_serial_reader", None) is None


def test_parse_snapshot_line_accepts_valid_json():
    assert parse_snapshot_line(b'{"type":"snapshot","items":{"apple":2}}\r\n') == {"apple": 2}


@pytest.mark.parametrize(
    "line",
    [
        b"debug timing: 32ms\n",
        b'{"type":"event","items":{}}\n',
        b'{"type":"snapshot","items":{"apple":-1}}\n',
        b'{"type":"snapshot","items":{"apple":true}}\n',
        b'{"type":"snapshot","items":{"":1}}\n',
    ],
)
def test_parse_snapshot_line_rejects_invalid_input(line):
    with pytest.raises(ValueError):
        parse_snapshot_line(line)


def test_parse_heartbeat_line_accepts_typed_payload():
    assert parse_heartbeat_line(
        b'{"type":"heartbeat","uptime_ms":120000,"inference_ok":true,"camera_enabled":true,"qr_enabled":false}\n'
    ) == {
        "uptime_ms": 120000,
        "inference_ok": True,
        "camera_enabled": True,
        "qr_enabled": False,
    }


def test_parse_heartbeat_line_accepts_optional_wifi_status():
    assert parse_heartbeat_line(
        b'{"type":"heartbeat","uptime_ms":120000,"inference_ok":true,'
        b'"camera_enabled":true,"qr_enabled":false,'
        b'"wifi_connected":true,"wifi_ip":"172.20.10.2",'
        b'"wifi_status":true,"wifi_error":null}\n'
    ) == {
        "uptime_ms": 120000,
        "inference_ok": True,
        "camera_enabled": True,
        "qr_enabled": False,
        "wifi_connected": True,
        "wifi_ip": "172.20.10.2",
        "wifi_status": True,
        "wifi_error": None,
    }


def test_parse_heartbeat_line_accepts_optional_video_timing_metrics():
    assert parse_heartbeat_line(
        b'{"type":"heartbeat","uptime_ms":120000,"inference_ok":true,'
        b'"camera_enabled":true,"qr_enabled":false,"video_metrics":{'
        b'"loop_ms":341,"frame_get_ms":8,"inference_ms":220,'
        b'"jpeg_encode_ms":110,"display_ms":3,"active_fps":15,'
        b'"target_fps":20,"sent_frames":331}}\n'
    ) == {
        "uptime_ms": 120000,
        "inference_ok": True,
        "camera_enabled": True,
        "qr_enabled": False,
        "video_metrics": {
            "loop_ms": 341,
            "frame_get_ms": 8,
            "inference_ms": 220,
            "jpeg_encode_ms": 110,
            "display_ms": 3,
            "active_fps": 15,
            "target_fps": 20,
            "sent_frames": 331,
        },
    }


def test_parse_wifi_status_line_accepts_connection_payload():
    assert parse_wifi_status_line(
        b'{"type":"wifi_status","connected":true,"ifconfig":["172.20.10.2","255.255.255.240","172.20.10.1","172.20.10.1"],"status":3,"error":null}\n'
    ) == {
        "connected": True,
        "ifconfig": ["172.20.10.2", "255.255.255.240", "172.20.10.1", "172.20.10.1"],
        "status": 3,
        "error": None,
    }


def test_parse_wifi_status_line_accepts_canmv_boolean_status():
    payload = parse_wifi_status_line(
        b'{"type":"wifi_status","connected":true,'
        b'"ifconfig":["172.20.10.2","255.255.255.240","172.20.10.1","172.20.10.1"],'
        b'"status":true,"error":null}\n'
    )

    assert payload["connected"] is True
    assert payload["status"] is True


@pytest.mark.parametrize(
    "line",
    [
        b'{"type":"wifi_status","connected":"yes"}\n',
        b'{"type":"wifi_status","connected":true,"ifconfig":"172.20.10.2"}\n',
        b'{"type":"wifi_status","connected":false,"status":"bad"}\n',
    ],
)
def test_parse_wifi_status_line_rejects_invalid_payloads(line):
    with pytest.raises(ValueError):
        parse_wifi_status_line(line)


def test_parse_qr_event_line_accepts_scanner_payload():
    assert parse_qr_event_line(
        b'{"type":"qr_event","payload":"SCART:9001"}\n'
    ) == "SCART:9001"


@pytest.mark.parametrize(
    "line",
    [
        b'{"type":"qr_event"}\n',
        b'{"type":"qr_event","payload":9001}\n',
        b'{"type":"snapshot","payload":"SCART:9001"}\n',
    ],
)
def test_parse_qr_event_line_rejects_invalid_messages(line):
    with pytest.raises(ValueError):
        parse_qr_event_line(line)


class FakeRuntime:
    def __init__(self):
        self.snapshots = []
        self.heartbeats = []
        self.qr_events = []
        self.scan_events = []
        self.wifi_statuses = []
        self.qr_errors = []
        self.device_updates = []

    def process_snapshot(self, items, source="serial", port=None):
        self.snapshots.append((items, source, port))

    def process_heartbeat(self, payload, port):
        self.heartbeats.append((payload, port))

    def process_qr_event(self, payload, port=None):
        self.qr_events.append((payload, port))

    def process_scan_event(self, payload, source="serial", port=None):
        self.scan_events.append((payload, source, port))

    def process_wifi_status(self, payload, port=None):
        self.wifi_statuses.append((payload, port))

    def record_qr_error(self, message):
        self.qr_errors.append(message)

    def update_device(self, **values):
        self.device_updates.append(values)


class ScriptedConnection:
    def __init__(self, script):
        self._script = iter(script)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def readline(self):
        action = next(self._script)
        if isinstance(action, BaseException):
            raise action
        return action


class IdleConnection:
    def __init__(self, stop_event):
        self._stop_event = stop_event

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def readline(self):
        self._stop_event.wait(0.01)
        return b""


class ScriptedThenIdleConnection:
    def __init__(self, script, stop_event):
        self._script = iter(script)
        self._stop_event = stop_event

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def readline(self):
        try:
            action = next(self._script)
        except StopIteration:
            self._stop_event.wait(0.01)
            return b""
        if isinstance(action, BaseException):
            raise action
        return action


class BlockingConnection:
    def __init__(self):
        self.entered = threading.Event()
        self.closed = threading.Event()
        self.close_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def readline(self):
        self.entered.set()
        self.closed.wait()
        return b""

    def close(self):
        self.close_calls += 1
        self.closed.set()


class MixedProtocolConnection:
    def __init__(self, lines, chunks, stop_event=None):
        self.lines = list(lines)
        self.chunks = list(chunks)
        self.stop_event = stop_event

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def readline(self):
        if self.lines:
            item = self.lines.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self.stop_event is not None:
            self.stop_event.set()
        return b""

    def read(self, size):
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if len(chunk) <= size:
            return chunk
        self.chunks.insert(0, chunk[size:])
        return chunk[:size]

    def close(self):
        return None


def wait_until(predicate, timeout=2.0):
    deadline = __import__("time").monotonic() + timeout
    while __import__("time").monotonic() < deadline:
        if predicate():
            return True
        __import__("time").sleep(0.01)
    return predicate()


def test_explicit_serial_port_has_priority():
    reader = SerialSnapshotReader(FakeRuntime(), port="COM9")
    assert reader._candidate_ports() == ["COM9"]


def test_auto_serial_ports_are_sorted(monkeypatch):
    monkeypatch.setattr(
        "app.list_ports.comports",
        lambda: [type("Port", (), {"device": "COM7"})(), type("Port", (), {"device": "COM3"})()],
    )
    reader = SerialSnapshotReader(FakeRuntime())
    assert reader._candidate_ports() == ["COM3", "COM7"]


def test_reader_ignores_debug_lines_updates_device_and_reconnects():
    runtime = FakeRuntime()
    connections = [
        ScriptedConnection(
            [
                b"debug timing: 32ms\n",
                b'{"type":"snapshot","items":{"apple":2}}\n',
                serial.SerialException("device read failed"),
            ]
        )
    ]
    factory_calls = []

    def serial_factory(port, baudrate, timeout=1):
        factory_calls.append((port, baudrate, timeout))
        if connections:
            return connections.pop(0)
        return IdleConnection(reader.stop_event)

    reader = SerialSnapshotReader(
        runtime,
        port="COM4",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
    )

    reader.start()
    try:
        assert wait_until(lambda: len(factory_calls) >= 2)
        assert runtime.snapshots == [({"apple": 2}, "serial", "COM4")]
        assert any(update.get("connected") is True and update.get("port") == "COM4" for update in runtime.device_updates)
        disconnected = [update for update in runtime.device_updates if update.get("connected") is False]
        assert disconnected
        assert disconnected[-1]["port"] is None
        assert "device read failed" in disconnected[-1]["error"]
    finally:
        reader.stop()

    assert not reader._thread.is_alive()


def test_serial_heartbeat_marks_open_device_responsive():
    runtime = FakeRuntime()
    line = (
        b'{"type":"heartbeat","uptime_ms":1,"inference_ok":true,'
        b'"camera_enabled":true,"qr_enabled":true}\n'
    )
    reader = SerialSnapshotReader(runtime, port="COM8", reconnect_delay=0.01)
    connection = ScriptedThenIdleConnection([line], reader.stop_event)
    reader.serial_factory = lambda *args, **kwargs: connection

    reader.start()
    try:
        assert wait_until(lambda: runtime.heartbeats)
        assert runtime.heartbeats[0] == (
            {
                "uptime_ms": 1,
                "inference_ok": True,
                "camera_enabled": True,
                "qr_enabled": True,
            },
            "COM8",
        )
    finally:
        reader.stop()


def test_serial_reader_routes_wifi_status_without_changing_usb_health():
    runtime = FakeRuntime()
    line = (
        b'{"type":"wifi_status","connected":true,'
        b'"ifconfig":["172.20.10.2","255.255.255.240","172.20.10.1","172.20.10.1"],'
        b'"status":3,"error":null}\n'
    )
    reader = SerialSnapshotReader(runtime, port="COM8", reconnect_delay=0.01)
    connection = ScriptedThenIdleConnection([line], reader.stop_event)
    reader.serial_factory = lambda *args, **kwargs: connection

    reader.start()
    try:
        assert wait_until(lambda: runtime.wifi_statuses)
        assert runtime.wifi_statuses == [
            (
                {
                    "connected": True,
                    "ifconfig": [
                        "172.20.10.2",
                        "255.255.255.240",
                        "172.20.10.1",
                        "172.20.10.1",
                    ],
                    "status": 3,
                    "error": None,
                },
                "COM8",
            )
        ]
    finally:
        reader.stop()


def test_serial_reader_routes_qr_event_to_runtime():
    runtime = FakeRuntime()
    line = b'{"type":"qr_event","payload":"SCART:9001"}\n'
    reader = SerialSnapshotReader(runtime, port="COM9", reconnect_delay=0.01)
    connection = ScriptedThenIdleConnection([line], reader.stop_event)
    reader.serial_factory = lambda *args, **kwargs: connection

    reader.start()
    try:
        assert wait_until(lambda: runtime.qr_events)
        assert runtime.qr_events == [("SCART:9001", "COM9")]
    finally:
        reader.stop()


def test_parse_scan_event_line_accepts_typed_payload():
    assert parse_scan_event_line(
        b'{"type":"scan_event","label":"apple","event_id":"event-001","confidence":0.91}\n'
    ) == {
        "label": "apple",
        "event_id": "event-001",
        "confidence": 0.91,
    }


@pytest.mark.parametrize(
    "line",
    [
        b'{"type":"scan_event","event_id":"event-001"}\n',
        b'{"type":"scan_event","label":"apple"}\n',
        b'{"type":"scan_event","label":"apple","event_id":"event-001","confidence":true}\n',
        b'{"type":"scan_event","label":"apple","event_id":"event-001","confidence":1.5}\n',
    ],
)
def test_parse_scan_event_line_rejects_invalid_messages(line):
    with pytest.raises(ValueError):
        parse_scan_event_line(line)


def test_serial_reader_routes_scan_event_to_runtime():
    runtime = FakeRuntime()
    line = b'{"type":"scan_event","label":"apple","event_id":"event-001"}\n'
    reader = SerialSnapshotReader(runtime, port="COM12", reconnect_delay=0.01)
    connection = ScriptedThenIdleConnection([line], reader.stop_event)
    reader.serial_factory = lambda *args, **kwargs: connection

    reader.start()
    try:
        assert wait_until(lambda: runtime.scan_events)
        assert runtime.scan_events == [
            (
                {"label": "apple", "event_id": "event-001", "confidence": None},
                "serial",
                "COM12",
            )
        ]
    finally:
        reader.stop()


def test_reader_reports_port_open_failure_with_port_and_error():
    runtime = FakeRuntime()

    def serial_factory(port, baudrate, timeout=1):
        raise serial.SerialException("COM3 is unavailable")

    reader = SerialSnapshotReader(
        runtime,
        port="COM3",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
    )

    reader.start()
    try:
        assert wait_until(
            lambda: any(
                update.get("connected") is False
                and update.get("port") == "COM3"
                and "COM3 is unavailable" in update.get("error", "")
                for update in runtime.device_updates
            )
        )
    finally:
        reader.stop()


def test_reader_recovers_when_runtime_processing_fails_once():
    class FlakyRuntime(FakeRuntime):
        def __init__(self):
            super().__init__()
            self.process_calls = 0

        def process_snapshot(self, items, source="serial", port=None):
            self.process_calls += 1
            if self.process_calls == 1:
                raise RuntimeError("temporary processing failure")
            super().process_snapshot(items, source=source, port=port)

    runtime = FlakyRuntime()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return ScriptedThenIdleConnection(
            [
                b'{"type":"snapshot","items":{"apple":1}}\n',
                b'{"type":"snapshot","items":{"banana":2}}\n',
            ],
            reader.stop_event,
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM5",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
    )

    reader.start()
    try:
        assert wait_until(lambda: runtime.snapshots == [({"banana": 2}, "serial", "COM5")])
        assert reader._thread.is_alive()
        processing_errors = [
            update.get("error")
            for update in runtime.device_updates
            if isinstance(update.get("error"), str)
        ]
        assert any(
            "processing" in error.lower() and "temporary processing failure" in error
            for error in processing_errors
        )
    finally:
        reader.stop()

    assert runtime.process_calls == 2
    assert not reader._thread.is_alive()


def test_stop_closes_active_connection_and_waits_for_thread_exit():
    runtime = FakeRuntime()
    connection = BlockingConnection()

    reader = SerialSnapshotReader(
        runtime,
        port="COM8",
        reconnect_delay=0.01,
        serial_factory=lambda port, baudrate, timeout=1: connection,
    )

    reader.start()
    assert connection.entered.wait(timeout=2.0)

    reader.stop()

    assert connection.close_calls == 1
    assert not reader._thread.is_alive()


def test_stop_marks_the_closed_serial_device_offline():
    runtime = FakeRuntime()
    connection = BlockingConnection()
    reader = SerialSnapshotReader(
        runtime,
        port="COM8",
        reconnect_delay=0.01,
        serial_factory=lambda port, baudrate, timeout=1: connection,
    )

    reader.start()
    assert connection.entered.wait(timeout=2.0)
    assert wait_until(
        lambda: any(
            update.get("connected") is True and update.get("port") == "COM8"
            for update in runtime.device_updates
        )
    )

    reader.stop()

    assert runtime.device_updates[-1] == {
        "connected": False,
        "port": None,
        "error": None,
    }


def test_reader_status_exposes_configuration_and_lifecycle():
    reader = SerialSnapshotReader(FakeRuntime(), port="COM8", baudrate=115200)

    assert reader.status() == {
        "enabled": True,
        "configured_port": "COM8",
        "baudrate": 115200,
        "running": False,
        "active_port": None,
    }


def test_reader_reports_port_enumeration_failure_without_dying():
    runtime = FakeRuntime()
    calls = 0

    def failing_port_provider():
        nonlocal calls
        calls += 1
        raise OSError("serial enumeration failed")

    reader = SerialSnapshotReader(
        runtime,
        reconnect_delay=0.01,
        list_ports_provider=failing_port_provider,
    )

    reader.start()
    try:
        assert wait_until(
            lambda: any(
                "serial port discovery failed" in update.get("error", "")
                for update in runtime.device_updates
            )
        )
        assert calls >= 1
        assert reader._thread.is_alive()
    finally:
        reader.stop()


def test_reader_parses_fragmented_camera_frame_then_json_snapshot():
    jpeg = b"\xff\xd8part-one\npart-two\xff\xd9"
    checksum = frame_checksum(jpeg)
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                f"SCIMG/1 {len(jpeg)} {checksum:08x}\n".encode("ascii"),
                b'{"type":"snapshot","items":{"book":1}}\n',
            ],
            [jpeg[:3], jpeg[3:11], jpeg[11:]],
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM4",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["sequence"] == 1)
        assert wait_until(lambda: runtime.snapshots == [({"book": 1}, "serial", "COM4")])
        assert store.get_frame() == (jpeg, 1)
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()


def test_reader_parses_base64_json_camera_frame_then_snapshot():
    jpeg = b"\xff\xd8json-frame\xff\xd9"
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                (
                    b'{"type":"camera_frame","encoding":"jpeg-base64",'
                    + f'"byte_length":{len(jpeg)},"checksum":{frame_checksum(jpeg)},'.encode(
                        "ascii"
                    )
                    + b'"image":"/9hqc29uLWZyYW1l/9k="}\n'
                ),
                b'{"type":"snapshot","items":{"book":1}}\n',
            ],
            [],
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM9",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["sequence"] == 1)
        assert wait_until(lambda: runtime.snapshots == [({"book": 1}, "serial", "COM9")])
        assert store.get_frame() == (jpeg, 1)
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()


def test_reader_parses_base64_json_camera_frame_when_type_is_not_first():
    jpeg = b"\xff\xd8unordered-json-frame\xff\xd9"
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                (
                    b'{"encoding":"jpeg-base64",'
                    + f'"byte_length":{len(jpeg)},"checksum":{frame_checksum(jpeg)},'.encode(
                        "ascii"
                    )
                    + b'"image":"/9h1bm9yZGVyZWQtanNvbi1mcmFtZf/Z",'
                    + b'"type":"camera_frame"}\n'
                ),
                b'{"type":"snapshot","items":{"book":1}}\n',
            ],
            [],
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM10",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["sequence"] == 1)
        assert wait_until(lambda: runtime.snapshots == [({"book": 1}, "serial", "COM10")])
        assert store.get_frame() == (jpeg, 1)
    finally:
        reader.stop()


def test_bad_camera_checksum_reconnects_before_more_lines_are_processed():
    jpeg = b"\xff\xd8bad-checksum\xff\xd9"
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None
    factory_calls = []

    def serial_factory(port, baudrate, timeout=1):
        factory_calls.append((port, baudrate, timeout))
        if len(factory_calls) > 1:
            return IdleConnection(reader.stop_event)
        return MixedProtocolConnection(
            [
                f"SCIMG/1 {len(jpeg)} 00000000\n".encode("ascii"),
                b'{"type":"snapshot","items":{"apple":1}}\n',
            ],
            [jpeg],
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM6",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["error"] is not None)
        assert store.status()["available"] is False
        assert wait_until(
            lambda: any(update.get("connected") is False for update in runtime.device_updates)
        )
        assert wait_until(lambda: len(factory_calls) >= 2)
        assert runtime.snapshots == []
    finally:
        reader.stop()


def test_camera_error_line_updates_only_camera_status():
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None

    def serial_factory(port, baudrate, timeout=1):
        return MixedProtocolConnection(
            [
                b'{"type":"camera_error","message":"JPEG encode failed"}\n',
                b'{"type":"snapshot","items":{"book":1}}\n',
            ],
            [],
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM8",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
    )
    reader.start()
    try:
        assert wait_until(lambda: store.status()["error"] == "JPEG encode failed")
        assert wait_until(lambda: runtime.snapshots == [({"book": 1}, "serial", "COM8")])
        assert not any(update.get("connected") is False for update in runtime.device_updates)
    finally:
        reader.stop()


def test_truncated_camera_frame_reconnects_after_read_timeout():
    expected_length = 24
    runtime = FakeRuntime()
    store = CameraFrameStore()
    reader = None
    factory_calls = []

    def serial_factory(port, baudrate, timeout=1):
        factory_calls.append((port, baudrate, timeout))
        if len(factory_calls) > 1:
            return IdleConnection(reader.stop_event)
        return MixedProtocolConnection(
            [f"SCIMG/1 {expected_length} 00000000\n".encode("ascii")],
            [b"\xff\xd8short"],
        )

    reader = SerialSnapshotReader(
        runtime,
        port="COM7",
        reconnect_delay=0.01,
        serial_factory=serial_factory,
        camera_store=store,
        frame_read_timeout=0.01,
    )
    reader.start()
    try:
        assert wait_until(lambda: "timed out" in (store.status()["error"] or ""))
        assert wait_until(
            lambda: any(update.get("connected") is False for update in runtime.device_updates)
        )
        assert wait_until(lambda: len(factory_calls) >= 2)
    finally:
        reader.stop()


def test_corrupt_binary_frame_closes_connection_before_parsing_more_lines():
    runtime = FakeRuntime()
    reader = SerialSnapshotReader(runtime, port="COM8", reconnect_delay=0.01)
    factory_calls = []
    connection = MixedProtocolConnection(
        lines=[b"SCIMG/1 8 00000000\n", b'{"type":"snapshot","items":{"apple":1}}\n'],
        chunks=[b"notjpeg!"],
    )
    connections = [connection]

    def serial_factory(port, baudrate, timeout=1):
        factory_calls.append((port, baudrate, timeout))
        if connections:
            return connections.pop(0)
        return IdleConnection(reader.stop_event)

    reader.serial_factory = serial_factory

    reader.start()
    try:
        assert wait_until(
            lambda: any(update.get("connected") is False for update in runtime.device_updates)
        )
        assert wait_until(lambda: len(factory_calls) >= 2)
        assert runtime.snapshots == []
    finally:
        reader.stop()


def test_create_app_starts_serial_reader_from_environment(monkeypatch, tmp_path):
    captured = {}

    class FakeReader:
        def __init__(
            self,
            runtime,
            port=None,
            baudrate=115200,
            reconnect_delay=2.0,
            serial_factory=None,
            list_ports_provider=None,
            camera_store=None,
        ):
            captured["runtime"] = runtime
            captured["port"] = port
            captured["baudrate"] = baudrate
            captured["reconnect_delay"] = reconnect_delay
            captured["serial_factory"] = serial_factory
            captured["list_ports_provider"] = list_ports_provider
            captured["camera_store"] = camera_store

        def start(self):
            captured["started"] = captured.get("started", 0) + 1

        def stop(self):
            captured["stopped"] = captured.get("stopped", 0) + 1

    monkeypatch.setenv("SERIAL_PORT", "COM12")
    monkeypatch.setenv("SERIAL_BAUDRATE", "57600")
    monkeypatch.setattr("app.SerialSnapshotReader", FakeReader)

    app = create_app(tmp_path / "cart.db", start_serial=True)

    assert captured["runtime"] is app.extensions["cart_runtime"]
    assert captured["port"] == "COM12"
    assert captured["baudrate"] == 57600
    assert captured["camera_store"] is app.extensions["camera_store"]
    assert captured["started"] == 1
    assert isinstance(app.extensions["serial_reader"], FakeReader)


def test_create_app_replaces_prior_active_serial_reader(monkeypatch, tmp_path):
    class FakeReader:
        def __init__(
            self,
            runtime,
            port=None,
            baudrate=115200,
            reconnect_delay=2.0,
            serial_factory=None,
            list_ports_provider=None,
            camera_store=None,
        ):
            self.runtime = runtime
            self.port = port
            self.baudrate = baudrate
            self.reconnect_delay = reconnect_delay
            self.serial_factory = serial_factory
            self.list_ports_provider = list_ports_provider
            self.camera_store = camera_store
            self.started = 0
            self.stopped = 0

        def start(self):
            self.started += 1

        def stop(self):
            self.stopped += 1

    monkeypatch.setattr(app_module, "SerialSnapshotReader", FakeReader)
    monkeypatch.setenv("SERIAL_PORT", "COM21")
    monkeypatch.setenv("SERIAL_BAUDRATE", "38400")

    first_app = create_app(tmp_path / "first.db", start_serial=True)
    first_reader = first_app.extensions["serial_reader"]

    second_app = create_app(tmp_path / "second.db", start_serial=True)
    second_reader = second_app.extensions["serial_reader"]

    assert first_reader is not second_reader
    assert first_reader.started == 1
    assert first_reader.stopped == 1
    assert second_reader.started == 1
    assert second_reader.stopped == 0
    assert app_module._active_serial_reader is second_reader

    app_module._cleanup_active_serial_reader()

    assert second_reader.stopped == 1
    assert app_module._active_serial_reader is None


def test_create_app_does_not_start_replacement_when_previous_stop_fails(monkeypatch, tmp_path):
    created = []

    class PreviousReader:
        def __init__(self):
            self.stop_calls = 0

        def stop(self):
            self.stop_calls += 1
            raise RuntimeError("serial reader thread did not stop")

    class ReplacementReader:
        def __init__(
            self,
            runtime,
            port=None,
            baudrate=115200,
            reconnect_delay=2.0,
            serial_factory=None,
            list_ports_provider=None,
            camera_store=None,
        ):
            self.started = 0
            self.camera_store = camera_store
            created.append(self)

        def start(self):
            self.started += 1

        def stop(self):
            return None

    previous = PreviousReader()
    monkeypatch.setattr(app_module, "SerialSnapshotReader", ReplacementReader)
    monkeypatch.setenv("SERIAL_PORT", "COM31")
    monkeypatch.setenv("SERIAL_BAUDRATE", "57600")

    with app_module._serial_reader_lock:
        app_module._active_serial_reader = previous

    with pytest.raises(RuntimeError, match="did not stop"):
        create_app(tmp_path / "cart.db", start_serial=True)

    assert previous.stop_calls == 1
    assert len(created) == 1
    assert created[0].started == 0
    assert app_module._active_serial_reader is previous

    with app_module._serial_reader_lock:
        app_module._active_serial_reader = None


def test_create_app_clears_owner_when_replacement_start_fails(monkeypatch, tmp_path):
    created = []

    class PreviousReader:
        def __init__(self):
            self.stop_calls = 0

        def stop(self):
            self.stop_calls += 1

    class ReplacementReader:
        def __init__(
            self,
            runtime,
            port=None,
            baudrate=115200,
            reconnect_delay=2.0,
            serial_factory=None,
            list_ports_provider=None,
            camera_store=None,
        ):
            self.started = 0
            self.camera_store = camera_store
            created.append(self)

        def start(self):
            self.started += 1
            raise RuntimeError("replacement start failed")

        def stop(self):
            return None

    previous = PreviousReader()
    monkeypatch.setattr(app_module, "SerialSnapshotReader", ReplacementReader)
    monkeypatch.setenv("SERIAL_PORT", "COM32")
    monkeypatch.setenv("SERIAL_BAUDRATE", "57600")

    with app_module._serial_reader_lock:
        app_module._active_serial_reader = previous

    with pytest.raises(RuntimeError, match="replacement start failed"):
        create_app(tmp_path / "cart.db", start_serial=True)

    assert previous.stop_calls == 1
    assert len(created) == 1
    assert created[0].started == 1
    assert app_module._active_serial_reader is None
