"""Legacy QR protocol compatibility for existing databases and old clients.

The current K230 product path emits visual ``scan_event`` messages only.
"""

import re
import threading
import time


QR_PATTERN = re.compile(r"^SCART:(\d{4})$")


class QrCodeError(ValueError):
    pass


def parse_qr_payload(payload):
    if not isinstance(payload, str):
        raise QrCodeError("QR payload must be text")
    match = QR_PATTERN.fullmatch(payload.strip())
    if match is None:
        raise QrCodeError("QR payload must match SCART:<four digit SKU>")
    return match.group(1)


class RecentQrEvents:
    def __init__(self, clock=time.monotonic, ttl_seconds=1.5):
        self.clock = clock
        self.ttl_seconds = float(ttl_seconds)
        self._seen = {}
        self._lock = threading.Lock()

    def accept(self, port, payload):
        now = self.clock()
        key = (str(port or ""), payload)
        with self._lock:
            self._seen = {
                item: seen_at
                for item, seen_at in self._seen.items()
                if now - seen_at < self.ttl_seconds
            }
            if key in self._seen:
                return False
            self._seen[key] = now
            return True
