import pytest

from zhigou.core.settings import Settings


def test_settings_read_process_environment(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGINS", "http://127.0.0.1:5173/, http://localhost:5173")
    monkeypatch.setenv("VIDEO_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("VIDEO_PORT", "8877")
    monkeypatch.setenv("SERIAL_PORT", "COM5")
    monkeypatch.setenv("SERIAL_BAUDRATE", "57600")
    settings = Settings.from_environment()
    assert settings.frontend_origins == (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )
    assert settings.video_bind_host == "127.0.0.1"
    assert settings.video_port == 8877
    assert settings.serial_port == "COM5"
    assert settings.serial_baudrate == 57600


def test_settings_reject_invalid_video_port(monkeypatch):
    monkeypatch.setenv("VIDEO_PORT", "invalid")
    with pytest.raises(ValueError):
        Settings.from_environment()
