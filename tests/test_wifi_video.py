import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import socket
import struct
import threading
import time
import zlib

import pytest

from zhigou.infrastructure.wifi_video import (
    MAX_BODY_LENGTH,
    PROTOCOL_VERSION,
    TYPE_CONTROL,
    TYPE_CONTROL_ACK,
    TYPE_HEARTBEAT,
    TYPE_JPEG,
    LatestFrameStore,
    RecordParser,
    VideoProtocolError,
    WiFiVideoReceiver,
    encode_record,
    validate_jpeg_payload,
)


VALID_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8U"
    "HRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgN"
    "DRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIy"
    "MjIyMjL/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQF"
    "BgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEI"
    "I0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNk"
    "ZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLD"
    "xMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEB"
    "AQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJB"
    "UQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZH"
    "SElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaan"
    "qKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oA"
    "DAMBAAIRAxEAPwDxGiiitjI//9k="
)
CORRUPT_BUT_STRUCTURAL_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8U"
    "HRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgN"
    "DRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIy"
    "MjIyMjL/wAARAAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQF"
    "BgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEI"
    "I0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNk"
    "ZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLD"
    "xMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEB"
    "AQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJB"
    "UQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZH"
    "SElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaan"
    "qKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oA"
    "DAMBAAIRAxEAPwDxGiiitjI//9k="
)

JPEG_A = VALID_JPEG
JPEG_B = VALID_JPEG
JPEG_C = VALID_JPEG
JPEG_D = VALID_JPEG


class FakeClock:
    def __init__(self, start=100.0):
        self.value = float(start)

    def __call__(self):
        return self.value


def decode_single(data):
    parser = RecordParser()
    records = parser.feed(data)
    assert len(records) == 1
    return records[0]


def jpeg_record(sequence, payload):
    return encode_record(TYPE_JPEG, sequence, 640, 480, payload)


