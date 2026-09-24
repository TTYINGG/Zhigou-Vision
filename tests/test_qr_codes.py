import pytest

from zhigou.infrastructure.qr_codes import QrCodeError, RecentQrEvents, parse_qr_payload


@pytest.mark.parametrize(
    "payload",
    ["", "SCART:", "SCART:ABC", "SCART:123", "scart:9001", "SCART:90010", 9001],
)
def test_parse_qr_payload_rejects_invalid_values(payload):
    with pytest.raises(QrCodeError):
        parse_qr_payload(payload)


def test_parse_qr_payload_returns_four_digit_sku():
    assert parse_qr_payload("  SCART:9001\n") == "9001"


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


def test_recent_qr_events_suppresses_same_port_and_payload_for_1500_ms():
    clock = FakeClock()
    events = RecentQrEvents(clock=clock, ttl_seconds=1.5)

    assert events.accept("COM3", "SCART:9001") is True
    assert events.accept("COM3", "SCART:9001") is False
    assert events.accept("COM4", "SCART:9001") is True
    clock.advance(1.51)
    assert events.accept("COM3", "SCART:9001") is True
