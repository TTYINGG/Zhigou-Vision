import ast
from pathlib import Path


EXPECTED_SHOPPING_LABELS = {
    "apple", "banana", "orange", "bottle", "cup", "sandwich", "pizza",
    "donut", "cake", "wine glass", "bowl", "broccoli", "carrot",
    "hot dog", "toothbrush", "book", "cell phone", "laptop", "mouse",
    "keyboard", "remote", "backpack", "handbag", "umbrella", "suitcase",
    "fork", "knife", "spoon", "scissors", "clock", "sports ball",
    "teddy bear",
}


def load_device_snapshot_api():
    device_source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(device_source)
    device_nodes = []
    for node in module.body:
        if isinstance(node, ast.Assign):
            if any(
                isinstance(target, ast.Name) and target.id == "SHOPPING_LABELS"
                for target in node.targets
            ):
                device_nodes.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name == "count_shopping_items":
            device_nodes.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "SnapshotStabilizer":
            device_nodes.append(node)

    namespace = {}
    exec(
        compile(
            ast.Module(body=device_nodes, type_ignores=[]),
            "main.py",
            "exec",
        ),
        namespace,
    )
    return (
        namespace["SHOPPING_LABELS"],
        namespace["count_shopping_items"],
        namespace["SnapshotStabilizer"],
    )


def load_scan_event_api():
    device_source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(device_source)
    selected = []
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "CART_MESSAGE_MODE"
            for target in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "ScanEventTracker":
            selected.append(node)

    namespace = {}
    exec(
        compile(
            ast.Module(body=selected, type_ignores=[]),
            "main.py",
            "exec",
        ),
        namespace,
    )
    return namespace


def load_device_camera_api():
    device_source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(device_source)
    wanted_assignments = {
        "CAMERA_FRAME_INTERVAL_MS",
        "CAMERA_PREVIEW_SIZE",
        "CAMERA_JPEG_QUALITY",
        "CAMERA_MAX_BYTES",
        "CAMERA_TRANSPORT",
        "GC_INTERVAL_LOOPS",
        "HEARTBEAT_INTERVAL_MS",
        "INFERENCE_INTERVAL_MS",
        "STABLE_FRAMES",
    }
    wanted_functions = {
        "frame_checksum",
        "build_camera_header",
        "base64_ascii",
        "build_camera_frame_message",
        "extract_jpeg_bytes",
        "flush_standard_output",
        "write_camera_packet",
        "write_camera_frame",
        "write_raw_serial",
        "capture_camera_preview",
        "gc_collect_due",
    }
    selected = []
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in wanted_assignments
            for target in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_functions:
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "AdaptiveJpegQuality":
            selected.append(node)

    class FakeUjson:
        @staticmethod
        def dumps(value):
            import json

            return json.dumps(value, separators=(",", ":"))

    class FakeUbinascii:
        @staticmethod
        def b2a_base64(value):
            import base64

            return base64.b64encode(value) + b"\n"

    namespace = {"ujson": FakeUjson, "ubinascii": FakeUbinascii}
    exec(
        compile(
            ast.Module(body=selected, type_ignores=[]),
            "main.py",
            "exec",
        ),
        namespace,
    )
    return namespace


def load_device_wifi_api():
    device_source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(device_source)
    wanted_assignments = {
        "WIFI_CONFIG_PATH",
        "WIFI_CONNECT_TIMEOUT_S",
        "WIFI_RETRY_INTERVAL_MS",
    }
    wanted_functions = {
        "wifi_credentials_pair",
        "load_wifi_credentials",
        "connect_wifi",
    }
    selected = []
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in wanted_assignments
            for target in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_functions:
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "WifiConnectionManager":
            selected.append(node)

    namespace = {}
    exec(
        compile(
            ast.Module(body=selected, type_ignores=[]),
            "main.py",
            "exec",
        ),
        namespace,
    )
    return namespace


def load_device_module():
    device_source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    return ast.parse(device_source)


def load_smart_cart_create_method():
    module = load_device_module()
    pipeline_class = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "SmartCartPipeLine"
    )
    return next(
        node
        for node in pipeline_class.body
        if isinstance(node, ast.FunctionDef) and node.name == "create"
    )


def test_device_uses_only_the_approved_32_coco_labels():
    shopping_labels, _, _ = load_device_snapshot_api()
    assert shopping_labels == EXPECTED_SHOPPING_LABELS
    assert "tablet" not in shopping_labels
    assert "water" not in shopping_labels


