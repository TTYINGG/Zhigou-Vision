from tests.authenticated_app import create_app


def make_client(tmp_path):
    app = create_app(
        tmp_path / "membership.db", start_serial=False, require_user_auth=True
    )
    app.config.update(TESTING=True)
    return app.test_client()


def register(client, username, nickname, password="secret123", phone=None):
    response = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "nickname": nickname,
            "password": password,
            "phone": phone,
        },
    )
    assert response.status_code in {200, 201}
    payload = response.get_json()
    return payload["token"], payload["user"]


def login(client, identifier, password="secret123"):
    response = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password},
    )
    return response


def auth(token):
    return {"X-User-Token": token}


def test_login_returns_user_and_token_and_profile_can_be_updated(tmp_path):
    client = make_client(tmp_path)
    token, user = register(client, "test_member", "测试会员", phone="13800138000")

    assert token.startswith("user-")
    assert user["username"] == "test_member"
    assert user["nickname"] == "测试会员"
    assert user["membership_level_display"] == "普通会员"
    assert user["points"] == 0

    me = client.get("/api/auth/me", headers=auth(token))
    assert me.status_code == 200
    assert me.get_json()["user"]["user_code"] == user["user_code"]

    updated = client.put(
        "/api/auth/profile",
        headers=auth(token),
        json={"nickname": "更新后的会员", "phone": "13800138000"},
    )
    assert updated.status_code == 200
    assert updated.get_json()["user"]["nickname"] == "更新后的会员"


def test_paid_order_awards_points_once_to_the_logged_in_user(tmp_path):
    client = make_client(tmp_path)
    token, user = register(client, "buyer", "购买用户", phone="13900139000")
    headers = auth(token)

    added = client.post(
        "/api/snapshot",
        headers=headers,
        json={"items": {"apple": 2}},
    )
    assert added.status_code == 200

    checkout = client.post("/api/checkout", headers=headers, json={"checkout_token": "member-order-1"})
    assert checkout.status_code == 201
    order_number = checkout.get_json()["order"]["order_number"]

    paid = client.post(
        f"/api/orders/{order_number}/pay",
        headers=headers,
        json={"payment_method": "wechat_demo"},
    )
    assert paid.status_code == 200
    assert paid.get_json()["order"]["points_awarded"] == 1

    repeated = client.post(
        f"/api/orders/{order_number}/pay",
        headers=headers,
        json={"payment_method": "wechat_demo"},
    )
    assert repeated.status_code == 200
    summary = client.get("/api/member/summary", headers=headers).get_json()
    assert summary["user"]["id"] == user["id"]
    assert summary["user"]["points"] == 1
    assert summary["points_ledger"][0]["change_points"] == 1
    assert summary["points_ledger"][0]["direction"] == "earned"
    assert summary["points_ledger"][0]["reference_id"] == order_number


def test_user_orders_are_isolated_and_gift_redemption_is_atomic(tmp_path):
    client = make_client(tmp_path)
    first_token, _ = register(client, "first_user", "第一位用户", phone="13700137000")
    second_token, _ = register(client, "second_user", "第二位用户", phone="13600136000")

    first_headers = auth(first_token)
    client.post("/api/snapshot", headers=first_headers, json={"items": {"cell phone": 1}})
    checkout = client.post("/api/checkout", headers=first_headers, json={"checkout_token": "member-order-2"})
    order_number = checkout.get_json()["order"]["order_number"]
    client.post(
        f"/api/orders/{order_number}/pay",
        headers=first_headers,
        json={"payment_method": "alipay_demo"},
    )

    second_orders = client.get("/api/orders", headers=auth(second_token))
    assert second_orders.status_code == 200
    assert second_orders.get_json()["orders"] == []

    summary = client.get("/api/member/summary", headers=first_headers).get_json()
    assert summary["user"]["points"] == 300
    assert "消费金额 × 0.1" in summary["points_rule"]
    gift = next(item for item in summary["gifts"] if item["points_cost"] == 40)
    redeemed = client.post(
        "/api/member/redeem",
        headers=first_headers,
        json={"gift_id": gift["id"]},
    )
    assert redeemed.status_code == 200
    assert redeemed.get_json()["user"]["points"] == 260
    assert redeemed.get_json()["redemptions"][0]["gift_id"] == gift["id"]
    inventory_logs = client.get("/api/admin/inventory/logs").get_json()["logs"]
    assert any(
        item.get("item_type") == "gift"
        and item.get("gift_id") == gift["id"]
        and item.get("source") == "gift_redeem"
        and item.get("change_quantity") == -1
        for item in inventory_logs
    )
    ledger = redeemed.get_json()["points_ledger"]
    assert ledger[0]["direction"] == "spent"
    assert ledger[0]["change_points"] == -40
    assert ledger[1]["direction"] == "earned"

    insufficient = client.post(
        "/api/member/redeem",
        headers=auth(second_token),
        json={"gift_id": gift["id"]},
    )
    assert insufficient.status_code == 409
    assert "积分不足" in insufficient.get_json()["error"]