def wait_until(predicate, timeout=1.5, interval=0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return False


def recv_exact(sock, size):
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise AssertionError("socket closed before expected bytes arrived")
        chunks.extend(chunk)
    return bytes(chunks)


def recv_record(sock):
    length_prefix = recv_exact(sock, 4)
    body_length = struct.unpack("!I", length_prefix)[0]
    return decode_single(length_prefix + recv_exact(sock, body_length))


def send_records(address, records):
    with socket.create_connection(address, timeout=1.0) as sock:
        for record in records:
            sock.sendall(record)


@pytest.fixture
def receiver():
    active = WiFiVideoReceiver(host="127.0.0.1", port=0, stale_after=0.25)
    active.start()
    try:
        assert wait_until(lambda: active.address[1] > 0)
        yield active
    finally:
        active.stop()


def test_encode_record_uses_network_order_length_and_crc32():
    payload = b'{"command":"START"}'
    encoded = encode_record(TYPE_CONTROL, 9, 0, 0, payload)

    body_length = struct.unpack("!I", encoded[:4])[0]
    record_type, version, sequence, width, height, payload_crc32 = struct.unpack(
        "!BBIHHI",
        encoded[4:18],
    )

    assert body_length == len(encoded) - 4
    assert record_type == TYPE_CONTROL
    assert version == PROTOCOL_VERSION
    assert sequence == 9
    assert width == 0
    assert height == 0
    assert payload_crc32 == (zlib.crc32(payload) & 0xFFFFFFFF)
    assert encoded[18:] == payload


def test_parser_accepts_split_and_coalesced_records():
    first = encode_record(TYPE_HEARTBEAT, 1, 0, 0, b"")
    second = encode_record(TYPE_JPEG, 2, 640, 480, JPEG_A)
    parser = RecordParser()

    assert parser.feed(first[:3]) == []

    records = parser.feed(first[3:] + second)

    assert [record.sequence for record in records] == [1, 2]
    assert [record.record_type for record in records] == [TYPE_HEARTBEAT, TYPE_JPEG]
    assert records[1].payload == JPEG_A


def test_parser_rejects_unrecoverable_length():
    parser = RecordParser(max_body_length=1024)

    with pytest.raises(VideoProtocolError, match="length"):
        parser.feed(struct.pack("!I", 2048))


def test_parser_rejects_invalid_protocol_version():
    encoded = bytearray(encode_record(TYPE_CONTROL_ACK, 3, 0, 0, b"{}"))
    encoded[5] = 2
    parser = RecordParser()

    with pytest.raises(VideoProtocolError, match="version"):
        parser.feed(bytes(encoded))


def test_parser_rejects_unknown_record_type():
    encoded = bytearray(encode_record(TYPE_CONTROL_ACK, 4, 0, 0, b"{}"))
    encoded[4] = 9
    parser = RecordParser()

    with pytest.raises(VideoProtocolError, match="type"):
        parser.feed(bytes(encoded))


def test_parser_rejects_length_smaller_than_header():
    parser = RecordParser(max_body_length=MAX_BODY_LENGTH)

    with pytest.raises(VideoProtocolError, match="length"):
        parser.feed(struct.pack("!I", 8))


def test_parser_protocol_error_preserves_completed_records_from_same_feed():
    parser = RecordParser(max_body_length=MAX_BODY_LENGTH)
    good = jpeg_record(6, JPEG_A)

    with pytest.raises(VideoProtocolError, match="length") as excinfo:
        parser.feed(good + struct.pack("!I", MAX_BODY_LENGTH + 1))

    assert [record.sequence for record in excinfo.value.completed_records] == [6]


def test_crc_failure_is_counted_without_replacing_latest_frame():
    store = LatestFrameStore()
    good = decode_single(encode_record(TYPE_JPEG, 7, 640, 480, JPEG_A))
    bad = replace(good, sequence=8, payload_crc32=0)

    assert store.accept(good) is True
    assert store.accept(bad) is False
    assert store.get_frame() == (JPEG_A, 7)
    assert store.status()["crc_errors"] == 1


def test_corrupt_jpeg_can_pass_structure_check_but_fail_decoder():
    assert validate_jpeg_payload(CORRUPT_BUT_STRUCTURAL_JPEG) == CORRUPT_BUT_STRUCTURAL_JPEG


def test_store_rejects_decoder_invalid_jpeg():
    store = LatestFrameStore()
    good = decode_single(encode_record(TYPE_JPEG, 10, 640, 480, JPEG_A))
    bad = decode_single(
        encode_record(TYPE_JPEG, 11, 640, 480, CORRUPT_BUT_STRUCTURAL_JPEG)
    )

    assert store.accept(good) is True
    assert store.accept(bad) is False
    assert store.get_frame() == (JPEG_A, 10)

    status = store.status()
    assert status["jpeg_content_errors"] == 1
    assert status["sequence"] == 10
    assert status["last_record_sequence"] == 11


def test_store_separates_jpeg_marker_errors_from_decoder_errors():
    store = LatestFrameStore()
    bad_markers = decode_single(encode_record(TYPE_JPEG, 11, 640, 480, b"bad-jpeg"))

    assert store.accept(bad_markers) is False

    status = store.status()
    assert status["jpeg_marker_errors"] == 1
    assert status["jpeg_content_errors"] == 0


def test_store_tracks_duplicate_out_of_order_and_drop_gap_with_wraparound():
    store = LatestFrameStore()

    first = decode_single(encode_record(TYPE_JPEG, 0xFFFFFFFF, 640, 480, JPEG_A))
    wrapped = decode_single(encode_record(TYPE_HEARTBEAT, 0, 0, 0, b""))
    gap = decode_single(encode_record(TYPE_JPEG, 2, 640, 480, JPEG_C))
    late = decode_single(encode_record(TYPE_JPEG, 1, 640, 480, JPEG_D))

    assert store.accept(first) is True
    assert store.accept(wrapped) is True
    duplicate = replace(first, sequence=0)
    assert store.accept(duplicate) is False
    assert store.accept(gap) is True
    assert store.accept(late) is False

    status = store.status()
    assert store.get_frame() == (JPEG_C, 2)
    assert status["accepted_frames"] == 2
    assert status["overwritten_frames"] == 1
    assert status["duplicate_frames"] == 1
    assert status["out_of_order_frames"] == 1
    assert status["dropped_frames"] == 1
    assert status["sequence"] == 2
    assert status["last_record_sequence"] == 2


def test_store_uses_global_record_sequence_for_gap_accounting():
    store = LatestFrameStore()

    assert store.accept(decode_single(encode_record(TYPE_JPEG, 10, 640, 480, JPEG_A))) is True
    assert store.accept(decode_single(encode_record(TYPE_HEARTBEAT, 11, 0, 0, b""))) is True
    assert store.accept(decode_single(encode_record(TYPE_JPEG, 12, 640, 480, JPEG_B))) is True

    status = store.status()
    assert status["dropped_frames"] == 0
    assert status["last_record_sequence"] == 12
    assert status["sequence"] == 12
    assert store.get_frame() == (JPEG_B, 12)


def test_crc_valid_but_content_invalid_record_does_not_look_like_network_loss():
    store = LatestFrameStore()

    assert store.accept(decode_single(encode_record(TYPE_JPEG, 20, 640, 480, JPEG_A))) is True
    assert store.accept(
        decode_single(
            encode_record(TYPE_JPEG, 21, 640, 480, CORRUPT_BUT_STRUCTURAL_JPEG)
        )
    ) is False
    assert store.accept(decode_single(encode_record(TYPE_JPEG, 22, 640, 480, JPEG_B))) is True

    status = store.status()
    assert status["jpeg_content_errors"] == 1
    assert status["dropped_frames"] == 0
    assert status["last_record_sequence"] == 22
    assert store.get_frame() == (JPEG_B, 22)


def test_store_rejects_oversized_declared_jpeg_without_replacing_latest_frame():
    store = LatestFrameStore()
    good = decode_single(encode_record(TYPE_JPEG, 30, 640, 480, JPEG_A))
    oversized = decode_single(encode_record(TYPE_JPEG, 31, 20000, 20000, JPEG_B))

    assert store.accept(good) is True
    assert store.accept(oversized) is False

    status = store.status()
    assert store.get_frame() == (JPEG_A, 30)
    assert status["jpeg_content_errors"] == 1
    assert status["sequence"] == 30
    assert status["last_record_sequence"] == 31


def test_status_uses_monotonic_time_only_for_freshness():
    clock = FakeClock()
    store = LatestFrameStore(clock=clock, stale_after_seconds=5.0, fps_window=3)
    heartbeat = decode_single(encode_record(TYPE_HEARTBEAT, 1, 0, 0, b""))

    assert store.accept(heartbeat, received_at="2026-08-02T12:00:00") is True
    initial = store.status()
    assert initial["last_heartbeat_monotonic"] == 100.0
    assert initial["last_heartbeat_received_at"] == "2026-08-02T12:00:00"
    assert initial["last_record_received_at"] == "2026-08-02T12:00:00"

    clock.value = 100.5
    assert store.accept(
        decode_single(encode_record(TYPE_JPEG, 2, 640, 480, JPEG_A)),
        received_at="2026-08-02T12:00:01",
    ) is True
    clock.value = 101.5
    assert store.accept(
        decode_single(encode_record(TYPE_JPEG, 3, 640, 480, JPEG_B)),
        received_at="2026-08-02T12:00:02",
    ) is True
    clock.value = 102.0
    assert store.accept(
        decode_single(encode_record(TYPE_JPEG, 4, 640, 480, JPEG_C)),
        received_at="2026-08-02T12:00:03",
    ) is True
    clock.value = 102.5
    assert store.accept(
        decode_single(encode_record(TYPE_JPEG, 5, 640, 480, JPEG_D)),
        received_at="2026-08-02T12:00:04",
    ) is True

    live = store.status(now=102.5)

    assert live["actual_fps"] == 1.5
    assert live["frame_interval_ms"] == 667
    assert live["stale"] is False
    assert live["last_record_monotonic"] == 102.5
    assert live["last_frame_monotonic"] == 102.5
    assert live["last_frame_received_at"] == "2026-08-02T12:00:04"
    assert live["last_record_received_at"] == "2026-08-02T12:00:04"
    assert live["last_heartbeat_received_at"] == "2026-08-02T12:00:00"

    stale = store.status(now=107.6)
    assert stale["stale"] is True
    assert stale["last_heartbeat_monotonic"] == 100.0


def test_status_smooths_bursty_arrivals_over_three_seconds():
    clock = FakeClock()
    store = LatestFrameStore(
        clock=clock,
        fps_window_seconds=3.0,
        jpeg_decoder=lambda payload: payload,
    )

    arrival_times = [
        100.00, 100.01, 100.02,
        100.30, 100.31, 100.32,
        100.60, 100.61, 100.62,
        100.90, 100.91, 100.92,
        101.20, 101.21, 101.22,
        101.50, 101.51, 101.52,
        101.80, 101.81, 101.82,
        102.10, 102.11, 102.12,
        102.40, 102.41, 102.42,
        102.70, 102.71, 102.72,
    ]
    for sequence, timestamp in enumerate(arrival_times, start=1):
        clock.value = timestamp
        record = decode_single(
            encode_record(TYPE_JPEG, sequence, 640, 480, JPEG_A)
        )
        assert store.accept(record) is True

    status = store.status()

    assert 10.0 <= status["actual_fps"] <= 11.0
    assert 90 <= status["frame_interval_ms"] <= 100


def test_status_reports_zero_fps_after_the_measurement_window_goes_quiet():
    clock = FakeClock()
    store = LatestFrameStore(
        clock=clock,
        fps_window_seconds=3.0,
        jpeg_decoder=lambda payload: payload,
    )

    for sequence, timestamp in enumerate((100.0, 100.1), start=1):
        clock.value = timestamp
        record = decode_single(
            encode_record(TYPE_JPEG, sequence, 640, 480, JPEG_A)
        )
        assert store.accept(record) is True

    assert store.status()["actual_fps"] == 10.0

    clock.value = 103.2
    quiet = store.status()

    assert quiet["actual_fps"] == 0.0
    assert quiet["frame_interval_ms"] is None


def test_status_restarts_fps_window_after_a_long_frame_gap():
    clock = FakeClock()
    store = LatestFrameStore(
        clock=clock,
        fps_window_seconds=3.0,
        jpeg_decoder=lambda payload: payload,
    )

    for sequence, timestamp in enumerate((100.0, 100.1), start=1):
        clock.value = timestamp
        assert store.accept(
            decode_single(encode_record(TYPE_JPEG, sequence, 640, 480, JPEG_A))
        ) is True

    for sequence, timestamp in enumerate((105.0, 105.1), start=3):
        clock.value = timestamp
        assert store.accept(
            decode_single(encode_record(TYPE_JPEG, sequence, 640, 480, JPEG_A))
        ) is True

    recovered = store.status()
    assert recovered["actual_fps"] == 10.0
    assert recovered["frame_interval_ms"] == 100


def test_store_get_frame_is_latest_only_and_safe_for_independent_readers():
    store = LatestFrameStore()
    assert store.get_frame() is None

    record = decode_single(encode_record(TYPE_JPEG, 12, 640, 480, JPEG_A))
    assert store.accept(record) is True

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: store.get_frame(), range(40)))

    assert all(result == (JPEG_A, 12) for result in results)


