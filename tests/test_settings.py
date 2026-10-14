from zhigou.core.settings import Settings

def test_settings_read_process_environment(monkeypatch):
    monkeypatch.setenv('FRONTEND_ORIGINS','http://127.0.0.1:5173/, http://localhost:5173')
    settings=Settings.from_environment()
    assert settings.frontend_origins==('http://127.0.0.1:5173','http://localhost:5173')

def test_retired_environment_is_not_a_startup_dependency(monkeypatch):
    monkeypatch.setenv('VIDEO_PORT','invalid');monkeypatch.setenv('SERIAL_BAUDRATE','invalid')
    assert Settings.from_environment().frontend_origins
