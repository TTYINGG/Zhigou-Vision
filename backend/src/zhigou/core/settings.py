"""Validated process configuration for the API and hardware adapters."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    frontend_origins: tuple[str, ...]
    video_bind_host: str
    video_port: int
    video_stream_url: str | None
    video_stream_kind: str | None
    serial_port: str | None
    serial_baudrate: int

    @classmethod
    def from_environment(cls) -> "Settings":
        origins = os.getenv(
            "FRONTEND_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
        )
        video_port = int(os.getenv("VIDEO_PORT", "8765"))
        serial_baudrate = int(os.getenv("SERIAL_BAUDRATE", "115200"))
        if not 1 <= video_port <= 65535:
            raise ValueError("VIDEO_PORT must be between 1 and 65535")
        if serial_baudrate <= 0:
            raise ValueError("SERIAL_BAUDRATE must be positive")
        return cls(
            frontend_origins=tuple(
                origin.strip().rstrip("/") for origin in origins.split(",") if origin.strip()
            ),
            video_bind_host=os.getenv("VIDEO_BIND_HOST", "0.0.0.0"),
            video_port=video_port,
            video_stream_url=os.getenv("VIDEO_STREAM_URL") or None,
            video_stream_kind=os.getenv("VIDEO_STREAM_KIND") or None,
            serial_port=os.getenv("SERIAL_PORT") or None,
            serial_baudrate=serial_baudrate,
        )