def test_store_frame_snapshot_returns_bytes_sequence_and_dimensions_atomically():
    store = LatestFrameStore()
    record = decode_single(encode_record(TYPE_JPEG, 13, 640, 480, JPEG_A))

    assert store.accept(record) is True

    assert store.get_frame_snapshot() == (JPEG_A, 13, 640, 480)
    assert store.get_frame() == (JPEG_A, 13)


def test_receiver_reconnects_and_replaces_latest_frame(receiver):
    send_records(receiver.address, [jpeg_record(1, JPEG_A)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 1))
    assert wait_until(lambda: receiver.status()["stage"] == "reconnecting")

    send_records(receiver.address, [jpeg_record(2, JPEG_B)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_B, 2))
    assert wait_until(lambda: receiver.status()["stage"] == "reconnecting")

    status = receiver.status()
    assert status["stage"] == "reconnecting"
    assert status["total_connections"] == 2


def test_receiver_accepts_sequence_restart_after_device_reconnect(receiver):
    send_records(receiver.address, [jpeg_record(900, JPEG_A)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 900))
    assert wait_until(lambda: receiver.status()["stage"] == "reconnecting")

    send_records(receiver.address, [jpeg_record(1, JPEG_B)])

    assert wait_until(lambda: receiver.get_frame() == (JPEG_B, 1))
    status = receiver.status()
    assert status["last_record_sequence"] == 1
    assert status["out_of_order_frames"] == 0
    assert status["total_connections"] == 2


