import os
from pathlib import Path
import io
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

import app as app_module
from tests.authenticated_app import create_app
from voice import SUPPORTED_INTENTS
from voice_services import VoiceServiceConfigurationError, VoiceServiceRequestError
from wifi_video import TYPE_JPEG, WiFiVideoReceiver, encode_record


JPEG = b"\xff\xd8flask-camera-frame\xff\xd9"


def cleanup_app(app):
    cleanup = app.extensions.get("cleanup_video_receiver")
    if cleanup is not None:
        cleanup()


class FakeVoiceService:
    def __init__(self, transcript="当前购物车有什么？", audio=b"ID3-audio"):
        self.transcript = transcript
        self.audio = audio
        self.transcribe_calls = []
        self.synthesize_calls = []

    def transcribe(self, audio_bytes, audio_format="wav", sample_rate=16000):
        self.transcribe_calls.append((audio_bytes, audio_format, sample_rate))
        return self.transcript

    def synthesize(self, text, voice=0, speed=5):
        self.synthesize_calls.append((text, voice, speed))
        return self.audio


class FakeDeepSeekService:
    def __init__(self, result):
        self.result = dict(result)
        self.calls = []

    def understand(self, text, state):
        self.calls.append((text, state))
        return dict(self.result)


def wait_until(predicate, timeout=1.5, interval=0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return False


def reserve_tcp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def send_video_frame(address, sequence, payload=JPEG, width=640, height=480):
    record = encode_record(TYPE_JPEG, sequence, width, height, payload)
    with socket.create_connection(address, timeout=1.0) as sock:
        sock.sendall(record)


class FakeVideoReceiver:
    def __init__(self):
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._frame = None
        self._status = {
            "host": "127.0.0.1",
            "port": 8765,
            "address": ("127.0.0.1", 8765),
            "stage": "disconnected",
            "running": False,
            "start_error": None,
            "connected": False,
            "available": False,
            "sequence": 0,
            "last_record_sequence": None,
            "byte_size": 0,
            "width": None,
            "height": None,
            "resolution": None,
            "actual_fps": 0.0,
            "frame_interval_ms": None,
            "stale": False,
            "last_record_monotonic": None,
            "last_frame_monotonic": None,
            "last_heartbeat_monotonic": None,
            "last_frame_received_at": None,
            "last_record_received_at": None,
            "last_heartbeat_received_at": None,
            "accepted_frames": 0,
            "overwritten_frames": 0,
            "duplicate_frames": 0,
            "out_of_order_frames": 0,
            "dropped_frames": 0,
            "crc_errors": 0,
            "jpeg_content_errors": 0,
            "jpeg_marker_errors": 0,
            "peer_host": None,
            "peer_port": None,
            "total_connections": 0,
            "replaced_connections": 0,
            "disconnects": 0,
            "protocol_errors": 0,
            "socket_errors": 0,
            "controls_sent": 0,
            "control_send_errors": 0,
            "enabled": False,
            "target_fps": 11,
            "last_control_ack": None,
            "pending_control": None,
            "latest_control_command": None,
            "connection_generation": 0,
        }
        self.start_calls = 0
        self.stop_calls = 0
        self.wait_calls = 0
        self.sent_controls = []
        self.next_control_result = None

    def start(self):
        with self._lock:
            self.start_calls += 1
            self._status["stage"] = "disconnected"
            self._status["running"] = True
            self._status["start_error"] = None

    def stop(self):
        with self._condition:
            self.stop_calls += 1
            self._status["stage"] = "stopped"
            self._status["running"] = False
            self._status["connected"] = False
            self._condition.notify_all()

    def status(self):
        with self._lock:
            return dict(self._status)

    def get_frame(self):
        with self._lock:
            return self._frame

    def get_frame_snapshot(self):
        with self._lock:
            if self._frame is None:
                return None
            return (
                self._frame[0],
                self._frame[1],
                self._status["width"],
                self._status["height"],
            )

    def wait_for_frame(self, after_sequence, timeout):
        snapshot = self.wait_for_frame_snapshot(after_sequence, timeout)
        if snapshot is None:
            return None
        return snapshot[0], snapshot[1]

    def wait_for_frame_snapshot(self, after_sequence, timeout):
        timeout_seconds = max(0.0, float(timeout))
        deadline = time.monotonic() + timeout_seconds
        with self._condition:
            self.wait_calls += 1
            while True:
                if self._frame is not None and self._frame[1] > after_sequence:
                    return (
                        self._frame[0],
                        self._frame[1],
                        self._status["width"],
                        self._status["height"],
                    )
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._status["stage"] == "stopped":
                    return None
                self._condition.wait(remaining)

    def send_control(self, command, target_fps=None):
        with self._lock:
            self.sent_controls.append((command, target_fps))
            if self.next_control_result is not None:
                result = self.next_control_result
                self.next_control_result = None
                return dict(result)
            self._status["controls_sent"] += 1
            self._status["latest_control_command"] = command
            if command == "START":
                self._status["enabled"] = True
            elif command == "STOP":
                self._status["enabled"] = False
            payload = {"accepted": True, "command": command}
            if target_fps is not None:
                payload["target_fps"] = target_fps
                self._status["target_fps"] = target_fps
            return payload

    def set_frame(self, jpeg_bytes, sequence, width=640, height=480, actual_fps=10.0):
        now = time.monotonic()
        with self._condition:
            previous = self._frame
            self._frame = (jpeg_bytes, sequence)
            self._status.update(
                {
                    "stage": "streaming",
                    "running": True,
                    "connected": True,
                    "available": True,
                    "sequence": sequence,
                    "last_record_sequence": sequence,
                    "byte_size": len(jpeg_bytes),
                    "width": width,
                    "height": height,
                    "resolution": f"{width} x {height}",
                    "actual_fps": actual_fps,
                    "last_record_monotonic": now,
                    "last_frame_monotonic": now,
                }
            )
            self._status["accepted_frames"] += 1
            if previous is not None:
                self._status["overwritten_frames"] += 1
            self._condition.notify_all()

    def mark_disconnected(self):
        with self._lock:
            self._status["stage"] = "disconnected"
            self._status["connected"] = False

    def queue_control_result(self, result):
        with self._lock:
            self.next_control_result = dict(result)


class MetadataMixingVideoReceiver(FakeVideoReceiver):
    def __init__(self):
        super().__init__()
        self.start()
        self.set_frame(JPEG, sequence=51, width=640, height=480)
        self._atomic_snapshot = (JPEG, 51, 640, 480)

    def _mix_status_metadata(self):
        self._status.update(sequence=52, width=320, height=240, resolution="320 x 240")

    def get_frame(self):
        with self._lock:
            frame = self._frame
            self._mix_status_metadata()
            return frame

    def get_frame_snapshot(self):
        return self._atomic_snapshot

    def wait_for_frame(self, after_sequence, timeout):
        with self._lock:
            self.wait_calls += 1
            self._mix_status_metadata()
            return self._atomic_snapshot[:2]

    def wait_for_frame_snapshot(self, after_sequence, timeout):
        with self._lock:
            self.wait_calls += 1
            return self._atomic_snapshot


class StreamShutdownVideoReceiver(FakeVideoReceiver):
    def __init__(self):
        super().__init__()
        self._returned_stop = False

    def _wait_for_shutdown(self, timeout):
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._condition:
            self.wait_calls += 1
            if self._status["stage"] == "stopped":
                if self._returned_stop:
                    raise RuntimeError("stream waited again after receiver shutdown")
                self._returned_stop = True
                return None

            remaining = deadline - time.monotonic()
            if remaining > 0:
                self._condition.wait(remaining)
            if self._status["stage"] == "stopped":
                self._returned_stop = True
            return None

    def wait_for_frame(self, after_sequence, timeout):
        return self._wait_for_shutdown(timeout)

    def wait_for_frame_snapshot(self, after_sequence, timeout):
        return self._wait_for_shutdown(timeout)


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "cart.db", start_serial=False)
    app.config.update(TESTING=True)
    try:
        yield app.test_client()
    finally:
        cleanup_app(app)


