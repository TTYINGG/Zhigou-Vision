"""A repeatable software-only rehearsal of the provincial demo story."""

import app as app_module
from tests.authenticated_app import create_app
from deepseek_service import DeepSeekService


def auth(token):
    return {"X-User-Token": token}


def test_complete_consumer_to_merchant_flow(tmp_path, monkeypatch):
    app = create_app(
        tmp_path / "provincial-flow.db",
        start_serial=False,
        require_user_auth=True,
    )
    app.config.update(TESTING=True)
    client = app.test_client()

    registered = client.post(
        "/api/auth/register",
        json={
            "username": "flow_member",
            "nickname": "闭环用户",
            "password": "secret123",
        },
    )
    assert registered.status_code == 201
    token = registered.get_json()["token"]
    headers = auth(token)

    runtime = app.extensions["cart_runtime"]
    assert client.post('/api/admin/device/bind', json={'user_id': registered.get_json()['user']['id']}).status_code == 200
    scanned = runtime.process_scan_event(
        {
            "label": "cell phone",
            "event_id": "canmv-demo-001",
            "confidence": 0.94,
        },
        source="serial",
        port="COM3",
    )
    assert scanned["cart"]["item_count"] == 1
    assert scanned["device"]["connected"] is True
    assert scanned["device"]["port"] == "COM3"

    state = client.get("/api/state", headers=headers).get_json()
    assert state["cart"]["items"][0]["name"] == "手机"

    checkout = client.post(
        "/api/checkout",
        headers=headers,
        json={"checkout_token": "provincial-demo-order"},
    )
    assert checkout.status_code == 201
    order = checkout.get_json()["order"]
    assert order["payment_status"] == "pending"

    paid = client.post(
        f"/api/orders/{order['order_number']}/pay",
        headers=headers,
        json={"payment_method": "wechat_demo"},
    )
    assert paid.status_code == 200
    paid_order = paid.get_json()["order"]
    assert paid_order["payment_status"] == "paid"
    assert paid_order["points_awarded"] == 300

    member = client.get("/api/member/summary", headers=headers).get_json()
    assert member["user"]["points"] == 300
    assert member["points_ledger"][0]["reference_id"] == order["order_number"]

    gift = next(item for item in member["gifts"] if item["points_cost"] == 40)
    redeemed = client.post(
        "/api/member/redeem",
        headers=headers,
        json={"gift_id": gift["id"]},
    )
    assert redeemed.status_code == 200
    assert redeemed.get_json()["user"]["points"] == 260

    overview = client.get("/api/admin/overview").get_json()["overview"]
    assert overview["order_count"] == 1
    assert overview["item_count"] == 1
    assert overview["active_member_count"] >= 2
    assert overview["points_issued_today"] >= 300

    analytics = client.get("/api/admin/analytics/sales?days=7").get_json()
    assert analytics["summary"]["order_count"] == 1
    assert analytics["ranking"][0]["name"] == "手机"
    assert analytics["insights"]

    detail = client.get(
        f"/api/admin/users/{member['user']['id']}"
    ).get_json()
    assert detail["orders"][0]["order_number"] == order["order_number"]
    assert detail["redemptions"][0]["gift_id"] == gift["id"]
    assert len(detail["points_ledger"]) == 2

    monkeypatch.setattr(
        app_module,
        "get_deepseek_service",
        lambda: DeepSeekService(api_key=""),
    )
    brief = client.get("/api/admin/ai/brief").get_json()
    assert brief["source"] == "local"
    assert brief["analysis"]["response_type"] == "business_analysis"
    assert any("手机" in item for item in brief["analysis"]["findings"])
