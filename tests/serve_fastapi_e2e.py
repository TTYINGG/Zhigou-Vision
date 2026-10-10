"""Ephemeral local test server. Never reads the user's database or accounts."""

from pathlib import Path
import hashlib
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from fastapi import HTTPException, Request
from zhigou.api.app import create_app
from zhigou.domain.demo_data import enrich_demo_catalog

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="smartcart-e2e-") as folder:
        app = create_app(Path(folder) / "test.db")
        database = app.extensions["database"]
        # Synthetic serial input for real API regressions; never installed in production.
        @app.post("/api/__e2e/serial-fixture")
        async def serial_fixture(request: Request):
            token = request.headers.get("X-Fixture-User-Token", "")
            user = database.get_user_by_token(token)
            if not user:
                raise HTTPException(status_code=401, detail="Test account required")
            body = await request.json()
            runtime = app.extensions["cart_runtime"]
            runtime._active_user_id = user["id"]
            runtime._device_bound = True
            runtime._device_owner_session = hashlib.sha256(token.encode()).hexdigest()
            runtime.device["connected"] = True
            if body.get("label"):
                runtime.process_scan_event({"label": body["label"], "event_id": body["event_id"]})
            return {"source": "real temporary API with synthetic serial fixture; no hardware verification"}

        enrich_demo_catalog(database)
        for role in ("user", "merchant", "admin"):
            account = database.register_user(
                "e2e_" + role,
                {"user": "测试顾客", "merchant": "测试商家", "admin": "测试管理员"}[
                    role
                ],
                "e2e-password-123",
            )
            if role != "user":
                database.set_user_role(account["user"]["id"], role)
        uvicorn.run(app, host="127.0.0.1", port=18000)