def test_receiver_closes_only_bad_client_after_protocol_error(receiver):
    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        sock.sendall(struct.pack("!I", MAX_BODY_LENGTH + 1))

    assert wait_until(lambda: receiver.status()["protocol_errors"] == 1)
    assert receiver.status()["stage"] in {"disconnected", "reconnecting"}

    send_records(receiver.address, [jpeg_record(5, JPEG_A)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 5))


def test_receiver_applies_completed_records_before_protocol_disconnect(receiver):
    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        sock.sendall(jpeg_record(7, JPEG_A) + struct.pack("!I", MAX_BODY_LENGTH + 1))

    assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 7))
    assert wait_until(lambda: receiver.status()["protocol_errors"] == 1)
    assert wait_until(lambda: receiver.status()["stage"] == "reconnecting")


def test_receiver_survives_crc_and_content_errors_on_same_connection(receiver):
    good = jpeg_record(10, JPEG_A)
    bad_crc = bytearray(jpeg_record(11, JPEG_B))
    bad_crc[14:18] = struct.pack("!I", 0)
    bad_content = encode_record(TYPE_JPEG, 12, 640, 480, CORRUPT_BUT_STRUCTURAL_JPEG)
    recovered = jpeg_record(13, JPEG_C)

    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        sock.sendall(good + bytes(bad_crc) + bad_content + recovered)
        assert wait_until(lambda: receiver.get_frame() == (JPEG_C, 13))

    status = receiver.status()
    assert status["crc_errors"] == 1
    assert status["jpeg_content_errors"] == 1
    assert status["last_record_sequence"] == 13


