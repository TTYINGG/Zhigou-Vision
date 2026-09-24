from fastapi.testclient import TestClient
from types import SimpleNamespace
from io import BytesIO

from PIL import Image

from zhigou.api.app import create_app


def test_web_and_miniapp_sessions_cannot_hold_the_same_device_simultaneously(tmp_path):
    app = create_app(tmp_path / "lease.db")
    db = app.extensions["database"]
    db.register_user("same_person", "同一顾客", "test-password-123")
    web_token = db.authenticate_user("same_person", "test-password-123")["token"]
    mini_token = db.authenticate_user("same_person", "test-password-123")["token"]
    web = {"X-User-Token": web_token}
    mini = {"X-User-Token": mini_token}

    with TestClient(app) as client:
        app.extensions["serial_reader"] = SimpleNamespace(
            status=lambda: {"enabled": True, "configured_port": "COM5", "active_port": "COM5"},
            stop=lambda: None,
        )
        assert client.post("/api/cart/device/bind", headers=web).status_code == 200
        assert client.get("/api/state", headers=web).json()["device"]["cart_binding"] == "mine"
        assert client.get("/api/state", headers=mini).json()["device"]["cart_binding"] == "busy"
        picture = BytesIO()
        Image.new("RGB", (4, 4), "white").save(picture, format="JPEG")
        app.extensions["camera_store"].update(picture.getvalue())
        assert client.get("/api/camera/frame", headers=web).status_code == 200
        assert client.get("/api/camera/frame", headers=mini).status_code == 409
        assert client.get("/api/video/latest", headers=mini).status_code == 409
        assert client.post("/api/cart/device/bind", headers=mini).status_code == 409
        assert client.post("/api/cart/device/release", headers=mini).status_code == 409
        assert client.post("/api/auth/logout", headers=mini).status_code == 200
        assert client.get("/api/state", headers=web).json()["device"]["cart_binding"] == "mine"
        assert client.post("/api/cart/device/release", headers=web).status_code == 200
