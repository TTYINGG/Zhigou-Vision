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
