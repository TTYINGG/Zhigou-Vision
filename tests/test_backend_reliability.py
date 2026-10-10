from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from zhigou.api.app import create_app


@pytest.fixture
def env(tmp_path):
    app = create_app(tmp_path / "reliability.db")
    db = app.extensions["database"]
    accounts = [db.register_user(name, name, "password-123") for name in ("shopper_a", "shopper_b")]
    with TestClient(app) as client:
        yield app, db, client, accounts


def headers(account):
    return {"X-User-Token": account["token"]}


def test_simulator_checkout_does_not_block_other_shopper(env):
    app, db, client, (a, b) = env
    assert client.post("/api/snapshot", headers=headers(a), json={"items": {"apple": 1}}).status_code == 200
    assert client.post("/api/checkout", headers=headers(a), json={}).status_code == 201
    db.add_vision_item("apple", user_id=b["user"]["id"])
    assert client.get("/api/state", headers=headers(b)).json()["mode"] == "shopping"
    assert client.post("/api/checkout", headers=headers(b), json={}).status_code == 201
    assert client.get("/api/state", headers=headers(a)).json()["mode"] == "awaiting_clear"


@pytest.mark.parametrize("invalidate", ["password", "revoke", "expire", "inactive", "role"])
def test_stale_device_session_cannot_receive_serial_events(env, invalidate):
    app, db, client, (a, b) = env
    runtime = app.extensions["cart_runtime"]
    app.extensions["serial_reader"] = SimpleNamespace(status=lambda: {}, stop=lambda: None)
    assert client.post("/api/cart/device/bind", headers=headers(a)).status_code == 200
    uid = a["user"]["id"]
    if invalidate == "password":
        db.change_password(uid, "password-123", "changed-password-123")
    elif invalidate == "revoke":
        db.revoke_session(a["token"])
    elif invalidate == "role":
        db.set_user_role(uid, "merchant")
    else:
        with db._connect() as connection:
            if invalidate == "expire":
                connection.execute("UPDATE user_sessions SET created_at=datetime('now','-8 days') WHERE token=?", (a["token"],))
            else:
                connection.execute("UPDATE users SET active=0 WHERE id=?", (uid,))
    assert runtime.process_scan_event({"label": "apple", "event_id": "revoked-event"})["ignored"]
    qr = next(p for p in db.list_products() if p["recognition_mode"] == "qr")
    assert runtime.process_qr_event("SCART:" + qr["sku"])["ignored"]
    assert db.get_cart(uid)["item_count"] == 0
    assert client.get("/api/state", headers=headers(b)).json()["device"]["cart_binding"] == "unbound"
    assert client.post("/api/cart/device/bind", headers=headers(b)).status_code == 200


@pytest.mark.parametrize("vision,qr,remove", [(0, 1, 1), (2, 0, 1), (2, 3, 4), (2, 3, 9)])
def test_generic_decrement_handles_all_cart_sources(env, vision, qr, remove):
    app, db, _, _ = env
    runtime = app.extensions["cart_runtime"]
    product = db.get_product_by_label("apple")
    with db._connect() as connection:
        connection.execute("INSERT INTO cart_items(user_id,product_id,vision_quantity,qr_quantity) VALUES (1,?,?,?)", (product["id"], vision, qr))
    assert runtime.decrement_cart_item(product["id"], remove)["cart"]["item_count"] == max(0, vision + qr - remove)


def test_remove_final_qr_unit_deletes_before_positive_constraint(env):
    _, db, _, _ = env
    qr = next(p for p in db.list_products() if p["recognition_mode"] == "qr")
    db.add_qr_item(qr["sku"])
    with db._connect() as connection:
        connection.execute("""CREATE TRIGGER positive_total BEFORE UPDATE ON cart_items
            WHEN NEW.vision_quantity + NEW.qr_quantity <= 0
            BEGIN SELECT RAISE(ABORT, 'positive total'); END""")
    assert db.remove_qr_item(qr["id"])["item_count"] == 0


def test_revoked_owner_can_be_replaced_without_intervening_state_or_event(env):
    app, db, client, (a, b) = env
    app.extensions["serial_reader"] = SimpleNamespace(status=lambda: {}, stop=lambda: None)
    assert client.post("/api/cart/device/bind", headers=headers(a)).status_code == 200
    db.revoke_session(a["token"])
    assert client.post("/api/cart/device/bind", headers=headers(b)).status_code == 200


def test_simulator_preserves_bound_physical_snapshot_and_clear_gate(env):
    app, db, client, (a, b) = env
    app.extensions["serial_reader"] = SimpleNamespace(status=lambda: {}, stop=lambda: None)
    runtime = app.extensions["cart_runtime"]
    assert client.post("/api/cart/device/bind", headers=headers(a)).status_code == 200
    runtime.process_snapshot({"apple": 1})
    assert client.post("/api/checkout", headers=headers(a), json={}).status_code == 201
    assert client.post("/api/snapshot", headers=headers(b), json={"items": {"banana": 1}}).status_code == 200
    assert runtime.device["last_snapshot"] == {"apple": 1}
    assert runtime.device["last_snapshot_source"] == "serial"
    assert client.get("/api/state", headers=headers(a)).json()["mode"] == "awaiting_clear"
    assert client.post("/api/snapshot", headers=headers(a), json={"items": {}}).status_code == 400
    assert runtime.process_snapshot({"apple": 1})["ignored"]
    assert runtime.process_snapshot({})["mode"] == "shopping"


@pytest.mark.parametrize("action", ["release", "checkout"])
def test_replacement_login_can_act_without_reading_state_first(env, action):
    app, db, client, (a, _) = env
    app.extensions["serial_reader"] = SimpleNamespace(status=lambda: {}, stop=lambda: None)
    runtime = app.extensions["cart_runtime"]
    assert client.post("/api/cart/device/bind", headers=headers(a)).status_code == 200
    runtime.process_snapshot({"apple": 1})
    assert client.post("/api/checkout", headers=headers(a), json={}).status_code == 201
    uid = a["user"]["id"]
    db.change_password(uid, "password-123", "replacement-password")
    new = db.authenticate_user("shopper_a", "replacement-password")
    if action == "release":
        assert client.post("/api/cart/device/release", headers=headers(new)).status_code == 200
    else:
        db.add_vision_item("banana", user_id=uid)
        assert client.post("/api/checkout", headers=headers(new), json={}).status_code == 201