@pytest.fixture
def fake_video_receiver():
    return FakeVideoReceiver()


@pytest.fixture
def video_client(tmp_path, fake_video_receiver):
    app = create_app(
        tmp_path / "video.db",
        start_serial=False,
        video_receiver=fake_video_receiver,
        start_video=True,
    )
    app.config.update(TESTING=True)
    try:
        yield app.test_client()
    finally:
        cleanup_app(app)


def test_index_contains_competition_dashboard(client):
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "智能视觉购物车" in html
    required_ids = (
        "device-status",
        "device-port",
        "runtime-mode",
        "last-snapshot",
        "status-message",
        "camera-frame",
        "camera-status",
        "camera-updated",
        "camera-size",
        "cart-items",
        "empty-cart",
        "item-count",
        "total-amount",
        "checkout-button",
        "clear-button",
        "voice-toggle",
        "voice-input",
        "voice-send",
        "voice-transcript",
        "voice-response",
        "product-simulator",
        "recent-orders",
        "toast-region",
    )
    for element_id in required_ids:
        assert f'id="{element_id}"' in html
    assert "/static/style.css" in html
    assert "/static/app.js" in html
    assert 'data-placeholder-src="/static/images/smart-cart-device.png"' in html
    assert 'src="/static/images/smart-cart-device.png"' in html
    assert 'class="camera-stage"' in html
    assert re.search(
        r'<span\s+id="camera-status"[\s\S]*?role="status"[\s\S]*?aria-live="polite"[\s\S]*?aria-atomic="true"',
        html,
    )
    for element_id in ("voice-transcript", "voice-response"):
        assert re.search(
            rf'<p\s+id="{element_id}"[^>]*role="status"[^>]*aria-live="polite"[^>]*aria-atomic="true"',
            html,
        )


def test_high_frequency_lists_are_not_live_regions(client):
    html = client.get("/").get_data(as_text=True)

    for element_id in ("cart-items", "product-simulator", "recent-orders"):
        assert re.search(rf'id="{element_id}"[^>]*aria-live=', html) is None


def test_dashboard_exposes_independent_device_and_camera_status(client):
    html = client.get("/").get_data(as_text=True)
    for element_id in ("server-build", "heartbeat-status", "vision-status", "camera-fps"):
        assert f'id="{element_id}"' in html
    source = Path("static/app.js").read_text(encoding="utf-8")
    assert "cameraFetchInFlight" in source
    assert "URL.revokeObjectURL" in source
    assert "releaseCurrentCameraObjectUrl" in source
    assert "camera-stale" in source
    assert "电脑端服务未运行" in source


def test_workspace_stays_three_columns_until_mobile_breakpoint(client):
    response = client.get("/static/style.css")
    css = response.get_data(as_text=True)
    assert response.status_code == 200

    wide_breakpoint = css.index("@media (max-width: 1100px)")
    mobile_breakpoint = css.index("@media (max-width: 959px)")
    desktop_rules = css[:wide_breakpoint]
    intermediate_rules = css[wide_breakpoint:mobile_breakpoint]
    mobile_rules = css[mobile_breakpoint:]

    assert (
        "grid-template-columns: minmax(0, 1.08fr) minmax(320px, 1fr) "
        "minmax(300px, 0.95fr);"
    ) in desktop_rules
    assert ".workspace" not in intermediate_rules
    assert ".device-panel" not in intermediate_rules
    assert ".workspace" in mobile_rules
    assert "grid-template-columns: minmax(0, 1fr);" in mobile_rules


def test_order_values_wrap_instead_of_clipping(client):
    response = client.get("/static/style.css")
    css = response.get_data(as_text=True)
    assert response.status_code == 200

    rule_start = css.index(".order-value {")
    rule_end = css.index("}", rule_start)
    order_value_rule = css[rule_start:rule_end]

    assert "overflow: hidden" not in order_value_rule
    assert "text-overflow: ellipsis" not in order_value_rule
    assert "white-space: nowrap" not in order_value_rule
    assert "overflow-wrap: anywhere" in order_value_rule


def test_index_serves_local_device_asset(client):
    response = client.get("/static/images/smart-cart-device.png")
    assert response.status_code == 200
    assert response.content_type == "image/png"
    assert len(response.data) > 1000