def test_count_shopping_items_returns_sparse_authoritative_snapshots():
    shopping_labels, count_shopping_items, _ = load_device_snapshot_api()

    assert count_shopping_items(([], []), ["person", "cat"]) == {}
    assert count_shopping_items(([], [0, 1]), ["person", "cat"]) == {}

    labels = ["person", "banana", "apple"]
    assert count_shopping_items(([], 47), labels) == {}
    snapshot = count_shopping_items(([], [2, 2, 1]), labels)
    assert snapshot == {"apple": 2, "banana": 1}
    assert set(snapshot).issubset(shopping_labels)
    assert all(quantity > 0 for quantity in snapshot.values())


def test_stabilizer_emits_only_new_snapshots_after_five_complete_frames():
    _, _, stabilizer_class = load_device_snapshot_api()
    stabilizer = stabilizer_class(stable_frames=5)
    apple_snapshot = {"apple": 2}

    assert [stabilizer.update(apple_snapshot) for _ in range(4)] == [None] * 4
    assert stabilizer.update(apple_snapshot) == apple_snapshot
    assert [stabilizer.update(apple_snapshot) for _ in range(5)] == [None] * 5

    empty_snapshot = {}
    assert [stabilizer.update(empty_snapshot) for _ in range(4)] == [None] * 4
    assert stabilizer.update(empty_snapshot) == {}
    assert [stabilizer.update(empty_snapshot) for _ in range(5)] == [None] * 5

    banana_snapshot = {"banana": 1}
    assert [stabilizer.update(banana_snapshot) for _ in range(4)] == [None] * 4
    assert stabilizer.update(banana_snapshot) == banana_snapshot


def test_runtime_stability_window_is_about_six_tenths_of_a_second():
    namespace = load_device_camera_api()

    assert namespace["INFERENCE_INTERVAL_MS"] == 100
    assert namespace["STABLE_FRAMES"] == 6


def test_scan_event_tracker_adds_only_positive_stable_deltas():
    api = load_scan_event_api()
    tracker = api["ScanEventTracker"](session_id=42)

    assert api["CART_MESSAGE_MODE"] == "scan-event"
    assert tracker.update({"apple": 1}) == [
        {"label": "apple", "event_id": "42-1"}
    ]
    assert tracker.update({"apple": 1}) == []
    assert tracker.update({"apple": 2, "banana": 1}) == [
        {"label": "apple", "event_id": "42-2"},
        {"label": "banana", "event_id": "42-3"},
    ]
    assert tracker.update({"apple": 1}) == []
    assert tracker.update({}) == []
    assert tracker.update({"apple": 1}) == [
        {"label": "apple", "event_id": "42-4"}
    ]


def test_device_does_not_include_retired_qr_scanner_code():
    source = Path(__file__).parents[1].joinpath("device", "main.py").read_text(
        encoding="utf-8"
    )

    for retired_name in (
        "QR_SCAN_INTERVAL_MS",
        "QR_MAX_EVENTS_PER_SCAN",
        "QR_MISSING_SCANS",
        "QrVisibilityLatch",
        "qr_event",
    ):
        assert retired_name not in source


def test_k230_camera_packet_header_matches_the_host_protocol():
    namespace = load_device_camera_api()
    jpeg = b"\xff\xd8device-frame\xff\xd9"
    checksum = namespace["frame_checksum"](jpeg)

    assert namespace["CAMERA_PREVIEW_SIZE"] == (640, 480)
    assert namespace["CAMERA_JPEG_QUALITY"] == 60
    assert namespace["CAMERA_FRAME_INTERVAL_MS"] == 1000
    assert namespace["HEARTBEAT_INTERVAL_MS"] == 2000
    assert namespace["CAMERA_MAX_BYTES"] == 128 * 1024
    assert namespace["CAMERA_TRANSPORT"] == "json-base64"
    assert namespace["build_camera_header"](jpeg) == (
        f"SCIMG/1 {len(jpeg)} {checksum:08x}\n".encode("ascii")
    )


def test_k230_video_loop_throttles_garbage_collection():
    namespace = load_device_camera_api()

    assert namespace["GC_INTERVAL_LOOPS"] == 8
    assert namespace["gc_collect_due"](1) is False
    assert namespace["gc_collect_due"](7) is False
    assert namespace["gc_collect_due"](8) is True
    assert namespace["gc_collect_due"](16) is True


