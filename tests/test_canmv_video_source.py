import ast
import json
import struct
import sys
import types
import zlib
from pathlib import Path

from zhigou.infrastructure.wifi_video import (
    RecordParser,
    TYPE_CONTROL,
    TYPE_CONTROL_ACK,
    TYPE_HEARTBEAT,
    TYPE_JPEG,
    encode_record,
)


ROOT = Path(__file__).parents[1]
DEVICE = ROOT / "device" / "main.py"
WIFI_CONFIG_EXAMPLE = ROOT / "device" / "wifi_config.example.py"
JPEG = b"\xff\xd8device-frame\xff\xd9"


class FakeUjson:
    @staticmethod
    def dumps(value):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=True)


class FakeUbinascii:
    @staticmethod
    def b2a_base64(value):
        import base64

        return base64.b64encode(value) + b"\n"

    @staticmethod
    def crc32(value):
        import zlib

        return zlib.crc32(value)


class FakeTime:
    def __init__(self):
        self.now_ms = 0

    def ticks_ms(self):
        return self.now_ms

    @staticmethod
    def ticks_diff(current, previous):
        return current - previous

    @staticmethod
    def ticks_add(current, delta):
        return current + delta

    def time(self):
        return self.now_ms / 1000.0

    def sleep(self, seconds):
        self.now_ms += int(seconds * 1000)

    def advance(self, milliseconds):
        self.now_ms += milliseconds


class FakeStdout:
    def flush(self):
        return None


class FakeSys:
    stdout = FakeStdout()


class FakeSocket:
    def __init__(self, send_limit=None, fail_send=False):
        self.send_limit = send_limit
        self.fail_send = fail_send
        self.timeout = None
        self.connected_to = None
        self.closed = False
        self.sent = bytearray()
        self.recv_chunks = []

    def settimeout(self, value):
        self.timeout = value

    def connect(self, address):
        self.connected_to = address

    def send(self, data):
        if self.fail_send:
            raise OSError("simulated send failure")
        chunk = bytes(data[: self.send_limit or len(data)])
        self.sent.extend(chunk)
        return len(chunk)

    def recv(self, size):
        if not self.recv_chunks:
            raise BlockingIOError()
        chunk = self.recv_chunks.pop(0)
        if len(chunk) <= size:
            return chunk
        self.recv_chunks.insert(0, chunk[size:])
        return chunk[:size]

    def close(self):
        self.closed = True


class ErrorSocket(FakeSocket):
    def __init__(self, *errors):
        super().__init__()
        self.errors = list(errors)

    def recv(self, size):
        if self.errors:
            raise self.errors.pop(0)
        return super().recv(size)


class WriteBeforeReadSocket(FakeSocket):
    def recv(self, size):
        if not self.sent:
            raise OSError(107, "ENOTCONN")
        return super().recv(size)


class EmptyIdleSocket(FakeSocket):
    def __init__(self, idle_value):
        super().__init__()
        self.idle_value = idle_value

    def recv(self, size):
        return self.idle_value


class SocketFactory:
    def __init__(self, *sockets):
        self.sockets = list(sockets)
        self.calls = []

    def __call__(self, host, port, timeout_ms):
        self.calls.append((host, port, timeout_ms))
        if not self.sockets:
            raise AssertionError("no fake sockets left")
        return self.sockets.pop(0)


def load_video_api():
    source = DEVICE.read_text(encoding="utf-8")
    module = ast.parse(source)
    selected = []
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name)
            and target.id.isupper()
            for target in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.FunctionDef):
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name in {
            "WifiConnectionManager",
            "WifiVideoSender",
        }:
            selected.append(node)

    namespace = {
        "json": json,
        "struct": struct,
        "ujson": FakeUjson,
        "ubinascii": FakeUbinascii,
        "time": FakeTime(),
        "sys": FakeSys(),
    }
    exec(
        compile(
            ast.Module(body=selected, type_ignores=[]),
            "main.py",
            "exec",
        ),
        namespace,
    )
    return namespace


def decode_records(raw_bytes):
    parser = RecordParser()
    return parser.feed(bytes(raw_bytes))


def parse_example_config():
    module = ast.parse(WIFI_CONFIG_EXAMPLE.read_text(encoding="utf-8"))
    assignments = {}
    for node in module.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                assignments[target.id] = ast.literal_eval(node.value)
    return assignments