def test_frontend_uses_safe_dom_updates_and_all_api_routes():
    source = Path(__file__).parents[1].joinpath("static", "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in source
    assert "alert(" not in source
    for endpoint in (
        "/api/state",
        "/api/products",
        "/api/snapshot",
        "/api/checkout",
        "/api/cart/clear",
        "/api/camera/frame",
        "/api/cart/items/",
        "/decrement",
        "/remove",
        "/api/video/config",
        "/api/voice/command",
    ):
        assert endpoint in source
    assert "speechSynthesis" in source
    assert "SpeechRecognition" in source or "webkitSpeechRecognition" in source
    assert "camera.sequence" in source
    assert "renderCamera" in source
    assert "last_snapshot_source" in source
    assert "串口连接失败" in source
    assert "status-simulator" in source
    assert "renderNetworkVideo" in source


def test_frontend_exposes_demo_payment_dialog_and_api_flow():
    root = Path(__file__).parents[1]
    html = root.joinpath("templates", "index.html").read_text(encoding="utf-8")
    source = root.joinpath("static", "app.js").read_text(encoding="utf-8")
    stylesheet = root.joinpath("static", "style.css").read_text(encoding="utf-8")

    assert 'id="payment-dialog"' in html
    assert "演示支付，不会产生真实扣款" in html
    assert 'data-payment-method="wechat_demo"' in html
    assert 'data-payment-method="alipay_demo"' in html
    assert "createCheckoutToken" in source
    assert "openPaymentDialog" in source
    assert "submitDemoPayment" in source
    assert "/pay" in source
    assert ".payment-dialog" in stylesheet
    assert ".payment-methods" in stylesheet
    assert 'id="voice-confirmation"' in html
    assert "confirmation_required" in source
    assert "confirmation_token" in source


def test_visual_simulator_excludes_qr_only_catalog_products():
    source = Path(__file__).parents[1].joinpath("static", "app.js").read_text(
        encoding="utf-8"
    )

    assert 'product.recognition_mode === "vision"' in source


def test_frontend_sizes_live_camera_from_native_frame_metadata(client):
    js = Path(__file__).parents[1].joinpath("static", "app.js").read_text(encoding="utf-8")
    css = client.get("/static/style.css").get_data(as_text=True)

    assert "camera.width" in js
    assert "camera.height" in js
    assert "--camera-frame-width" in js
    assert "--camera-frame-height" in js
    assert "camera-stage is-live" in js
    assert ".camera-stage.is-live img" in css
    assert "var(--camera-frame-width" in css
    assert "var(--camera-frame-height" in css


def test_scan_event_adds_once_and_does_not_mark_http_simulator_online(client):
    event = {
        "label": "apple",
        "event_id": "device-sequence-001",
        "confidence": 0.91,
    }

    first = client.post("/api/scan-event", json=event)
    duplicate = client.post("/api/scan-event", json=event)
    next_item = client.post(
        "/api/scan-event",
        json={**event, "event_id": "device-sequence-002"},
    )

    assert first.status_code == 200
    assert first.get_json()["cart"]["item_count"] == 1
    assert first.get_json()["device"]["connected"] is False
    assert duplicate.status_code == 200
    assert duplicate.get_json()["ignored"] is True
    assert duplicate.get_json()["cart"]["item_count"] == 1
    assert next_item.status_code == 200
    assert next_item.get_json()["cart"]["item_count"] == 2


@pytest.mark.parametrize(
    "payload, expected_error",
    [
        (None, "scan event payload must be an object"),
        ({}, "scan event label must be a non-empty string"),
        (
            {"label": "", "event_id": "event-1"},
            "scan event label must be a non-empty string",
        ),
        (
            {"label": "apple", "event_id": ""},
            "scan event event_id must be a non-empty string",
        ),
        (
            {"label": "apple", "event_id": "event-1", "confidence": 2},
            "scan event confidence must be between 0 and 1",
        ),
        (
            {"label": "apple", "event_id": "event-1", "confidence": True},
            "scan event confidence must be between 0 and 1",
        ),
    ],
)
def test_scan_event_rejects_invalid_payload(client, payload, expected_error):
    response = client.post("/api/scan-event", json=payload)

    assert response.status_code == 400
    assert response.get_json() == {
        "error": expected_error,
        "error_code": "INVALID_REQUEST",
    }


@pytest.mark.parametrize(
    "fixture_name, method, route, request_kwargs, expected_error",
    [
        (
            "client",
            "post",
            "/api/snapshot",
            {"json": None},
            "request body must be an object with an items member",
        ),
        (
            "client",
            "post",
            "/api/scan-event",
            {"json": None},
            "scan event payload must be an object",
        ),
        (
            "client",
            "post",
            "/api/cart/items/1/remove-qr",
            {"json": None},
            "request body must be an object",
        ),
        (
            "client",
            "post",
            "/api/cart/items/1/decrement",
            {"json": None},
            "request body must be an object",
        ),
        (
            "client",
            "post",
            "/api/cart/items/1/remove",
            {"json": None},
            "request body must be an object",
        ),
        (
            "client",
            "post",
            "/api/voice/command",
            {"json": None},
            "request body must be an object with a text member",
        ),
        (
            "client",
            "post",
            "/api/voice/command",
            {"json": {"text": ""}},
            "request body must be an object with a text member",
        ),
        (
            "video_client",
            "get",
            "/api/video/latest?sequence=invalid",
            {},
            "sequence must be a non-negative integer",
        ),
        (
            "video_client",
            "get",
            "/api/video/stream?sequence=invalid",
            {},
            "sequence must be a non-negative integer",
        ),
    ],
)
def test_api_malformed_requests_include_stable_invalid_request_code(
    request, fixture_name, method, route, request_kwargs, expected_error
):
    client = request.getfixturevalue(fixture_name)

    response = getattr(client, method)(route, **request_kwargs)

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["error_code"] == "INVALID_REQUEST"
    assert payload["error"] == expected_error


@pytest.mark.parametrize(
    "route, payload, expected_error",
    [
        (
            "/api/scan-event",
            {"label": "person", "event_id": "unknown-001"},
            "unknown vision product: person",
        ),
        (
            "/api/cart/items/999999/remove-qr",
            {"quantity": 1},
            "该商品由视觉识别，请将商品移出摄像头范围",
        ),
        (
            "/api/cart/items/999999/decrement",
            {"quantity": 1},
            "visual cart item not found",
        ),
        (
            "/api/cart/items/999999/remove",
            {},
            "cart item not found",
        ),
        ("/api/checkout", None, "购物车为空，无法下单"),
    ],
)
def test_cart_and_scan_conflicts_include_stable_cart_conflict_code(
    client, route, payload, expected_error
):
    request_kwargs = {} if payload is None else {"json": payload}

    response = client.post(route, **request_kwargs)

    assert response.status_code == 409
    payload = response.get_json()
    assert payload["error_code"] == "CART_CONFLICT"
    assert payload["error"] == expected_error


def test_scan_event_rejects_unknown_product(client):
    response = client.post(
        "/api/scan-event",
        json={"label": "person", "event_id": "unknown-001"},
    )

    assert response.status_code == 409
    assert "unknown vision product" in response.get_json()["error"]


def test_cart_item_can_be_decremented_and_removed_manually(client):
    client.post(
        "/api/scan-event",
        json={"label": "apple", "event_id": "apple-001"},
    )
    second = client.post(
        "/api/scan-event",
        json={"label": "apple", "event_id": "apple-002"},
    )
    apple_id = second.get_json()["cart"]["items"][0]["product_id"]

    decremented = client.post(
        f"/api/cart/items/{apple_id}/decrement",
        json={"quantity": 1},
    )
    removed = client.post(f"/api/cart/items/{apple_id}/remove", json={})

    assert decremented.status_code == 200
    assert decremented.get_json()["cart"]["item_count"] == 1
    assert decremented.get_json()["cart"]["total_cents"] == 350
    assert removed.status_code == 200
    assert removed.get_json()["cart"]["items"] == []


def test_snapshot_checkout_and_wait_for_clear(client):
    response = client.post("/api/snapshot", json={"items": {"apple": 2}})
    assert response.status_code == 200
    assert response.get_json()["cart"]["total_cents"] == 700

    checkout = client.post("/api/checkout")
    assert checkout.status_code == 201
    assert checkout.get_json()["mode"] == "awaiting_clear"
    order = checkout.get_json()["order"]
    order_number_time = datetime.strptime(order["order_number"][3:18], "%Y%m%d-%H%M%S")
    displayed_time = datetime.strptime(order["created_at"], "%Y-%m-%d %H:%M:%S")
    assert abs((displayed_time - order_number_time).total_seconds()) <= 1

    ignored = client.post("/api/snapshot", json={"items": {"banana": 1}})
    assert ignored.status_code == 200
    assert ignored.get_json()["ignored"] is True
    assert ignored.get_json()["cart"]["items"] == []

    cleared = client.post("/api/snapshot", json={"items": {}})
    assert cleared.status_code == 200
    assert cleared.get_json()["ignored"] is False
    assert cleared.get_json()["mode"] == "shopping"

    next_snapshot = client.post("/api/snapshot", json={"items": {"banana": 1}})
    assert next_snapshot.status_code == 200
    assert next_snapshot.get_json()["ignored"] is False
    assert next_snapshot.get_json()["cart"]["item_count"] == 1
    assert next_snapshot.get_json()["cart"]["total_cents"] == 250


def test_checkout_token_retries_same_pending_order_after_visual_checkout(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})

    first = client.post("/api/checkout", json={"checkout_token": "api-token-001"})
    retry = client.post("/api/checkout", json={"checkout_token": "api-token-001"})

    assert first.status_code == 201
    assert retry.status_code == 201
    assert first.get_json()["order"]["payment_status"] == "pending"
    assert retry.get_json()["order"]["order_number"] == first.get_json()["order"]["order_number"]