def test_k230_main_gates_yolo_inference_without_gating_preview_transport():
    namespace = load_device_camera_api()
    source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(source)
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )
    while_loop = next(
        node for node in ast.walk(main_guard) if isinstance(node, ast.While)
    )
    inference_call = next(
        node
        for node in ast.walk(while_loop)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "run"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "ob_det"
    )
    inference_gate = next(
        node
        for node in ast.walk(while_loop)
        if isinstance(node, ast.If)
        and inference_call in ast.walk(node)
    )

    assert namespace["INFERENCE_INTERVAL_MS"] == 100
    assert "INFERENCE_INTERVAL_MS" in ast.unparse(inference_gate.test)

    preview_call = next(
        node
        for node in ast.walk(while_loop)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "capture_camera_preview"
        and node in ast.walk(while_loop)
    )
    assert preview_call not in ast.walk(inference_gate)


def test_adaptive_quality_moves_only_after_sustained_pressure_or_headroom():
    quality = load_device_camera_api()["AdaptiveJpegQuality"](initial=60)

    assert [quality.update(1100, 60000) for _ in range(2)] == [60, 55]
    assert [quality.update(300, 20000) for _ in range(3)] == [55, 55, 60]
    for _ in range(20):
        quality.update(2000, 120000)
    assert quality.value == 50


def test_adaptive_quality_can_hold_quality_during_wifi_video():
    quality = load_device_camera_api()["AdaptiveJpegQuality"](initial=60)

    for _ in range(6):
        quality.update(70, 20000, allow_upgrade=False)

    assert quality.value == 60


def test_k230_camera_json_frame_message_uses_printable_base64_transport():
    namespace = load_device_camera_api()
    jpeg = b"\xff\xd8device-frame\xff\xd9"

    message = namespace["build_camera_frame_message"](jpeg)

    assert '"type":"camera_frame"' in message
    assert '"encoding":"jpeg-base64"' in message
    assert f'"byte_length":{len(jpeg)}' in message
    assert f'"checksum":{namespace["frame_checksum"](jpeg)}' in message
    assert '"width":640' in message
    assert '"height":480' in message
    assert "/9hkZXZpY2UtZnJhbWX/2Q==" in message


def test_k230_wifi_credentials_are_loaded_from_sdcard_config(tmp_path):
    namespace = load_device_wifi_api()
    config = tmp_path / "wifi_config.py"
    config.write_text(
        'WIFI_SSID = "DemoHotspot"\nWIFI_PASSWORD = "secret-value"\n',
        encoding="utf-8",
    )

    assert namespace["WIFI_CONFIG_PATH"] == "/sdcard/wifi_config.py"
    assert namespace["WIFI_CONNECT_TIMEOUT_S"] == 10
    assert namespace["load_wifi_credentials"](str(config)) == {
        "ssid": "DemoHotspot",
        "password": "secret-value",
        "video_host": None,
        "video_port": None,
    }
    assert namespace["load_wifi_credentials"](str(tmp_path / "missing.py")) is None


def test_k230_wifi_connect_reports_success_and_timeout_without_raising():
    namespace = load_device_wifi_api()

    class FakeWlan:
        def __init__(self, connected_after=1):
            self.connected_after = connected_after
            self.connect_calls = []
            self.active_calls = []
            self.polls = 0

        def active(self, value):
            self.active_calls.append(value)

        def connect(self, ssid, password):
            self.connect_calls.append((ssid, password))

        def isconnected(self):
            self.polls += 1
            return self.polls >= self.connected_after

        def ifconfig(self):
            return ("172.20.10.2", "255.255.255.240", "172.20.10.1", "172.20.10.1")

        def status(self):
            return 3

    class FakeNetwork:
        STA_IF = "sta"

        def __init__(self, wlan):
            self.wlan = wlan

        def WLAN(self, interface):
            assert interface == "sta"
            return self.wlan

    class FakeTime:
        def __init__(self):
            self.now = 0

        def time(self):
            current = self.now
            self.now += 1
            return current

        def sleep(self, seconds):
            assert seconds == 1

    success_wlan = FakeWlan(connected_after=2)
    success = namespace["connect_wifi"](
        ("DemoHotspot", "secret-value"),
        network_module=FakeNetwork(success_wlan),
        time_module=FakeTime(),
        timeout_s=10,
    )
    assert success["connected"] is True
    assert success["ifconfig"][0] == "172.20.10.2"
    assert success_wlan.active_calls == [True]
    assert success_wlan.connect_calls == [("DemoHotspot", "secret-value")]

    timeout = namespace["connect_wifi"](
        ("DemoHotspot", "secret-value"),
        network_module=FakeNetwork(FakeWlan(connected_after=99)),
        time_module=FakeTime(),
        timeout_s=2,
    )
    assert timeout["connected"] is False
    assert timeout["error"] == "timeout"


