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


def test_software_checkout_does_not_block_other_shopper(env):
    app, db, client, (a, b) = env
    assert client.post("/api/cart/items/1/add", headers=headers(a), json={}).status_code == 200
    assert client.post("/api/checkout", headers=headers(a), json={}).status_code == 201
    db.add_vision_item("apple", user_id=b["user"]["id"])
    assert client.get("/api/state", headers=headers(b)).json()["mode"] == "shopping"
    assert client.post("/api/checkout", headers=headers(b), json={}).status_code == 201
    assert client.get("/api/state", headers=headers(a)).json()["mode"] == "shopping"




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