def test_demo_payment_api_is_server_controlled_and_idempotent(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    created = client.post(
        "/api/checkout", json={"checkout_token": "api-token-002"}
    ).get_json()["order"]

    paid = client.post(
        f"/api/orders/{created['order_number']}/pay",
        json={"payment_method": "wechat_demo", "total_cents": 1},
    )
    repeated = client.post(
        f"/api/orders/{created['order_number']}/pay",
        json={"payment_method": "alipay_demo"},
    )

    assert paid.status_code == 200
    assert paid.get_json()["order"]["total_cents"] == 350
    assert paid.get_json()["order"]["payment_status"] == "paid"
    assert paid.get_json()["order"]["payment_method"] == "wechat_demo"
    assert repeated.get_json()["order"]["payment_number"] == paid.get_json()["order"]["payment_number"]
    assert repeated.get_json()["order"]["payment_method"] == "wechat_demo"


def test_pending_order_can_be_cancelled_through_api(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    created = client.post("/api/checkout").get_json()["order"]

    cancelled = client.post(f"/api/orders/{created['order_number']}/cancel", json={})
    payment = client.post(
        f"/api/orders/{created['order_number']}/pay",
        json={"payment_method": "wechat_demo"},
    )

    assert cancelled.status_code == 200
    assert cancelled.get_json()["order"]["order_status"] == "cancelled"
    assert payment.status_code == 409
    assert payment.get_json()["error_code"] == "PAYMENT_CONFLICT"


def test_paid_http_simulator_order_rearms_the_next_demo_session(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    created = client.post("/api/checkout").get_json()["order"]

    paid = client.post(
        f"/api/orders/{created['order_number']}/pay",
        json={"payment_method": "wechat_demo"},
    )

    assert paid.status_code == 200
    payload = paid.get_json()
    assert payload["order"]["payment_status"] == "paid"
    assert payload["mode"] == "shopping"
    assert payload["device"]["last_snapshot"] == {}
    assert "演示工具已复位" in payload["message"]

    next_demo = client.post("/api/snapshot", json={"items": {"banana": 1}})
    assert next_demo.status_code == 200
    assert next_demo.get_json()["cart"]["item_count"] == 1
    assert next_demo.get_json()["cart"]["items"][0]["recognition_label"] == "banana"


def test_demo_payment_api_rejects_invalid_requests(client):
    malformed_checkout = client.post("/api/checkout", json=[])
    invalid_method = client.post(
        "/api/orders/SC-MISSING/pay", json={"payment_method": "cash"}
    )
    missing_order = client.post(
        "/api/orders/SC-MISSING/pay", json={"payment_method": "wechat_demo"}
    )

    assert malformed_checkout.status_code == 400
    assert malformed_checkout.get_json()["error_code"] == "INVALID_REQUEST"
    assert invalid_method.status_code == 400
    assert invalid_method.get_json()["error_code"] == "INVALID_PAYMENT_METHOD"
    assert missing_order.status_code == 404
    assert missing_order.get_json()["error_code"] == "ORDER_NOT_FOUND"


def test_http_snapshot_is_marked_as_simulation_without_marking_device_online(client):
    response = client.post("/api/snapshot", json={"items": {"apple": 1}})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["cart"]["item_count"] == 1
    assert payload["device"]["connected"] is False
    assert payload["device"]["port"] is None
    assert payload["device"]["last_snapshot_source"] == "http"


def test_state_exposes_default_device_health_fields(client):
    device = client.get("/api/state").get_json()["device"]

    assert device["last_heartbeat_at"] is None
    assert device["responsive"] is False
    assert device["uptime_ms"] is None
    assert device["inference_ok"] is False
    assert device["camera_enabled"] is False
    assert device["qr_enabled"] is False


def test_runtime_heartbeat_updates_device_health_in_state(client):
    runtime = client.application.extensions["cart_runtime"]

    payload = runtime.process_heartbeat(
        {
            "uptime_ms": 120000,
            "inference_ok": True,
            "camera_enabled": True,
            "qr_enabled": False,
        },
        port="COM3",
    )

    assert payload["device"]["connected"] is True
    assert payload["device"]["port"] == "COM3"
    assert payload["device"]["responsive"] is True
    assert payload["device"]["uptime_ms"] == 120000
    assert payload["device"]["inference_ok"] is True
    assert payload["device"]["camera_enabled"] is True
    assert payload["device"]["qr_enabled"] is False
    assert payload["device"]["last_heartbeat_at"] is not None

    state = client.get("/api/state").get_json()["device"]
    assert state["responsive"] is True
    assert state["uptime_ms"] == 120000
    assert state["inference_ok"] is True
    assert state["camera_enabled"] is True
    assert state["qr_enabled"] is False


def test_runtime_heartbeat_can_refresh_wifi_status_after_flask_starts(client):
    runtime = client.application.extensions["cart_runtime"]

    timed_out = runtime.process_heartbeat(
        {
            "uptime_ms": 100000,
            "inference_ok": True,
            "camera_enabled": True,
            "qr_enabled": False,
            "wifi_connected": False,
            "wifi_ip": None,
            "wifi_status": False,
            "wifi_error": "timeout",
        },
        port="COM3",
    )
    payload = runtime.process_heartbeat(
        {
            "uptime_ms": 120000,
            "inference_ok": True,
            "camera_enabled": True,
            "qr_enabled": False,
            "wifi_connected": True,
            "wifi_ip": "172.20.10.2",
            "wifi_status": True,
            "wifi_error": None,
        },
        port="COM3",
    )

    assert timed_out["device"]["wifi_connected"] is False
    assert timed_out["device"]["wifi_error"] == "timeout"
    assert payload["device"]["connected"] is True
    assert payload["device"]["port"] == "COM3"
    assert payload["device"]["wifi_connected"] is True
    assert payload["device"]["wifi_ip"] == "172.20.10.2"

    state = client.get("/api/state").get_json()["device"]
    assert state["wifi_connected"] is True
    assert state["wifi_ip"] == "172.20.10.2"
    assert state["wifi_error"] is None


def test_health_endpoint_is_available_without_user_token(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["server"]["build_id"] == app_module.APP_BUILD_ID
    assert payload["server"]["process_id"] == os.getpid()
    assert Path(payload["server"]["app_path"]).name == "app.py"


def test_state_exposes_current_server_identity(client):
    response = client.get("/api/state")

    assert response.status_code == 200
    server = response.get_json()["server"]
    assert app_module.APP_BUILD_ID == "smart-cart-wechat-wifi-event-v1"
    assert server["build_id"] == app_module.APP_BUILD_ID
    assert server["process_id"] == os.getpid()
    assert Path(server["app_path"]).name == "app.py"
    assert server["serial_reader"]["enabled"] is False


def test_state_exposes_empty_camera_status(client):
    camera = client.get("/api/state").get_json()["camera"]
    assert camera == {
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


def test_video_config_defaults_to_serial_camera_fallback(client):
    response = client.get("/api/video/config")

    assert response.status_code == 200
    assert response.get_json() == {
        "enabled": False,
        "kind": None,
        "url": None,
        "fallback": "/api/camera/frame",
        "error": None,
    }


def test_video_config_switches_desktop_preview_to_live_wifi_stream(video_client):
    receiver = video_client.application.extensions["video_receiver"]
    receiver.set_frame(JPEG, sequence=12, width=640, height=480)

    payload = video_client.get("/api/video/config").get_json()
    state = video_client.get("/api/state").get_json()

    assert payload["enabled"] is True
    assert payload["kind"] == "mjpeg"
    assert payload["url"] == "/api/video/stream"
    assert state["video"] == payload


def test_video_config_accepts_http_mjpeg_stream(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDEO_STREAM_URL", "http://172.20.10.2:8080/stream")
    monkeypatch.setenv("VIDEO_STREAM_KIND", "mjpeg")
    app = create_app(tmp_path / "video.db", start_serial=False)
    app.config.update(TESTING=True)
    client = app.test_client()

    payload = client.get("/api/video/config").get_json()

    assert payload["enabled"] is True
    assert payload["kind"] == "mjpeg"
    assert payload["url"] == "http://172.20.10.2:8080/stream"
    assert client.get("/api/state").get_json()["video"] == payload


@pytest.mark.parametrize(
    ("kind", "url"),
    [
        ("rtsp", "rtsp://172.20.10.2/live"),
        ("mjpeg", "file:///C:/camera.jpg"),
    ],
)
def test_video_config_disables_unsupported_browser_stream(monkeypatch, tmp_path, kind, url):
    monkeypatch.setenv("VIDEO_STREAM_URL", url)
    monkeypatch.setenv("VIDEO_STREAM_KIND", kind)
    app = create_app(tmp_path / "invalid-video.db", start_serial=False)
    app.config.update(TESTING=True)

    payload = app.test_client().get("/api/video/config").get_json()

    assert payload["enabled"] is False
    assert payload["url"] is None
    assert payload["error"]


def test_camera_frame_route_returns_latest_jpeg_without_cache(client):
    store = client.application.extensions["camera_store"]
    missing = client.get("/api/camera/frame")
    assert missing.status_code == 404
    assert missing.get_json() == {
        "error": "camera frame unavailable",
        "error_code": "VIDEO_FRAME_UNAVAILABLE",
    }

    store.update(JPEG)
    response = client.get("/api/camera/frame")
    assert response.status_code == 200
    assert response.content_type == "image/jpeg"
    assert response.data == JPEG
    assert response.headers["Cache-Control"] == "no-store, max-age=0"
    assert response.headers["X-Camera-Sequence"] == "1"

    state = client.get("/api/state").get_json()
    assert state["camera"]["available"] is True
    assert state["camera"]["sequence"] == 1
    assert state["camera"]["byte_size"] == len(JPEG)


def test_create_app_keeps_injected_video_receiver_in_extensions(tmp_path, fake_video_receiver):
    app = create_app(
        tmp_path / "injected-video.db",
        start_serial=False,
        video_receiver=fake_video_receiver,
        start_video=False,
    )
    app.config.update(TESTING=True)
    try:
        assert app.extensions["video_receiver"] is fake_video_receiver
        assert callable(app.extensions["cleanup_video_receiver"])
        assert fake_video_receiver.start_calls == 0
    finally:
        cleanup_app(app)


def test_video_status_reports_receiver_state_without_touching_usb_device(video_client):
    runtime = video_client.application.extensions["cart_runtime"]
    runtime.process_snapshot({"apple": 1}, source="serial", port="COM7")
    receiver = video_client.application.extensions["video_receiver"]
    receiver.mark_disconnected()

    status = video_client.get("/api/video/status")
    state = video_client.get("/api/state")

    assert status.status_code == 200
    assert status.get_json()["stage"] == "disconnected"
    assert status.get_json()["connected"] is False
    assert status.get_json()["enabled"] is False
    assert status.get_json()["target_fps"] == 11
    assert receiver.wait_calls == 0
    assert state.get_json()["device"]["connected"] is True
    assert state.get_json()["device"]["port"] == "COM7"


def test_video_latest_returns_latest_jpeg_with_headers_and_no_cache(video_client):
    receiver = video_client.application.extensions["video_receiver"]
    receiver.set_frame(JPEG, sequence=12, width=640, height=480)

    response = video_client.get("/api/video/latest?sequence=11")

    assert response.status_code == 200
    assert response.content_type == "image/jpeg"
    assert response.data == JPEG
    assert response.headers["Cache-Control"] == "no-store, max-age=0"
    assert response.headers["X-Video-Sequence"] == "12"
    assert response.headers["X-Video-Width"] == "640"
    assert response.headers["X-Video-Height"] == "480"


def test_video_latest_uses_one_atomic_frame_metadata_snapshot(tmp_path):
    receiver = MetadataMixingVideoReceiver()
    app = create_app(
        tmp_path / "atomic-latest.db",
        start_serial=False,
        video_receiver=receiver,
        start_video=False,
    )
    app.config.update(TESTING=True)
    try:
        response = app.test_client().get("/api/video/latest?sequence=50")
    finally:
        cleanup_app(app)

    assert response.status_code == 200
    assert response.data == JPEG
    assert response.headers["X-Video-Sequence"] == "51"
    assert response.headers["X-Video-Width"] == "640"
    assert response.headers["X-Video-Height"] == "480"


def test_video_frame_alias_matches_latest_response(video_client):
    receiver = video_client.application.extensions["video_receiver"]
    receiver.set_frame(JPEG, sequence=13, width=320, height=240)

    response = video_client.get("/api/video/frame?sequence=12")

    assert response.status_code == 200
    assert response.data == JPEG
    assert response.headers["X-Video-Sequence"] == "13"
    assert response.headers["X-Video-Width"] == "320"
    assert response.headers["X-Video-Height"] == "240"


def test_video_latest_returns_204_when_client_already_has_current_frame(video_client):
    receiver = video_client.application.extensions["video_receiver"]
    receiver.set_frame(JPEG, sequence=22)

    response = video_client.get("/api/video/latest?sequence=22")

    assert response.status_code == 204
    assert response.data == b""
    assert response.headers["Cache-Control"] == "no-store, max-age=0"


def test_video_latest_returns_stable_not_found_before_first_frame(video_client):
    response = video_client.get("/api/video/latest")

    assert response.status_code == 404
    assert response.get_json() == {
        "error": "video frame unavailable",
        "error_code": "VIDEO_FRAME_UNAVAILABLE",
    }


def test_multiple_video_latest_clients_can_read_same_frame_without_consuming_it(
    tmp_path, fake_video_receiver
):
    app = create_app(
        tmp_path / "multi-video.db",
        start_serial=False,
        video_receiver=fake_video_receiver,
        start_video=False,
    )
    app.config.update(TESTING=True)
    fake_video_receiver.set_frame(JPEG, sequence=31)

    def fetch_latest(_):
        with app.test_client() as local_client:
            response = local_client.get("/api/video/latest?sequence=0")
            return (
                response.status_code,
                response.data,
                response.headers["X-Video-Sequence"],
            )

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(fetch_latest, range(12)))
    finally:
        cleanup_app(app)

    assert all(result == (200, JPEG, "31") for result in results)


def test_video_stream_waits_for_next_frame_and_yields_multipart_chunk(video_client):
    receiver = video_client.application.extensions["video_receiver"]
    receiver.set_frame(JPEG, sequence=40)

    sender = threading.Thread(
        target=lambda: (time.sleep(0.05), receiver.set_frame(JPEG, sequence=41)),
        daemon=True,
    )
    sender.start()
    response = video_client.get("/api/video/stream?sequence=40", buffered=False)
    try:
        assert response.status_code == 200
        assert response.content_type.startswith("multipart/x-mixed-replace")
        first_chunk = next(response.response)
    finally:
        response.close()
        sender.join(timeout=1.0)

    assert b"--frame" in first_chunk
    assert b"Content-Type: image/jpeg" in first_chunk
    assert b"X-Video-Sequence: 41" in first_chunk
    assert JPEG in first_chunk


def test_video_stream_uses_one_atomic_frame_metadata_snapshot(tmp_path):
    receiver = MetadataMixingVideoReceiver()
    app = create_app(
        tmp_path / "atomic-stream.db",
        start_serial=False,
        video_receiver=receiver,
        start_video=False,
    )
    app.config.update(TESTING=True)
    response = app.test_client().get("/api/video/stream?sequence=50", buffered=False)
    try:
        first_chunk = next(response.response)
    finally:
        response.close()
        cleanup_app(app)

    assert b"X-Video-Sequence: 51" in first_chunk
    assert b"X-Video-Width: 640" in first_chunk
    assert b"X-Video-Height: 480" in first_chunk


def test_video_stream_continues_after_timeout_then_stops_on_receiver_shutdown(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(app_module, "VIDEO_STREAM_WAIT_TIMEOUT_SECONDS", 0.02)
    receiver = StreamShutdownVideoReceiver()
    app = create_app(
        tmp_path / "stream-shutdown.db",
        start_serial=False,
        video_receiver=receiver,
        start_video=True,
    )
    app.config.update(TESTING=True)

    def consume_stream():
        with app.test_client() as local_client:
            response = local_client.get(
                "/api/video/stream?sequence=0",
                buffered=False,
            )
            return list(response.response)

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(consume_stream)
            assert wait_until(lambda: receiver.wait_calls >= 2)
            receiver.stop()
            assert future.result(timeout=1.0) == []
    finally:
        cleanup_app(app)


@pytest.mark.parametrize(
    "payload, expected_error",
    [
        (None, "request body must be an object"),
        ([], "request body must be an object"),
        ({}, "command must be one of START, STOP, or TARGET_FPS"),
        ({"command": ""}, "command must be one of START, STOP, or TARGET_FPS"),
        ({"command": "PAUSE"}, "command must be one of START, STOP, or TARGET_FPS"),
        (
            {"command": "START", "target_fps": 10},
            "target_fps is only allowed for TARGET_FPS",
        ),
        ({"command": "TARGET_FPS"}, "target_fps must be one of 10, 11, 12, 15, or 20"),
        (
            {"command": "TARGET_FPS", "target_fps": 13},
            "target_fps must be one of 10, 11, 12, 15, or 20",
        ),
        (
            {"command": "TARGET_FPS", "target_fps": True},
            "target_fps must be one of 10, 11, 12, 15, or 20",
        ),
    ],
)
def test_video_control_rejects_malformed_requests(
    video_client, payload, expected_error
):
    response = video_client.post("/api/video/control", json=payload)

    assert response.status_code == 400
    assert response.get_json() == {
        "error": expected_error,
        "error_code": "INVALID_REQUEST",
    }


def test_video_control_maps_receiver_rejection_to_stable_error(video_client):
    receiver = video_client.application.extensions["video_receiver"]
    receiver.queue_control_result(
        {
            "accepted": False,
            "command": "START",
            "reason": "offline",
        }
    )

    response = video_client.post("/api/video/control", json={"command": "START"})

    assert response.status_code == 409
    assert response.get_json() == {
        "error": "video control rejected: offline",
        "error_code": "VIDEO_CONTROL_REJECTED",
    }


def test_video_control_returns_receiver_payload_for_valid_commands(video_client):
    receiver = video_client.application.extensions["video_receiver"]

    response = video_client.post(
        "/api/video/control",
        json={"command": "TARGET_FPS", "target_fps": 11},
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "accepted": True,
        "command": "TARGET_FPS",
        "target_fps": 11,
    }
    assert receiver.sent_controls[-1] == ("TARGET_FPS", 11)


def test_app_owned_video_receiver_starts_and_cleans_up_without_port_leak(monkeypatch, tmp_path):
    port = reserve_tcp_port()
    monkeypatch.setenv("VIDEO_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("VIDEO_PORT", str(port))

    app = create_app(tmp_path / "owned-video.db", start_serial=False, start_video=True)
    app.config.update(TESTING=True)
    receiver = app.extensions["video_receiver"]

    try:
        assert isinstance(receiver, WiFiVideoReceiver)
        assert wait_until(lambda: receiver.status()["stage"] in {"disconnected", "reconnecting"})
        assert receiver.address[1] == port
    finally:
        cleanup_app(app)

    replacement = WiFiVideoReceiver(host="127.0.0.1", port=port)
    try:
        replacement.start()
        assert replacement.address[1] == port
    finally:
        replacement.stop()


def test_video_bind_failure_degrades_without_blocking_state_api(
    caplog, monkeypatch, tmp_path
):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        monkeypatch.setenv("VIDEO_BIND_HOST", "127.0.0.1")
        monkeypatch.setenv("VIDEO_PORT", str(port))

        app = create_app(
            tmp_path / "video-bind-failure.db",
            start_serial=False,
            start_video=True,
        )

        app.config.update(TESTING=True)
        try:
            runtime = app.extensions["cart_runtime"]
            runtime.process_snapshot({"apple": 1}, source="serial", port="COM8")
            client = app.test_client()

            status = client.get("/api/video/status")
            state = client.get("/api/state")

            assert app.extensions["video_start_error"]
            assert status.status_code == 200
            assert status.get_json()["stage"] == "error"
            assert status.get_json()["running"] is False
            assert status.get_json()["start_error"] == app.extensions["video_start_error"]
            assert state.status_code == 200
            assert state.get_json()["device"]["connected"] is True
            assert state.get_json()["device"]["port"] == "COM8"
            assert any(
                "WiFi video receiver failed to start" in message
                for message in caplog.messages
            )
        finally:
            cleanup_app(app)


def test_serial_snapshot_is_marked_as_hardware(client):
    runtime = client.application.extensions["cart_runtime"]

    payload = runtime.process_snapshot({"apple": 1}, source="serial", port="COM3")

    assert payload["device"]["connected"] is True
    assert payload["device"]["port"] == "COM3"
    assert payload["device"]["last_snapshot_source"] == "serial"


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"items": []},
        {"items": {"apple": -1}},
        {"items": {"apple": True}},
    ],
)
def test_snapshot_rejects_malformed_payloads(client, payload):
    response = client.post("/api/snapshot", json=payload)
    assert response.status_code == 400
    assert "error" in response.get_json()


def test_checkout_rejects_empty_cart(client):
    response = client.post("/api/checkout")
    assert response.status_code == 409
    assert "error" in response.get_json()


def test_checkout_rejects_when_not_in_shopping_mode(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    first = client.post("/api/checkout")
    assert first.status_code == 201

    second = client.post("/api/checkout")
    assert second.status_code == 409
    assert "error" in second.get_json()


def test_runtime_suppresses_duplicate_qr_event(client):
    runtime = client.application.extensions["cart_runtime"]

    runtime.process_qr_event("SCART:9001", port="COM3")
    runtime.process_qr_event("SCART:9001", port="COM3")

    state = client.get("/api/state").get_json()
    assert state["cart"]["item_count"] == 1
    assert state["cart"]["items"][0]["sku"] == "9001"
    assert state["qr"]["last_sku"] == "9001"
    assert state["qr"]["last_result"] == "平板电脑"


def test_remove_qr_api_rejects_visual_only_product(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    products = client.get("/api/products").get_json()["products"]
    apple_id = next(product["id"] for product in products if product["sku"] == "1001")

    response = client.post(
        f"/api/cart/items/{apple_id}/remove-qr",
        json={"quantity": 1},
    )

    assert response.status_code == 409
    assert "移出摄像头" in response.get_json()["error"]


def test_qr_only_checkout_returns_directly_to_shopping_mode(client):
    runtime = client.application.extensions["cart_runtime"]
    runtime.process_qr_event("SCART:9001", port="COM3")

    response = client.post("/api/checkout")

    assert response.status_code == 201
    assert response.get_json()["mode"] == "shopping"


def test_zero_quantity_visual_snapshot_does_not_block_qr_only_checkout(client):
    runtime = client.application.extensions["cart_runtime"]
    runtime.process_qr_event("SCART:9001", port="COM3")
    client.post("/api/snapshot", json={"items": {"apple": 0}})

    response = client.post("/api/checkout")

    assert response.status_code == 201
    assert response.get_json()["mode"] == "shopping"


@pytest.mark.parametrize("payload", [[], 1, "invalid"])
def test_remove_qr_api_rejects_non_object_bodies(client, payload):
    response = client.post("/api/cart/items/1/remove-qr", json=payload)

    assert response.status_code == 400
    assert response.get_json()["error"] == "request body must be an object"


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5, "1"])
def test_remove_qr_api_rejects_invalid_quantities_as_bad_requests(client, quantity):
    response = client.post("/api/cart/items/1/remove-qr", json={"quantity": quantity})

    assert response.status_code == 400
    assert response.get_json()["error"] == "quantity must be a positive integer"


def test_products_orders_and_state_routes_return_json(client):
    products = client.get("/api/products")
    assert products.status_code == 200
    assert any(item["recognition_label"] == "apple" for item in products.get_json()["products"])

    orders = client.get("/api/orders")
    assert orders.status_code == 200
    assert orders.get_json()["orders"] == []

    state = client.get("/api/state")
    assert state.status_code == 200
    payload = state.get_json()
    assert payload["mode"] == "shopping"
    assert payload["cart"]["items"] == []


def test_order_detail_returns_complete_snapshot_with_item_fields(client):
    client.post("/api/snapshot", json={"items": {"apple": 2, "banana": 1}})
    checkout = client.post("/api/checkout")
    created_order = checkout.get_json()["order"]

    response = client.get(f"/api/orders/{created_order['order_number']}")

    assert response.status_code == 200
    assert response.get_json() == {"order": created_order}
    assert [item["recognition_label"] for item in response.get_json()["order"]["items"]] == [
        "apple",
        "banana",
    ]
    assert response.get_json()["order"]["items"][0]["quantity"] == 2
    assert response.get_json()["order"]["items"][0]["subtotal_cents"] == 700
    assert response.get_json()["order"]["items"][0]["unit_price_display"]
    assert response.get_json()["order"]["items"][0]["subtotal_display"]


def test_order_detail_returns_stable_not_found_error(client):
    response = client.get("/api/orders/SC-MISSING")

    assert response.status_code == 404
    assert response.get_json() == {
        "error": "order not found",
        "error_code": "ORDER_NOT_FOUND",
    }


def test_api_state_returns_generic_json_500_when_runtime_fails(monkeypatch, tmp_path):
    app = create_app(tmp_path / "cart.db", start_serial=False)
    app.config.update(TESTING=True)
    runtime = app.extensions["cart_runtime"]

    def fail_get_state():
        raise RuntimeError("database connection exploded")

    monkeypatch.setattr(runtime, "get_state", fail_get_state)

    response = app.test_client().get("/api/state")

    assert response.status_code == 500
    assert response.content_type == "application/json"
    assert response.get_json() == {
        "error": "internal server error",
        "error_code": "INTERNAL_ERROR",
    }


def test_clear_cart_waits_for_visible_items_to_leave_the_camera(client):
    client.post("/api/snapshot", json={"items": {"apple": 2, "banana": 1}})

    cleared = client.post("/api/cart/clear")
    assert cleared.status_code == 200
    payload = cleared.get_json()
    assert payload["mode"] == "awaiting_clear"
    assert payload["cart"]["items"] == []

    client.post("/api/snapshot", json={"items": {"apple": 1}})
    client.post("/api/checkout")
    awaiting_clear = client.post("/api/cart/clear")
    assert awaiting_clear.status_code == 200
    assert awaiting_clear.get_json()["mode"] == "awaiting_clear"


def test_voice_command_returns_cart_summary(client):
    client.post("/api/snapshot", json={"items": {"apple": 2, "banana": 1}})
    response = client.post(
        "/api/voice/command",
        json={"text": SUPPORTED_INTENTS["cart_summary"][0]},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "cart_summary"
    assert payload["action"] == "none"
    assert payload["text"] == "当前购物车有苹果2个、香蕉1个，总价¥9.50。"
    assert payload["state"]["cart"]["item_count"] == 3


def test_ranked_item_query_does_not_start_remove_confirmation(client, monkeypatch):
    class UnexpectedDeepSeekCall:
        def understand(self, text, state):
            raise AssertionError("纯查询不应调用 DeepSeek 删除理解")

    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: UnexpectedDeepSeekCall())
    client.post(
        "/api/snapshot",
        json={"items": {"laptop": 1, "keyboard": 1}},
    )

    response = client.post(
        "/api/voice/command",
        json={"text": "最便宜的商品是什么"},
    )
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["intent"] == "cart_summary"
    assert payload["action"] == "none"
    assert payload.get("confirmation_required") is not True
    assert "键盘" in payload["text"]
    assert "¥129.00" in payload["text"]
    assert payload["state"]["cart"]["item_count"] == 2


def test_named_product_price_query_does_not_return_cart_total(client, monkeypatch):
    class UnexpectedDeepSeekCall:
        def understand(self, text, state):
            raise AssertionError("商品价格查询不应调用 DeepSeek")

    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: UnexpectedDeepSeekCall())
    client.post("/api/snapshot", json={"items": {"keyboard": 1, "laptop": 1}})

    response = client.post("/api/voice/command", json={"text": "键盘多少钱"})
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["intent"] == "product_price"
    assert payload["action"] == "none"
    assert "键盘单价¥129.00" in payload["text"]
    assert "当前购物车有1件" in payload["text"]
    assert "总价" not in payload["text"]


def test_consumer_query_rejects_merchant_data_before_deepseek(client, monkeypatch):
    class UnexpectedDeepSeekCall:
        def understand(self, text, state):
            raise AssertionError("用户端商家数据问题不应调用 DeepSeek")

    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: UnexpectedDeepSeekCall())
    response = client.post("/api/voice/command", json={"text": "今天销售额是多少"})
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["intent"] == "help"
    assert payload["action"] == "none"
    assert payload["text"].startswith("我可以帮你查询商品价格、管理购物车、查看订单和办理结算。")
    assert payload["state"]["cart"]["item_count"] == 0


def test_voice_command_can_clear_cart(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    response = client.post(
        "/api/voice/command",
        json={"text": SUPPORTED_INTENTS["clear_cart"][0]},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "clear_cart"
    assert payload["action"] == "clear_cart"
    assert payload["confirmation_required"] is True
    assert payload["confirmation_token"]
    assert payload["state"]["cart"]["item_count"] == 1

    confirmed = client.post(
        "/api/voice/command",
        json={
            "text": "确认",
            "confirmation_token": payload["confirmation_token"],
            "confirmed": True,
        },
    )
    assert confirmed.status_code == 200
    assert confirmed.get_json()["state"]["cart"]["items"] == []


def test_voice_command_can_checkout(client):
    client.post("/api/snapshot", json={"items": {"apple": 1}})
    response = client.post(
        "/api/voice/command",
        json={"text": SUPPORTED_INTENTS["checkout"][0]},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "checkout"
    assert payload["action"] == "checkout"
    assert payload["confirmation_required"] is True

    confirmed = client.post(
        "/api/voice/command",
        json={
            "text": "确认",
            "confirmation_token": payload["confirmation_token"],
            "confirmed": True,
        },
    )
    assert confirmed.status_code == 201
    confirmed_payload = confirmed.get_json()
    assert confirmed_payload["state"]["mode"] == "awaiting_clear"
    assert confirmed_payload["order"]["payment_status"] == "pending"
    assert confirmed_payload["payment_required"] is True
    assert confirmed_payload["text"].startswith("订单已创建，请完成模拟支付。订单号SC-")


@pytest.mark.parametrize(
    "text",
    [
        "清空",
        "支付宝",
        "我不买了帮我结算",
        "别帮我付款",
        "不要清空购物车",
        "不清空购物车",
        "别删掉购物车里的东西",
        "请勿清空购物车",
        "我不想清空购物车",
        "请勿结算",
        "不能帮我结算",
        "帮我看看支付状态",
        "查询支付记录",
        "帮我查看支付密码",
        "可以看看支付功能吗",
        "没必要清空购物车",
    ],
)
def test_voice_command_unsafe_phrase_returns_help_without_mutating_cart(client, text):
    client.post("/api/snapshot", json={"items": {"apple": 1}})

    response = client.post("/api/voice/command", json={"text": text})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "help"
    assert payload["action"] == "none"
    assert payload["state"]["cart"]["item_count"] == 1

    fresh_state = client.get("/api/state")
    fresh_orders = client.get("/api/orders")

    assert fresh_state.status_code == 200
    cart = fresh_state.get_json()["cart"]
    assert cart["item_count"] == 1
    assert len(cart["items"]) == 1
    assert cart["items"][0]["recognition_label"] == "apple"
    assert cart["items"][0]["quantity"] == 1
    assert fresh_orders.status_code == 200
    assert fresh_orders.get_json()["orders"] == []


def test_voice_command_checkout_failure_is_spoken_response(client):
    response = client.post(
        "/api/voice/command",
        json={"text": SUPPORTED_INTENTS["checkout"][0]},
    )

    assert response.status_code == 409
    payload = response.get_json()
    assert payload["intent"] == "checkout"
    assert payload["action"] == "checkout"
    assert payload["error_code"] == "CART_CONFLICT"
    assert payload["text"] == "购物车为空，无法下单"
    assert payload["state"]["cart"]["items"] == []


def test_voice_command_unknown_text_returns_readable_help(client):
    response = client.post("/api/voice/command", json={"text": "随便问一句"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["intent"] == "help"
    assert payload["action"] == "none"
    assert "确认后" in payload["text"]


def test_deepseek_fallback_uses_server_owned_cart_total(client, monkeypatch):
    service = FakeDeepSeekService(
        {
            "intent": "cart_total",
            "action": "none",
            "reply": "当前需要支付5元。",
            "target_label": None,
            "quantity": 1,
        }
    )
    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: service)
    client.post("/api/snapshot", json={"items": {"apple": 1}})

    response = client.post("/api/voice/command", json={"text": "麻烦帮我算一下这次要准备几张钞票"})

    assert response.status_code == 200
    assert response.get_json()["intent"] == "cart_total"
    assert response.get_json()["text"] == "当前购物车共1件，总价¥3.50。"
    assert service.calls[0][0] == "麻烦帮我算一下这次要准备几张钞票"


def test_deepseek_mutation_requires_confirmation(client, monkeypatch):
    service = FakeDeepSeekService(
        {
            "intent": "remove_item",
            "action": "remove_item",
            "reply": "可以移除矿泉水。",
            "target_label": "apple",
            "quantity": 1,
        }
    )
    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: service)
    client.post("/api/snapshot", json={"items": {"apple": 1}})

    response = client.post("/api/voice/command", json={"text": "把刚才那个删掉"})
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["confirmation_required"] is True
    assert payload["state"]["cart"]["item_count"] == 1

    confirmed = client.post(
        "/api/voice/command",
        json={
            "text": "确认",
            "confirmation_token": payload["confirmation_token"],
            "confirmed": True,
        },
    )
    assert confirmed.status_code == 200
    assert confirmed.get_json()["state"]["cart"]["items"] == []


def test_ranked_item_deletion_targets_only_the_most_expensive_item(client):
    client.post(
        "/api/snapshot",
        json={"items": {"apple": 1, "laptop": 1, "keyboard": 1}},
    )

    response = client.post(
        "/api/voice/command",
        json={"text": "帮我删除最贵的商品"},
    )
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["intent"] == "remove_item"
    assert payload["action"] == "remove_item"
    assert payload["confirmation_required"] is True
    assert "笔记本电脑" in payload["text"]
    assert payload["state"]["cart"]["item_count"] == 3

    confirmed = client.post(
        "/api/voice/command",
        json={
            "text": "确认",
            "confirmation_token": payload["confirmation_token"],
            "confirmed": True,
        },
    )
    remaining = confirmed.get_json()["state"]["cart"]["items"]

    assert confirmed.status_code == 200
    assert [item["recognition_label"] for item in remaining] == ["apple", "keyboard"]


def test_ranked_item_deletion_overrides_an_incorrect_deepseek_clear_result(
    client, monkeypatch
):
    service = FakeDeepSeekService(
        {
            "intent": "clear_cart",
            "action": "clear_cart",
            "reply": "将清空购物车。",
            "target_label": None,
            "quantity": 1,
        }
    )
    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: service)
    client.post("/api/snapshot", json={"items": {"apple": 1, "keyboard": 1}})

    response = client.post(
        "/api/voice/command",
        json={"text": "请删除价格最高的商品"},
    )
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["intent"] == "remove_item"
    assert payload["action"] == "remove_item"
    assert "键盘" in payload["text"]
    assert payload["state"]["cart"]["item_count"] == 2


def test_voice_transcribe_rejects_missing_audio(client):
    response = client.post("/api/voice/transcribe")

    assert response.status_code == 400
    assert response.get_json()["error_code"] == "INVALID_AUDIO"


def test_voice_transcribe_returns_provider_text(client, monkeypatch):
    service = FakeVoiceService()
    monkeypatch.setattr(app_module, "get_voice_service", lambda: service, raising=False)

    response = client.post(
        "/api/voice/transcribe",
        data={"audio": (io.BytesIO(b"wav-data"), "command.wav")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert response.get_json() == {"text": "当前购物车有什么？"}
    assert service.transcribe_calls == [(b"wav-data", "wav", 16000)]


def test_voice_transcribe_rejects_oversized_audio(client, monkeypatch):
    service = FakeVoiceService()
    monkeypatch.setattr(app_module, "get_voice_service", lambda: service, raising=False)

    response = client.post(
        "/api/voice/transcribe",
        data={"audio": (io.BytesIO(b"x" * (2 * 1024 * 1024 + 1)), "command.wav")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 413
    assert response.get_json()["error_code"] == "INVALID_AUDIO"
    assert service.transcribe_calls == []


def test_voice_transcribe_maps_provider_configuration_error(client, monkeypatch):
    def unavailable_service():
        raise VoiceServiceConfigurationError("credentials missing")

    monkeypatch.setattr(app_module, "get_voice_service", unavailable_service, raising=False)
    response = client.post(
        "/api/voice/transcribe",
        data={"audio": (io.BytesIO(b"wav-data"), "command.wav")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 503
    assert response.get_json()["error_code"] == "VOICE_NOT_CONFIGURED"
    assert response.headers["X-Voice-Error-Code"] == "VOICE_NOT_CONFIGURED"


def test_voice_speak_returns_mpeg_without_cache(client, monkeypatch):
    service = FakeVoiceService(audio=b"ID3-audio")
    monkeypatch.setattr(app_module, "get_voice_service", lambda: service, raising=False)

    response = client.get("/api/voice/speak?text=%E8%B4%AD%E7%89%A9%E8%BD%A6")

    assert response.status_code == 200
    assert response.mimetype == "audio/mpeg"
    assert response.data == b"ID3-audio"
    assert response.headers["Cache-Control"] == "no-store, max-age=0"
    assert service.synthesize_calls == [("购物车", 0, 5)]


def test_voice_speak_rejects_empty_text(client):
    response = client.get("/api/voice/speak?text=")

    assert response.status_code == 400
    assert response.get_json()["error_code"] == "VOICE_TEXT_EMPTY"


def test_voice_speak_maps_provider_errors(client, monkeypatch):
    service = FakeVoiceService()

    def provider_error(text, voice=0, speed=5):
        raise VoiceServiceRequestError("provider unavailable")

    monkeypatch.setattr(service, "synthesize", provider_error)
    monkeypatch.setattr(app_module, "get_voice_service", lambda: service, raising=False)

    response = client.get("/api/voice/speak?text=%E8%B4%AD%E7%89%A9%E8%BD%A6")

    assert response.status_code == 502
    assert response.get_json()["error_code"] == "VOICE_PROVIDER_ERROR"
    assert response.headers["X-Voice-Error-Code"] == "VOICE_PROVIDER_ERROR"