def test_k230_wifi_manager_recovers_after_initial_timeout_without_blocking_camera():
    namespace = load_device_wifi_api()

    class FakeWlan:
        def __init__(self):
            self.connected = False
            self.active_calls = []
            self.connect_calls = []

        def active(self, value):
            self.active_calls.append(value)

        def connect(self, ssid, password):
            self.connect_calls.append((ssid, password))

        def isconnected(self):
            return self.connected

        def ifconfig(self):
            return ("172.20.10.2", "255.255.255.240", "172.20.10.1", "172.20.10.1")

        def status(self):
            return self.connected

    class FakeNetwork:
        STA_IF = "sta"

        def __init__(self, wlan):
            self.wlan = wlan

        def WLAN(self, interface):
            assert interface == "sta"
            return self.wlan

    class FakeTime:
        def __init__(self):
            self.now = 0

        def ticks_ms(self):
            return self.now

        @staticmethod
        def ticks_diff(current, previous):
            return current - previous

        @staticmethod
        def ticks_add(current, delta):
            return current + delta

        def advance(self, milliseconds):
            self.now += milliseconds

    wlan = FakeWlan()
    clock = FakeTime()
    manager = namespace["WifiConnectionManager"](
        ("DemoHotspot", "secret-value"),
        network_module=FakeNetwork(wlan),
        time_module=clock,
        connect_timeout_ms=10000,
        retry_interval_ms=15000,
    )

    assert namespace["WIFI_RETRY_INTERVAL_MS"] == 15000
    assert manager.start()["error"] == "connecting"
    assert wlan.active_calls == [True]
    assert wlan.connect_calls == [("DemoHotspot", "secret-value")]

    clock.advance(10001)
    assert manager.poll()["error"] == "timeout"

    clock.advance(15000)
    assert manager.poll()["error"] == "connecting"
    assert wlan.connect_calls == [
        ("DemoHotspot", "secret-value"),
        ("DemoHotspot", "secret-value"),
    ]

    wlan.connected = True
    recovered = manager.poll()
    assert recovered["connected"] is True
    assert recovered["ifconfig"][0] == "172.20.10.2"
    assert recovered["error"] is None


def test_k230_wifi_status_is_kept_for_repeated_heartbeats():
    source = Path(__file__).parents[1].joinpath(
        "device", "main.py"
    ).read_text(encoding="utf-8")
    module = ast.parse(source)
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )
    assignments = [
        node
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Assign)
        and any(ast.unparse(target) == "wifi_status" for target in node.targets)
    ]

    assert assignments
    assigned_values = [ast.unparse(node.value) for node in assignments]
    assert "wifi_manager.start()" in assigned_values
    assert "wifi_manager.poll()" in assigned_values


def test_k230_main_initializes_wifi_before_camera_pipeline():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )
    setup_call = next(
        node
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "wifi_manager.start"
    )
    create_call = next(
        node
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "pl.create"
    )

    assert setup_call.lineno < create_call.lineno


def test_extract_jpeg_bytes_accepts_supported_canmv_buffers():
    namespace = load_device_camera_api()

    class ToBytesImage:
        def to_bytes(self):
            return bytearray(b"\xff\xd8a\xff\xd9")

    class BytearrayImage:
        def bytearray(self):
            return bytearray(b"\xff\xd8b\xff\xd9")

    assert namespace["extract_jpeg_bytes"](ToBytesImage()) == b"\xff\xd8a\xff\xd9"
    assert namespace["extract_jpeg_bytes"](BytearrayImage()) == b"\xff\xd8b\xff\xd9"
    assert namespace["extract_jpeg_bytes"](bytearray(b"\xff\xd8c\xff\xd9")) == (
        b"\xff\xd8c\xff\xd9"
    )