def test_admin_can_view_member_overview(tmp_path):
    client = make_client(tmp_path)
    register(client, "admin_viewer", "后台查看用户", phone="13500135000")

    response = client.get("/api/admin/members/overview")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["summary"]["user_count"] >= 2
    assert any(user["nickname"] == "后台查看用户" for user in payload["users"])
    assert payload["gifts"]


def test_login_supports_username_and_phone_and_rejects_wrong_password(tmp_path):
    client = make_client(tmp_path)
    register(client, "dual_login", "双方式用户", phone="13400134000")

    by_username = login(client, "dual_login")
    by_phone = login(client, "13400134000")
    wrong = login(client, "dual_login", "wrongpass")

    assert by_username.status_code == 200
    assert by_phone.status_code == 200
    assert by_username.get_json()["user"]["id"] == by_phone.get_json()["user"]["id"]
    assert wrong.status_code == 401
    assert wrong.get_json()["error_code"] == "INVALID_CREDENTIALS"


def test_user_cart_isolation_and_checkout_token_isolation(tmp_path):
    client = make_client(tmp_path)
    first_token, first_user = register(client, "cart_first", "购物用户一")
    second_token, second_user = register(client, "cart_second", "购物用户二")
    first_headers = auth(first_token)
    second_headers = auth(second_token)

    client.post("/api/snapshot", headers=first_headers, json={"items": {"apple": 1}})
    assert client.get("/api/state", headers=first_headers).get_json()["cart"]["item_count"] == 1
    assert client.get("/api/state", headers=second_headers).get_json()["cart"]["item_count"] == 0

    client.post("/api/snapshot", headers=second_headers, json={"items": {"banana": 2}})
    database = client.application.extensions["cart_runtime"].database
    first_order = database.checkout("same-token", user_id=first_user["id"])
    second_order = database.checkout("same-token", user_id=second_user["id"])
    assert first_order["user_id"] != second_order["user_id"]
    assert first_order["order_number"] != second_order["order_number"]


def test_account_deactivation_revokes_token_and_allows_new_identity_registration(tmp_path):
    client = make_client(tmp_path)
    token, old_user = register(client, "reusable", "旧用户", phone="13300133000")
    headers = auth(token)

    deactivated = client.delete("/api/auth/account", headers=headers)
    assert deactivated.status_code == 200
    assert deactivated.get_json()["user"]["active"] is False
    assert client.get("/api/auth/me", headers=headers).get_json()["user"] is None
    assert client.get("/api/state", headers=headers).status_code == 401

    disabled_login = login(client, "reusable")
    assert disabled_login.status_code == 403
    assert disabled_login.get_json()["error_code"] == "ACCOUNT_DISABLED"
    assert disabled_login.get_json()["can_re_register"] is True

    new_token, new_user = register(
        client, "reusable", "新用户", phone="13300133000"
    )
    assert new_user["id"] != old_user["id"]
    assert new_token


def test_admin_can_deactivate_and_restore_member(tmp_path):
    client = make_client(tmp_path)
    token, user = register(client, "managed_user", "待管理用户")

    removed = client.post(f"/api/admin/users/{user['id']}/deactivate")
    assert removed.status_code == 200
    assert removed.get_json()["user"]["active"] is False
    assert client.get("/api/admin/users").get_json()["users"]

    restored = client.post(f"/api/admin/users/{user['id']}/activate")
    assert restored.status_code == 200
    assert restored.get_json()["user"]["active"] is True
    assert login(client, "managed_user").status_code == 200


def test_protected_user_routes_require_a_valid_token_when_enabled(tmp_path):
    client = make_client(tmp_path)
    for path in ("/api/state", "/api/cart/clear", "/api/checkout", "/api/orders", "/api/member/summary"):
        response = client.get(path) if path in {"/api/state", "/api/orders", "/api/member/summary"} else client.post(path)
        assert response.status_code == 401
        assert response.get_json()["error_code"] == "AUTH_REQUIRED"