def collect_logged_json_keys():
    module = ast.parse(DEVICE.read_text(encoding="utf-8"))
    keys = set()
    for call in ast.walk(module):
        if not isinstance(call, ast.Call):
            continue
        if not (
            isinstance(call.func, ast.Attribute)
            and call.func.attr == "dumps"
            and call.args
            and isinstance(call.args[0], ast.Dict)
        ):
            continue
        for key in call.args[0].keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                keys.add(key.value)
    return keys


def make_config():
    return {
        "ssid": "DemoHotspot",
        "password": "secret-value",
        "video_host": "192.168.1.100",
        "video_port": 8765,
    }


def test_device_source_keeps_required_video_channels_and_cooperative_sender_constraints():
    source = DEVICE.read_text(encoding="utf-8")

    assert "CAMERA_PREVIEW_SIZE = (640, 480)" in source
    assert "model_input_size=[224,224]" in source or "model_input_size=[224, 224]" in source
    assert "Display.ST7701" in source
    assert "class WifiVideoSender" in source
    assert "TARGET_FPS" in source
    assert "struct.Struct" not in source
    assert "_thread" not in source
    assert "Queue(" not in source
    assert "ob_det.deinit()" in source
    assert "pl.destroy()" in source


def test_device_source_avoids_micro_python_incompatible_dict_unpacking():
    module = ast.parse(DEVICE.read_text(encoding="utf-8"))

    unpacking_literals = [
        node
        for node in ast.walk(module)
        if isinstance(node, ast.Dict) and any(key is None for key in node.keys)
    ]

    assert unpacking_literals == []


def test_open_video_socket_allows_connection_handshake_before_short_poll_timeout(monkeypatch):
    namespace = load_video_api()

    class TrackingSocket(FakeSocket):
        def __init__(self):
            super().__init__()
            self.timeout_history = []

        def settimeout(self, value):
            self.timeout_history.append(value)
            super().settimeout(value)

    sock = TrackingSocket()
    monkeypatch.setitem(sys.modules, "usocket", types.SimpleNamespace(socket=lambda: sock))

    opened = namespace["open_video_socket"]("172.20.10.3", 8765, 50)

    assert opened is sock
    assert sock.connected_to == ("172.20.10.3", 8765)
    assert sock.timeout_history == [3.0, 0.05]


def test_wifi_video_sender_waits_for_k230_connection_to_settle_before_first_write():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )

    status = sender.poll(wifi_connected=True)

    assert status["stage"] == "connected"
    assert bytes(sock.sent) == b""

    clock.advance(100)
    sender.poll(wifi_connected=True)
    assert bytes(sock.sent) == b""

    clock.advance(100)
    sender.poll(wifi_connected=True)
    assert [record.record_type for record in decode_records(sock.sent)] == [
        TYPE_HEARTBEAT
    ]


def test_wifi_video_sender_can_auto_start_after_tcp_connection():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        auto_start=True,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)

    assert sender.status()["streaming"] is True
    assert sender.frame_due(clock.ticks_ms()) is True
    assert sender.submit_frame(JPEG, encode_ms=20, width=640, height=480) is True

    sender.poll(wifi_connected=True)
    records = decode_records(sock.sent)
    assert [record.record_type for record in records] == [TYPE_HEARTBEAT, TYPE_JPEG]
    assert records[-1].width == 640
    assert records[-1].height == 480


def test_socket_recv_falls_back_to_read_when_recv_is_unavailable():
    namespace = load_video_api()

    class ReadOnlySocket:
        def __init__(self):
            self.calls = []

        def read(self, size):
            self.calls.append(("read", size))
            return b"control-record"

    sock = ReadOnlySocket()

    assert namespace["socket_recv"](sock, 4096) == b"control-record"
    assert sock.calls == [("read", 4096)]


def test_socket_recv_prefers_k230_documented_recv_api_when_both_are_available():
    namespace = load_video_api()

    class DualApiSocket:
        def __init__(self):
            self.calls = []

        def recv(self, size):
            self.calls.append(("recv", size))
            return b"control-record"

        def read(self, size):
            self.calls.append(("read", size))
            return b""

    sock = DualApiSocket()

    assert namespace["socket_recv"](sock, 4096) == b"control-record"
    assert sock.calls == [("recv", 4096)]


def test_wifi_video_control_read_uses_short_timeout_and_restores_send_timeout():
    namespace = load_video_api()
    clock = FakeTime()

    class TrackingSocket(FakeSocket):
        def __init__(self):
            super().__init__()
            self.timeout_history = []

        def settimeout(self, value):
            self.timeout_history.append(value)
            super().settimeout(value)

    sock = TrackingSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )
    sender.socket = sock

    sender.receive_controls()

    assert namespace["VIDEO_CONTROL_TIMEOUT_MS"] == 1
    assert sock.timeout_history == [0.001, 0.05]