def test_output_helpers_support_k230_without_sys_stdout():
    namespace = load_device_camera_api()
    writes = []

    class SysWithoutStdout:
        pass

    class FakeOs:
        @staticmethod
        def write(file_descriptor, data):
            writes.append((file_descriptor, bytes(data)))
            return len(data)

    namespace["sys"] = SysWithoutStdout()
    namespace["os"] = FakeOs

    namespace["flush_standard_output"]()
    namespace["write_raw_serial"](b"camera-packet")

    assert writes == [(1, b"camera-packet")]


def test_stdout_buffer_raw_serial_write_retries_partial_writes():
    namespace = load_device_camera_api()
    writes = []

    class PartialBuffer:
        def write(self, data):
            chunk = bytes(data[:3])
            writes.append(chunk)
            return len(chunk)

        def flush(self):
            writes.append(b"<flush>")

    class FakeStdout:
        buffer = PartialBuffer()

    class FakeSys:
        stdout = FakeStdout()

    namespace["sys"] = FakeSys()

    namespace["write_raw_serial"](b"camera-packet")

    assert b"".join(chunk for chunk in writes if chunk != b"<flush>") == b"camera-packet"
    assert writes[-1] == b"<flush>"


def test_device_script_never_requires_sys_stdout_attribute():
    module = load_device_module()
    direct_stdout_accesses = [
        node
        for node in ast.walk(module)
        if isinstance(node, ast.Attribute)
        and node.attr == "stdout"
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
    ]

    assert direct_stdout_accesses == []


def test_channel_1_capture_is_the_only_production_preview_encoder():
    module = load_device_module()
    preview_encoders = {
        node.name
        for node in module.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"encode_camera_preview", "capture_camera_preview"}
    }

    assert preview_encoders == {"capture_camera_preview"}


def test_capture_camera_preview_uses_channel_1_snapshot_and_requested_jpeg_quality():
    namespace = load_device_camera_api()
    calls = []

    class FakeCompressedImage:
        def to_bytes(self):
            return bytearray(b"\xff\xd8preview\xff\xd9")

    class FakePreviewImage:
        def compress(self, quality):
            calls.append(("compress", quality))
            return FakeCompressedImage()

    class FakeSensor:
        def snapshot(self, chn):
            calls.append(("snapshot", chn))
            return FakePreviewImage()

    class FakePipeline:
        sensor = FakeSensor()

    namespace["CAM_CHN_ID_1"] = 1

    jpeg = namespace["capture_camera_preview"](FakePipeline(), 65)

    assert jpeg == b"\xff\xd8preview\xff\xd9"
    assert calls == [("snapshot", 1), ("compress", 65)]


def test_k230_capture_size_stays_at_the_proven_model_input_size():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )
    capture_assignments = [
        node
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "rgb888p_size"
            for target in node.targets
        )
    ]

    assert capture_assignments
    assert ast.literal_eval(capture_assignments[0].value) == [224, 224]


def test_smart_cart_pipeline_selects_sensor_exactly_like_official_pipeline():
    create_method = load_smart_cart_create_method()
    assert [argument.arg for argument in create_method.args.args] == [
        "self",
        "sensor",
        "hmirror",
        "vflip",
    ]
    defaults = [ast.literal_eval(default) for default in create_method.args.defaults]
    assert defaults == [None, None, None]

    sensor_assignment = create_method.body[2]
    assert isinstance(sensor_assignment, ast.Assign)
    assert ast.unparse(sensor_assignment.targets[0]) == "self.sensor"
    assert isinstance(sensor_assignment.value, ast.IfExp)
    assert ast.unparse(sensor_assignment.value.test) == "sensor is None"
    assert ast.unparse(sensor_assignment.value.body) == "Sensor()"
    assert ast.unparse(sensor_assignment.value.orelse) == "sensor"


def test_smart_cart_pipeline_applies_only_boolean_mirror_and_flip_values():
    create_method = load_smart_cart_create_method()

    for statement_index, argument_name, method_name in (
        (4, "hmirror", "set_hmirror"),
        (5, "vflip", "set_vflip"),
    ):
        statement = create_method.body[statement_index]
        assert isinstance(statement, ast.If)
        assert ast.unparse(statement.test) == (
            f"{argument_name} is True or {argument_name} is False"
        )
        assert len(statement.body) == 1
        assert ast.unparse(statement.body[0]) == (
            f"self.sensor.{method_name}({argument_name})"
        )
        assert statement.orelse == []