def test_concurrent_latest_frame_readers_do_not_consume_each_other(receiver):
    send_records(receiver.address, [jpeg_record(9, JPEG_A)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 9))

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: receiver.get_frame(), range(40)))

    assert all(result == (JPEG_A, 9) for result in results)


def test_wait_for_frame_wakes_for_newer_sequence_and_times_out(receiver):
    assert receiver.wait_for_frame(after_sequence=0, timeout=0.05) is None

    sender = threading.Thread(
        target=lambda: (time.sleep(0.1), send_records(receiver.address, [jpeg_record(20, JPEG_A)])),
        daemon=True,
    )
    sender.start()
    assert receiver.wait_for_frame(after_sequence=0, timeout=1.0) == (JPEG_A, 20)
    assert receiver.wait_for_frame(after_sequence=20, timeout=0.05) is None
    sender.join(timeout=1.0)


def test_wait_for_frame_snapshot_preserves_atomic_metadata_and_legacy_wait(receiver):
    sender = threading.Thread(
        target=lambda: (
            time.sleep(0.1),
            send_records(
                receiver.address,
                [encode_record(TYPE_JPEG, 21, 320, 240, JPEG_A)],
            ),
        ),
        daemon=True,
    )
    sender.start()

    assert receiver.wait_for_frame_snapshot(after_sequence=0, timeout=1.0) == (
        JPEG_A,
        21,
        320,
        240,
    )
    assert receiver.get_frame_snapshot() == (JPEG_A, 21, 320, 240)
    assert receiver.wait_for_frame(after_sequence=0, timeout=0.05) == (JPEG_A, 21)
    sender.join(timeout=1.0)


def test_receiver_transitions_to_reconnecting_and_stale(receiver):
    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        sock.sendall(jpeg_record(30, JPEG_A))
        assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 30))

    assert wait_until(lambda: receiver.status()["stage"] == "reconnecting")
    assert wait_until(lambda: receiver.status()["stale"] is True, timeout=0.5)
    assert receiver.get_frame() == (JPEG_A, 30)


def test_receiver_stop_and_start_is_reusable():
    local = WiFiVideoReceiver(host="127.0.0.1", port=0, stale_after=0.25)
    try:
        assert local.status()["running"] is False
        local.start()
        first_address = local.address
        assert first_address[1] > 0
        assert local.status()["running"] is True
        local.stop()
        assert local.status()["stage"] == "stopped"
        assert local.status()["running"] is False

        local.start()
        second_address = local.address
        assert second_address[1] > 0
        assert local.status()["running"] is True
        send_records(second_address, [jpeg_record(40, JPEG_A)])
        assert wait_until(lambda: local.get_frame() == (JPEG_A, 40))
    finally:
        local.stop()