def test_wifi_video_sender_uses_one_chunk_for_normal_preview_frames():
    namespace = load_video_api()

    assert namespace["VIDEO_SEND_CHUNK_BYTES"] == 32768


def test_wifi_video_sender_schedules_next_frame_from_capture_start():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        auto_start=True,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    capture_started_ms = clock.ticks_ms()
    assert sender.submit_frame(
        JPEG,
        encode_ms=70,
        frame_started_ms=capture_started_ms,
    ) is True
    clock.advance(70)
    sender.poll(wifi_connected=True)

    assert sender.next_frame_ms == capture_started_ms + 100


def test_socket_send_prefers_k230_documented_write_api_when_both_are_available():
    namespace = load_video_api()

    class DualApiSocket:
        def __init__(self):
            self.calls = []

        def write(self, data):
            self.calls.append(("write", bytes(data)))
            return len(data)

        def send(self, data):
            self.calls.append(("send", bytes(data)))
            raise OSError("send should not be used when write is available")

    sock = DualApiSocket()

    assert namespace["socket_send"](sock, b"heartbeat") == len(b"heartbeat")
    assert sock.calls == [("write", b"heartbeat")]


def test_wifi_config_example_declares_private_placeholders_and_video_endpoint():
    assert parse_example_config() == {
        "WIFI_SSID": "your-hotspot",
        "WIFI_PASSWORD": "your-password",
        "VIDEO_HOST": "192.168.1.100",
        "VIDEO_PORT": 8765,
    }


def test_device_json_logs_never_include_password_fields():
    logged_keys = collect_logged_json_keys()

    assert "password" not in logged_keys
    assert "wifi_password" not in logged_keys


def test_load_wifi_credentials_returns_private_video_config_dict(tmp_path):
    namespace = load_video_api()
    config = tmp_path / "wifi_config.py"
    config.write_text(
        '\n'.join(
            [
                'WIFI_SSID = "DemoHotspot"',
                'WIFI_PASSWORD = "secret-value"',
                'VIDEO_HOST = "192.168.1.100"',
                "VIDEO_PORT = 8765",
            ]
        ),
        encoding="utf-8",
    )

    assert namespace["load_wifi_credentials"](str(config)) == {
        "ssid": "DemoHotspot",
        "password": "secret-value",
        "video_host": "192.168.1.100",
        "video_port": 8765,
    }
    assert namespace["load_wifi_credentials"](str(tmp_path / "missing.py")) is None


def test_pack_video_record_matches_host_protocol_and_crc32_fallback():
    namespace = load_video_api()
    payload = b'{"command":"START"}'

    assert namespace["pack_video_record"](TYPE_CONTROL, 9, 0, 0, payload) == encode_record(
        TYPE_CONTROL,
        9,
        0,
        0,
        payload,
    )

    class NoCrcUbinascii:
        @staticmethod
        def b2a_base64(value):
            return FakeUbinascii.b2a_base64(value)

    namespace["ubinascii"] = NoCrcUbinascii
    assert namespace["crc32_bytes"](payload) == (zlib.crc32(payload) & 0xFFFFFFFF)


def test_next_fps_level_supports_internal_eight_fps_pressure_floor():
    namespace = load_video_api()

    assert namespace["next_fps_level"](8, 1, 10) == 10
    assert namespace["next_fps_level"](10, 1, 11) == 11
    assert namespace["next_fps_level"](11, 1, 12) == 12
    assert namespace["next_fps_level"](10, -1, 10) == 8
    assert namespace["next_fps_level"](12, 1, 15) == 15
    assert namespace["next_fps_level"](15, -1, 20) == 12


def test_wifi_video_sender_targets_eleven_but_starts_at_ten_and_recovers_from_eight():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        auto_start=True,
    )

    assert sender.status()["target_fps"] == 11
    assert sender.status()["active_fps"] == 10

    sender.apply_pressure("test_pressure")
    assert sender.status()["active_fps"] == 8

    sender.healthy_frames = namespace["VIDEO_PROMOTE_WINDOW"] - 1
    sender.outbound_record = namespace["pack_video_record"](
        namespace["TYPE_JPEG"], 1, 640, 480, JPEG
    )
    sender.outbound_record_type = namespace["TYPE_JPEG"]
    sender.outbound_frame_started_ms = clock.ticks_ms()
    sender.socket = sock
    sender.flush_outbound(clock.ticks_ms())

    assert sender.status()["active_fps"] == 10