def test_smart_cart_pipeline_preserves_official_create_lifecycle():
    create_method = load_smart_cart_create_method()
    body = create_method.body

    assert len(body) == 18
    assert ast.unparse(body[0]) == "os.exitpoint(os.EXITPOINT_ENABLE)"
    assert ast.unparse(body[1]) == "nn.shrink_memory_pool()"
    assert ast.unparse(body[3]) == "self.sensor.reset()"
    assert ast.unparse(body[6]) == (
        "self.sensor.set_framesize(w=self.display_size[0], h=self.display_size[1])"
    )
    assert ast.unparse(body[7]) == (
        "self.sensor.set_pixformat(PIXEL_FORMAT_YUV_SEMIPLANAR_420)"
    )
    assert ast.unparse(body[8]) == (
        "self.sensor.set_framesize(width=self.rgb888p_size[0], "
        "height=self.rgb888p_size[1], chn=CAM_CHN_ID_2)"
    )
    assert ast.unparse(body[9]) == (
        "self.sensor.set_pixformat(PIXEL_FORMAT_RGB_888_PLANAR, "
        "chn=CAM_CHN_ID_2)"
    )
    assert ast.unparse(body[10]) == (
        "self.sensor.set_framesize(width=CAMERA_PREVIEW_SIZE[0], "
        "height=CAMERA_PREVIEW_SIZE[1], chn=CAM_CHN_ID_1)"
    )
    assert ast.unparse(body[11]) == (
        "self.sensor.set_pixformat(Sensor.RGB888, chn=CAM_CHN_ID_1)"
    )
    assert ast.unparse(body[12]) == (
        "self.osd_img = image.Image(self.display_size[0], "
        "self.display_size[1], image.ARGB8888)"
    )
    assert ast.unparse(body[13]) == (
        "bind_info = self.sensor.bind_info(x=0, y=0, chn=CAM_CHN_ID_0)"
    )
    assert ast.unparse(body[14]) == (
        "Display.bind_layer(**bind_info, layer=Display.LAYER_VIDEO1)"
    )
    assert isinstance(body[15], ast.If)
    assert ast.unparse(body[15].test) == "self.display_mode == 'hdmi'"
    assert ast.unparse(body[15].body[0]) == (
        "Display.init(Display.LT9611, to_ide=True)"
    )
    assert ast.unparse(body[15].orelse[0]) == (
        "Display.init(Display.ST7701, to_ide=True)"
    )
    assert ast.unparse(body[16]) == "MediaManager.init()"
    assert ast.unparse(body[17]) == "self.sensor.run()"


def test_main_uses_smart_cart_pipeline_for_preview_channel_capture():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )

    pipeline_assignments = [
        node
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "pl"
            for target in node.targets
        )
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
    ]
    assert any(
        assignment.value.func.id == "SmartCartPipeLine"
        for assignment in pipeline_assignments
    )


def test_lcd_pipeline_receives_an_explicit_supported_display_size():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    )
    display_assignment = next(
        node
        for node in main_guard.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "display_size"
            for target in node.targets
        )
    )

    assert ast.literal_eval(display_assignment.value) == [800, 480]

    pipeline_call = next(
        node
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "SmartCartPipeLine"
    )
    keywords = {keyword.arg: keyword.value for keyword in pipeline_call.keywords}
    assert ast.unparse(keywords["display_size"]) == "display_size"