def test_receiver_bind_failure_exposes_error_status_and_can_retry():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        local = WiFiVideoReceiver(host="127.0.0.1", port=port)

        with pytest.raises(OSError):
            local.start()

        failed = local.status()
        assert failed["running"] is False
        assert failed["stage"] == "error"
        assert failed["start_error"]

    try:
        local.start()
        recovered = local.status()
        assert recovered["running"] is True
        assert recovered["stage"] == "disconnected"
        assert recovered["start_error"] is None
    finally:
        local.stop()


def test_receiver_repeated_start_stop_stays_deterministic():
    local = WiFiVideoReceiver(host="127.0.0.1", port=0, stale_after=0.25)
    try:
        for sequence in range(3):
            local.start()
            address = local.address
            assert address[1] > 0
            send_records(address, [jpeg_record(100 + sequence, JPEG_A)])
            assert wait_until(lambda: local.get_frame() == (JPEG_A, 100 + sequence))
            local.stop()
            assert local.status()["stage"] == "stopped"
    finally:
        local.stop()


def test_send_control_validates_state_and_emits_compact_json_record(receiver):
    offline = receiver.send_control("START")
    assert offline["accepted"] is False
    assert offline["reason"] == "offline"
    assert receiver.send_control("PAUSE")["reason"] == "unsupported_command"
    assert receiver.send_control("TARGET_FPS", target_fps=13)["reason"] == "invalid_target_fps"

    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")
        sent = receiver.send_control("TARGET_FPS", target_fps=11)
        assert sent == {
            "accepted": True,
            "command": "TARGET_FPS",
            "target_fps": 11,
        }

        control_record = recv_record(sock)
        assert control_record.record_type == TYPE_CONTROL
        payload = control_record.payload.decode("utf-8")
        assert payload == '{"command":"TARGET_FPS","value":11}'
        assert json.loads(payload) == {"command": "TARGET_FPS", "value": 11}

        sock.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                700,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":11,"command_sequence":1}',
            )
        )

        assert wait_until(
            lambda: receiver.status()["last_control_ack"]
            == {
                "accepted": True,
                "command": "TARGET_FPS",
                "target_fps": 11,
                "command_sequence": 1,
            }
        )


def test_receiver_status_round_trips_latest_target_fps_request(receiver):
    assert receiver.status()["target_fps"] == 11

    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")

        result = receiver.send_control("TARGET_FPS", target_fps=15)

        assert result["accepted"] is True
        assert recv_record(sock).record_type == TYPE_CONTROL
        assert receiver.status()["target_fps"] == 15


def test_start_stop_control_updates_enabled_state_and_demotes_streaming(receiver):
    assert receiver.status()["enabled"] is False

    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")

        assert receiver.send_control("START")["accepted"] is True
        assert recv_record(sock).record_type == TYPE_CONTROL
        assert receiver.status()["enabled"] is True
        assert receiver.status()["stage"] == "connected"

        sock.sendall(jpeg_record(1, JPEG_A))
        assert wait_until(lambda: receiver.status()["stage"] == "streaming")

        assert receiver.send_control("STOP")["accepted"] is True
        stop_record = recv_record(sock)
        assert stop_record.record_type == TYPE_CONTROL
        assert receiver.status()["enabled"] is False
        assert receiver.status()["stage"] == "connected"

        ack_payload = json.dumps(
            {
                "accepted": True,
                "command": "STOP",
                "command_sequence": stop_record.sequence,
            },
            separators=(",", ":"),
        ).encode("utf-8")
        sock.sendall(encode_record(TYPE_CONTROL_ACK, 2, 0, 0, ack_payload))
        assert wait_until(lambda: receiver.status()["last_control_ack"] is not None)
        assert receiver.status()["enabled"] is False
        assert receiver.status()["stage"] == "connected"

        sock.sendall(encode_record(TYPE_HEARTBEAT, 3, 0, 0, b""))
        assert wait_until(lambda: receiver.status()["last_record_sequence"] == 3)
        assert receiver.status()["stage"] == "connected"