def test_wifi_video_sender_heartbeats_even_while_stopped_and_uses_global_sequences():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    factory = SocketFactory(sock)
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=factory,
        time_module=clock,
    )

    sender.poll(wifi_connected=True)
    assert sender.status()["stage"] == "connected"
    assert sender.status()["streaming"] is False

    clock.advance(200)
    sender.poll(wifi_connected=True)
    clock.advance(2000)
    sender.poll(wifi_connected=True)
    clock.advance(2000)
    sender.poll(wifi_connected=True)

    records = decode_records(sock.sent)
    assert [record.record_type for record in records] == [
        TYPE_HEARTBEAT,
        TYPE_HEARTBEAT,
        TYPE_HEARTBEAT,
    ]
    assert [record.sequence for record in records] == [1, 2, 3]


def test_wifi_video_sender_writes_initial_heartbeat_before_reading_controls():
    namespace = load_video_api()
    clock = FakeTime()
    sock = WriteBeforeReadSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    status = sender.poll(wifi_connected=True)

    assert status["stage"] == "connected"
    assert status["consecutive_failures"] == 0
    records = decode_records(sock.sent)
    assert [record.record_type for record in records] == [TYPE_HEARTBEAT]


def test_wifi_video_sender_acknowledges_control_sequence_and_updates_target_fps():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sock.recv_chunks = [
        encode_record(
            TYPE_CONTROL,
            41,
            0,
            0,
            b'{"command":"TARGET_FPS","value":11}',
        )
    ]
    logs = []
    factory = SocketFactory(sock)
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=factory,
        time_module=clock,
        usb_logger=logs.append,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    sender.poll(wifi_connected=True)

    records = decode_records(sock.sent)
    ack = [record for record in records if record.record_type == TYPE_CONTROL_ACK][-1]
    payload = json.loads(ack.payload.decode("utf-8"))

    assert ack.sequence == 2
    assert payload["accepted"] is True
    assert payload["command"] == "TARGET_FPS"
    assert payload["target_fps"] == 11
    assert payload["command_sequence"] == 41
    assert sender.status()["target_fps"] == 11
    assert any(log["type"] == "wifi_video_control" for log in logs)


def test_wifi_video_sender_treats_timeout_and_would_block_oserrors_as_no_control_data():
    namespace = load_video_api()
    clock = FakeTime()
    sock = ErrorSocket(
        OSError(110, "timed out"),
        OSError(11, "EAGAIN"),
        OSError(11, "EWOULDBLOCK"),
    )
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    for _ in range(3):
        clock.advance(2000)
        sender.poll(wifi_connected=True)

    assert sender.status()["stage"] == "connected"
    assert sender.status()["consecutive_failures"] == 0
    records = decode_records(sock.sent)
    assert [record.record_type for record in records] == [
        TYPE_HEARTBEAT,
        TYPE_HEARTBEAT,
        TYPE_HEARTBEAT,
        TYPE_HEARTBEAT,
    ]


def test_wifi_video_sender_reconnects_after_k230_enotconn_control_read():
    namespace = load_video_api()
    clock = FakeTime()
    sock = ErrorSocket(OSError(107, "ENOTCONN"))
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    clock.advance(100)
    status = sender.poll(wifi_connected=True)

    assert status["stage"] == "backoff"
    assert status["consecutive_failures"] == 1
    assert [record.record_type for record in decode_records(sock.sent)] == [TYPE_HEARTBEAT]


def test_wifi_video_sender_treats_k230_empty_control_reads_as_temporarily_idle():
    namespace = load_video_api()

    for idle_value in (None, b""):
        clock = FakeTime()
        sock = EmptyIdleSocket(idle_value)
        sender = namespace["WifiVideoSender"](
            make_config(),
            socket_factory=SocketFactory(sock),
            time_module=clock,
        )

        sender.poll(wifi_connected=True)
        clock.advance(200)
        sender.poll(wifi_connected=True)
        clock.advance(100)
        status = sender.poll(wifi_connected=True)

        assert status["stage"] == "connected"
        assert status["consecutive_failures"] == 0
        assert [record.record_type for record in decode_records(sock.sent)] == [TYPE_HEARTBEAT]