def test_k230_camera_retry_timestamp_is_advanced_before_encoding_attempts():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )
    while_loop = next(
        node for node in ast.walk(main_guard) if isinstance(node, ast.While)
    )
    due_if = next(
        node
        for node in ast.walk(while_loop)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Call)
        and isinstance(node.test.left.func, ast.Attribute)
        and node.test.left.func.attr == "ticks_diff"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.GtE)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Name)
        and node.test.comparators[0].id == "CAMERA_FRAME_INTERVAL_MS"
    )

    first_statement = due_if.body[0]
    assert isinstance(first_statement, ast.Assign), (
        "The preview due block should advance last_camera_frame_ms before any "
        "encoding or write attempts."
    )
    assert len(first_statement.targets) == 1
    target = first_statement.targets[0]
    assert isinstance(target, ast.Name) and target.id == "last_camera_frame_ms"
    assert isinstance(first_statement.value, ast.Name)
    assert first_statement.value.id == "now_ms"
    capture_calls = [
        node
        for node in ast.walk(due_if)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "capture_camera_preview"
    ]
    assert len(capture_calls) == 1
    assert len(capture_calls[0].args) == 2
    assert isinstance(capture_calls[0].args[0], ast.Name)
    assert capture_calls[0].args[0].id == "pl"
    assert ast.unparse(capture_calls[0].args[1]) == "quality.value"

    later_timestamp_assignments = [
        node
        for statement in due_if.body[1:]
        for node in ast.walk(statement)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(assign_target, ast.Name)
            and assign_target.id == "last_camera_frame_ms"
            for assign_target in node.targets
        )
    ]
    assert later_timestamp_assignments == [], (
        "last_camera_frame_ms should not remain behind successful camera writes."
    )


def test_k230_heartbeat_has_its_own_two_second_scheduler():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )

    heartbeat_assignments = [
        ast.unparse(node.value)
        for node in ast.walk(main_guard)
        if isinstance(node, ast.Assign) and len(node.targets) == 1
        and ast.unparse(node.targets[0]) == "last_heartbeat_ms"
    ]
    assert "time.ticks_add(time.ticks_ms(), -HEARTBEAT_INTERVAL_MS)" in (
        heartbeat_assignments
    )

    while_loop = next(
        node for node in ast.walk(main_guard) if isinstance(node, ast.While)
    )
    heartbeat_if = next(
        node
        for node in ast.walk(while_loop)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Call)
        and isinstance(node.test.left.func, ast.Attribute)
        and node.test.left.func.attr == "ticks_diff"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.GtE)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Name)
        and node.test.comparators[0].id == "HEARTBEAT_INTERVAL_MS"
    )

    assert ast.unparse(heartbeat_if.body[0]) == "last_heartbeat_ms = now_ms"
    print_calls = [
        node
        for node in ast.walk(heartbeat_if)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
    ]
    assert len(print_calls) == 1
    heartbeat_payload = print_calls[0].args[0]
    assert ast.unparse(heartbeat_payload) == (
        "ujson.dumps({'type': 'heartbeat', 'uptime_ms': now_ms, "
            "'inference_ok': True, 'camera_enabled': True, 'qr_enabled': False, "
            "'wifi_connected': wifi_status['connected'], 'wifi_ip': wifi_status['ifconfig'][0] "
            "if wifi_status['ifconfig'] else None, 'wifi_status': wifi_status['status'], "
            "'wifi_error': wifi_status['error'], 'video_metrics': video_metrics})"
        )


def test_preview_scheduler_routes_writes_through_transport_selector():
    module = load_device_module()
    main_guard = next(
        node
        for node in module.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )
    while_loop = next(
        node for node in ast.walk(main_guard) if isinstance(node, ast.While)
    )
    due_if = next(
        node
        for node in ast.walk(while_loop)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Call)
        and isinstance(node.test.left.func, ast.Attribute)
        and node.test.left.func.attr == "ticks_diff"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.GtE)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Name)
        and node.test.comparators[0].id == "CAMERA_FRAME_INTERVAL_MS"
    )

    selector_calls = [
        node
        for node in ast.walk(due_if)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "write_camera_frame"
    ]
    assert len(selector_calls) == 1
    assert ast.unparse(selector_calls[0].args[0]) == "jpeg_bytes"

    namespace = load_device_camera_api()
    calls = []
    printed = []
    flushed = []
    jpeg = b"\xff\xd8selector\xff\xd9"

    namespace["write_camera_packet"] = lambda payload: calls.append(("raw", payload))
    namespace["print"] = lambda message: printed.append(message)
    namespace["flush_standard_output"] = lambda: flushed.append("flush")

    namespace["CAMERA_TRANSPORT"] = "raw-binary"
    namespace["write_camera_frame"](jpeg)

    assert calls == [("raw", jpeg)]
    assert printed == []
    assert flushed == []

    namespace["CAMERA_TRANSPORT"] = "json-base64"
    namespace["write_camera_frame"](jpeg)

    assert calls == [("raw", jpeg)]
    assert printed == [namespace["build_camera_frame_message"](jpeg)]
    assert flushed == ["flush"]
