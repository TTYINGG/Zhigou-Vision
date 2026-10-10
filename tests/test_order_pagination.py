import pytest
from fastapi.testclient import TestClient

from zhigou.api.app import create_app


@pytest.fixture
def orders_env(tmp_path):
    app = create_app(tmp_path / "orders.db")
    db = app.extensions["database"]
    shopper = db.register_user("history_user", "会员", "test-password-123")
    admin = db.register_user("history_admin", "管理员", "test-password-123")
    db.set_user_role(admin["user"]["id"], "admin")
    admin = db.authenticate_user("history_admin", "test-password-123")
    numbers = []
    for index in range(23):
        db.add_vision_item("apple", user_id=shopper["user"]["id"])
        order = db.checkout(user_id=shopper["user"]["id"])
        numbers.append(order["order_number"])
        if index < 3:
            db.pay_order(order["order_number"], "wechat_demo", user_id=shopper["user"]["id"])
        elif index < 5:
            db.cancel_order(order["order_number"], user_id=shopper["user"]["id"])
    db.add_vision_item("banana", user_id=admin["user"]["id"])
    other = db.checkout(user_id=admin["user"]["id"])
    with TestClient(app) as client:
        yield client, shopper, admin, numbers, other


def test_all_history_accessible_and_owned(orders_env):
    client, shopper, admin, numbers, _ = orders_env
    headers = {"X-User-Token": shopper["token"]}
    seen = []
    for page in range(1, 4):
        response = client.get("/api/orders", headers=headers, params={"page": page, "page_size": 10})
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == 23
        assert payload["page"] == page
        assert payload["has_more"] == (page < 3)
        seen.extend(order["order_number"] for order in payload["orders"])
    assert seen == list(reversed(numbers))
    own = client.get("/api/orders", headers={"X-User-Token": admin["token"]}).json()
    assert own["total"] == 1
    hidden = client.get("/api/orders", headers=headers,
                        params={"search": own["orders"][0]["order_number"]}).json()
    assert hidden["total"] == 0
    assert hidden["orders"] == []


@pytest.mark.parametrize("status,count", [("pending", 18), ("paid", 3), ("cancelled", 2)])
def test_order_filter_covers_whole_history(orders_env, status, count):
    client, shopper, _, _, _ = orders_env
    payload = client.get("/api/orders", headers={"X-User-Token": shopper["token"]},
                         params={"status": status, "page_size": 50}).json()
    assert payload["total"] == count
    assert len(payload["orders"]) == count
    assert payload["has_more"] is False


def test_staff_can_paginate_search_and_cancelled_filter(orders_env):
    client, _, admin, numbers, other = orders_env
    headers = {"X-User-Token": admin["token"]}
    payload = client.get("/api/admin/orders", headers=headers,
                         params={"page": 2, "page_size": 10}).json()
    assert payload["total"] == 24
    assert len(payload["orders"]) == 10
    payload = client.get("/api/admin/orders", headers=headers,
                         params={"status": "cancelled", "page_size": 10}).json()
    assert payload["total"] == 2
    payload = client.get("/api/admin/orders", headers=headers,
                         params={"search": other["order_number"]}).json()
    assert [order["order_number"] for order in payload["orders"]] == [other["order_number"]]
    literal = client.get("/api/admin/orders", headers=headers, params={"search": "%"}).json()
    assert literal["total"] == 0


@pytest.mark.parametrize("params", [{"page": 0}, {"page": "bad"}, {"page_size": 0},
                                    {"page_size": 101}, {"status": "bogus"}])
def test_invalid_pagination_is_rejected(orders_env, params):
    client, shopper, _, _, _ = orders_env
    response = client.get("/api/orders", headers={"X-User-Token": shopper["token"]}, params=params)
    assert response.status_code == 400
    assert response.json()["error_code"] == "INVALID_REQUEST"