def test_control_ack_must_match_latest_command_sequence_payload_and_connection(receiver):
    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")

        first = receiver.send_control("TARGET_FPS", target_fps=10)
        second = receiver.send_control("TARGET_FPS", target_fps=15)
        assert first["accepted"] is True
        assert second["accepted"] is True

        first_record = recv_record(sock)
        second_record = recv_record(sock)
        assert first_record.sequence == 1
        assert second_record.sequence == 2

        sock.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                901,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":10,"command_sequence":1}',
            )
        )
        time.sleep(0.05)
        assert receiver.status()["last_control_ack"] is None
        assert receiver.status()["pending_control"]["sequence"] == second_record.sequence

        sock.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                902,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":15,"command_sequence":2}',
            )
        )
        assert wait_until(
            lambda: receiver.status()["last_control_ack"]
            == {
                "accepted": True,
                "command": "TARGET_FPS",
                "target_fps": 15,
                "command_sequence": 2,
            }
        )
        assert receiver.status()["pending_control"] is None

    assert wait_until(lambda: receiver.status()["stage"] == "reconnecting")
    assert receiver.status()["last_control_ack"] is None
    assert receiver.status()["pending_control"] is None

    with socket.create_connection(receiver.address, timeout=1.0) as replacement:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")
        replacement.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                903,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":15,"command_sequence":2}',
            )
        )
        time.sleep(0.05)
        assert receiver.status()["last_control_ack"] is None
        assert receiver.status()["pending_control"] is None


def test_control_ack_requires_payload_command_sequence_even_if_header_sequence_differs(receiver):
    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")

        receiver.send_control("TARGET_FPS", target_fps=15)
        sent_record = recv_record(sock)
        assert sent_record.sequence == 1

        sock.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                999,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":15,"command_sequence":1}',
            )
        )

        assert wait_until(
            lambda: receiver.status()["last_control_ack"]
            == {
                "accepted": True,
                "command": "TARGET_FPS",
                "target_fps": 15,
                "command_sequence": 1,
            }
        )
        assert receiver.status()["pending_control"] is None


def test_control_ack_missing_or_invalid_payload_command_sequence_is_ignored(receiver):
    with socket.create_connection(receiver.address, timeout=1.0) as sock:
        assert wait_until(lambda: receiver.status()["stage"] == "connected")

        receiver.send_control("TARGET_FPS", target_fps=15)
        recv_record(sock)

        sock.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                1000,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":15}',
            )
        )
        time.sleep(0.05)
        assert receiver.status()["last_control_ack"] is None
        assert receiver.status()["pending_control"]["sequence"] == 1

        sock.sendall(
            encode_record(
                TYPE_CONTROL_ACK,
                1001,
                0,
                0,
                b'{"accepted":true,"command":"TARGET_FPS","target_fps":15,"command_sequence":"bad"}',
            )
        )
        time.sleep(0.05)
        assert receiver.status()["last_control_ack"] is None
        assert receiver.status()["pending_control"]["sequence"] == 1


def test_receiver_wait_for_frame_handles_wraparound_sequence(receiver):
    send_records(receiver.address, [jpeg_record(0xFFFFFFFF, JPEG_A)])
    assert wait_until(lambda: receiver.get_frame() == (JPEG_A, 0xFFFFFFFF))

    sender = threading.Thread(
        target=lambda: (time.sleep(0.1), send_records(receiver.address, [jpeg_record(0, JPEG_B)])),
        daemon=True,
    )
    sender.start()
    assert receiver.wait_for_frame(after_sequence=0xFFFFFFFF, timeout=1.0) == (JPEG_B, 0)
    sender.join(timeout=1.0)


def test_receiver_keeps_only_latest_frame_without_a_queue(receiver):
    send_records(
        receiver.address,
        [
            jpeg_record(50, JPEG_A),
            jpeg_record(51, JPEG_B),
            jpeg_record(52, JPEG_C),
        ],
    )
    assert wait_until(lambda: receiver.get_frame() == (JPEG_C, 52))

    status = receiver.status()
    assert status["accepted_frames"] == 3
    assert status["overwritten_frames"] == 2