def test_wifi_video_sender_uses_heartbeat_send_to_detect_real_loss_after_empty_read():
    namespace = load_video_api()
    clock = FakeTime()
    sock = EmptyIdleSocket(b"")
    logs = []
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        usb_logger=logs.append,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    sock.fail_send = True
    clock.advance(2000)
    status = sender.poll(wifi_connected=True)

    assert status["stage"] == "backoff"
    assert status["consecutive_failures"] == 1
    assert logs[-1]["error"] == "simulated send failure"


def test_wifi_video_sender_clears_malformed_control_without_reconnect_and_stays_poll_resilient():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    malformed_crc = bytearray(
        encode_record(TYPE_CONTROL, 12, 0, 0, b'{"command":"START"}')
    )
    malformed_crc[14:18] = struct.pack("!I", 0)
    sock.recv_chunks = [
        bytes(malformed_crc),
        encode_record(TYPE_CONTROL, 13, 0, 0, b"{not-json"),
    ]
    logs = []
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        usb_logger=logs.append,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    sender.poll(wifi_connected=True)
    sender.poll(wifi_connected=True)

    assert sender.status()["stage"] == "connected"
    assert sender.status()["streaming"] is False
    assert sender.control_buffer == bytearray()
    assert [entry["type"] for entry in logs if entry["type"] == "wifi_video_control_error"] == [
        "wifi_video_control_error",
        "wifi_video_control_error",
    ]


def test_wifi_video_sender_resets_control_buffer_on_reconnect():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )

    sender.poll(wifi_connected=True)
    sender.control_buffer.extend(b"partial-control-record")
    sender.schedule_reconnect(clock.ticks_ms(), "test reset")

    assert sender.control_buffer == bytearray()


def test_wifi_video_sender_replaces_pending_frame_and_demotes_on_pressure():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sock.recv_chunks = [encode_record(TYPE_CONTROL, 5, 0, 0, b'{"command":"START"}')]
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        allow_fps20=False,
    )
    sender.target_fps = 15

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    sender.poll(wifi_connected=True)
    assert sender.status()["streaming"] is True
    assert sender.status()["active_fps"] == 10

    for _ in range(namespace["VIDEO_PROMOTE_WINDOW"] * 3):
        assert sender.submit_frame(JPEG, encode_ms=15) is True
        sender.poll(wifi_connected=True)
        clock.advance(100)

    assert sender.status()["active_fps"] == 15

    assert sender.submit_frame(b"\xff\xd8older\xff\xd9", encode_ms=15) is True
    assert sender.submit_frame(b"\xff\xd8newer\xff\xd9", encode_ms=15) is True
    assert sender.status()["replaced_frames"] == 1

    sender.submit_frame(b"\xff\xd8pressured\xff\xd9", encode_ms=120)
    assert sender.status()["active_fps"] == 10


def test_wifi_video_sender_demotes_15fps_when_encode_exceeds_frame_budget():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket()
    sock.recv_chunks = [encode_record(TYPE_CONTROL, 6, 0, 0, b'{"command":"START"}')]
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
        allow_fps20=False,
    )
    sender.target_fps = 15

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    sender.poll(wifi_connected=True)
    for _ in range(namespace["VIDEO_PROMOTE_WINDOW"] * 3):
        assert sender.submit_frame(JPEG, encode_ms=15) is True
        sender.poll(wifi_connected=True)
        clock.advance(100)

    assert sender.status()["active_fps"] == 15

    sender.submit_frame(JPEG, encode_ms=70)
    assert sender.status()["active_fps"] == 12
    sender.poll(wifi_connected=True)

    sender.submit_frame(JPEG, encode_ms=120)
    assert sender.status()["active_fps"] == 11


def test_wifi_video_sender_backs_off_after_send_failure_without_disabling_fallback():
    namespace = load_video_api()
    clock = FakeTime()
    sock = FakeSocket(fail_send=False)
    sock.recv_chunks = [encode_record(TYPE_CONTROL, 9, 0, 0, b'{"command":"START"}')]
    sender = namespace["WifiVideoSender"](
        make_config(),
        socket_factory=SocketFactory(sock),
        time_module=clock,
    )

    sender.poll(wifi_connected=True)
    clock.advance(200)
    sender.poll(wifi_connected=True)
    sender.poll(wifi_connected=True)
    sock.fail_send = True
    sender.submit_frame(JPEG, encode_ms=15)
    sender.poll(wifi_connected=True)

    status = sender.status()
    assert status["stage"] == "backoff"
    assert status["network_enabled"] is True
    assert status["serial_fallback_due"] is True
    assert status["reconnect_at_ms"] > clock.ticks_ms()
