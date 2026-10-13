"""Exercise the actual ASGI app, not a Flask test client or a WSGI mount."""

from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from zhigou.api.app import create_app


@pytest.fixture
def env(tmp_path):
    app = create_app(tmp_path / "api.db")
    database = app.extensions["database"]
    accounts = {}
    for role in ("user", "merchant", "admin"):
        account = database.register_user("test_" + role, role, "test-password-123")
        if role != "user":
            database.set_user_role(account["user"]["id"], role)
        accounts[role] = database.authenticate_user("test_" + role, "test-password-123")
    with TestClient(app) as client:
        yield app, client, accounts


def auth(accounts, role="user"):
    return {"X-User-Token": accounts[role]["token"]}


def test_browser_tabs_share_cookie_jar_but_not_identity(env):
    _, c, _ = env
    tabs = {role: {"X-Browser-Session": str(index) * 32}
            for index, role in enumerate(("user", "merchant", "admin"), 1)}
    for role, headers in tabs.items():
        r = c.post("/api/auth/login", headers=headers, json={
            "identifier": "test_" + role, "password": "test-password-123",
            "browser_session": True,
        })
        assert r.status_code == 200
        assert "HttpOnly" in r.headers["set-cookie"]
        assert "smartcart_tab_" in r.headers["set-cookie"]
    for role, headers in tabs.items():
        assert c.get("/api/auth/me", headers=headers).json()["user"]["role"] == role
    assert c.get("/api/admin/users", headers=tabs["user"]).status_code == 403
    assert c.get("/api/admin/users", headers=tabs["merchant"]).status_code == 403
    assert c.get("/api/admin/users", headers=tabs["admin"]).status_code == 200
    assert c.post("/api/auth/logout", headers=tabs["merchant"], json={}).status_code == 200
    assert c.get("/api/state", headers=tabs["merchant"]).status_code == 401
    for role in ("user", "admin"):
        assert c.get("/api/auth/me", headers=tabs[role]).json()["user"]["role"] == role
    # Image requests cannot carry custom headers, but can select an HttpOnly cookie.
    selector = tabs["user"]["X-Browser-Session"]
    assert c.get("/api/camera/frame", params={"browser_session": selector}).status_code == 404
    assert c.get("/api/camera/frame", params={"browser_session": "4" * 32}).status_code == 401


def test_explicit_browser_tab_never_falls_back_to_shared_cookie(env):
    _, c, _ = env
    c.post("/api/auth/login", json={"identifier": "test_admin",
           "password": "test-password-123", "browser_session": True})
    assert c.get("/api/admin/users").status_code == 200
    assert c.get("/api/admin/users", headers={"X-Browser-Session": "5" * 32}).status_code == 401
    for selector in ("", "bad/id", "a" * 300):
        assert c.get("/api/state", headers={"X-Browser-Session": selector}).status_code == 400
    assert c.get("/api/admin/users", params={"browser_session": "5" * 32}).status_code == 400


def test_browser_tab_cart_and_device_ownership(env):
    import hashlib

    app, c, _ = env
    logins = []
    for index, role in enumerate(("user", "merchant"), 1):
        headers = {"X-Browser-Session": str(index) * 32}
        response = c.post("/api/auth/login", headers=headers, json={
            "identifier": "test_" + role, "password": "test-password-123",
            "browser_session": True,
        })
        logins.append((headers, response.json()))
    product = c.get("/api/products").json()["products"][0]

    def add(index):
        return c.post(f"/api/cart/items/{product['id']}/add",
                      headers=logins[index][0], json={}).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(status == 200 for status in pool.map(add, [0, 1, 0, 1, 0]))
    for index, quantity in enumerate((3, 2)):
        assert c.get("/api/state", headers=logins[index][0]).json()["cart"]["item_count"] == quantity
    runtime = app.extensions["cart_runtime"]
    runtime._active_user_id = logins[0][1]["user"]["id"]
    runtime._device_owner_session = hashlib.sha256(logins[0][1]["token"].encode()).hexdigest()
    runtime._device_bound = True
    for index, expected in enumerate((404, 409)):
        assert c.get("/api/camera/frame", params={
            "browser_session": logins[index][0]["X-Browser-Session"],
        }).status_code == expected
    c.post("/api/auth/logout", headers=logins[1][0], json={})
    assert runtime._device_bound
    c.post("/api/auth/logout", headers=logins[0][0], json={})
    assert not runtime._device_bound


def test_native_app_contract(env):
    app, client, accounts = env
    assert isinstance(app, FastAPI)
    assert client.get("/api/health").json()["ok"]
    assert client.get("/docs").status_code == 200
    assert client.get("/api/missing").status_code == 404
    assert client.get("/").status_code == 404  # Frontend owns HTML/history fallback.
    schema = client.get("/openapi.json").json()
    assert "/api/admin/products/{product_id}" in schema["paths"]
    assert len(schema["paths"]) >= 50
    assert "requestBody" in schema["paths"]["/api/auth/login"]["post"]
    assert (
        schema["components"]["securitySchemes"]["UserToken"]["name"] == "X-User-Token"
    )


@pytest.mark.parametrize(
    "path",
    [
        "/api/state",
        "/api/orders",
        "/api/member/summary",
        "/api/admin/products",
        "/api/admin/users",
    ],
)
def test_anonymous_blocked(env, path):
    assert env[1].get(path).status_code == 401


@pytest.mark.parametrize(
    "path",
    [
        "/api/admin/overview",
        "/api/admin/products",
        "/api/admin/inventory",
        "/api/admin/gifts",
        "/api/admin/knowledge",
        "/api/admin/device",
        "/api/admin/analytics/sales",
        "/api/admin/analytics/ranking",
        "/api/admin/members/overview",
    ],
)
def test_staff_boundary_and_live_data(env, path):
    _, c, accounts = env
    assert c.get(path, headers=auth(accounts)).status_code == 403
    for role in ("merchant", "admin"):
        response = c.get(path, headers=auth(accounts, role))
        assert response.status_code == 200, response.text


def test_admin_only_accounts(env):
    _, c, accounts = env
    assert (
        c.get("/api/admin/users", headers=auth(accounts, "merchant")).status_code == 403
    )
    r = c.post(
        "/api/admin/users",
        headers=auth(accounts, "admin"),
        json={
            "username": "new_merchant",
            "nickname": "新商家",
            "password": "secret-123",
            "role": "merchant",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["user"]["role"] == "merchant"
    assert (
        c.post(
            "/api/auth/register",
            json={
                "username": "bad_role",
                "nickname": "x",
                "password": "secret-123",
                "role": "admin",
            },
        ).status_code
        == 403
    )
    assert (
        c.put(
            "/api/auth/profile", headers=auth(accounts), json={"role": "admin"}
        ).status_code
        == 400
    )


def test_cookie_login_logout_and_cors(env):
    _, c, accounts = env
    r = c.post(
        "/api/auth/login",
        json={
            "identifier": "test_user",
            "password": "test-password-123",
            "browser_session": True,
        },
        headers={"Origin": "http://localhost:5173"},
    )
    assert r.status_code == 200, r.text
    assert "HttpOnly" in r.headers["set-cookie"]
    assert c.get("/api/auth/me").json()["user"]["role"] == "user"
    assert c.get("/api/state").status_code == 200
    assert (
        c.post(
            "/api/cart/clear", json={}, headers={"Origin": "https://untrusted.invalid"}
        ).status_code
        == 403
    )
    r = c.options(
        "/api/cart/clear",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert c.post("/api/auth/logout", json={}).status_code == 200
    assert c.get("/api/state").status_code == 401


def test_shopping_payment_and_isolation(env):
    app, c, accounts = env
    headers = auth(accounts)
    products = c.get("/api/products").json()["products"]
    p = products[0]
    r = c.post(f"/api/cart/items/{p['id']}/add", headers=headers, json={})
    assert r.status_code == 200, r.text
    assert r.json()["cart"]["item_count"] == 1
    assert (
        c.get("/api/state", headers=auth(accounts, "merchant")).json()["cart"][
            "item_count"
        ]
        == 0
    )
    r = c.post(
        "/api/checkout",
        headers=headers,
        json={"checkout_token": "test-checkout-unique-001"},
    )
    assert r.status_code == 201, r.text
    order = r.json()["order"]["order_number"]
    assert (
        c.get("/api/orders/" + order, headers=auth(accounts, "merchant")).status_code
        == 404
    )
    again = c.post(
        "/api/checkout",
        headers=headers,
        json={"checkout_token": "test-checkout-unique-001"},
    )
    assert again.json()["order"]["order_number"] == order
    paid = c.post(
        f"/api/orders/{order}/pay",
        headers=headers,
        json={"payment_method": "wechat_demo"},
    )
    assert paid.status_code == 200, paid.text
    points = c.get("/api/member/summary", headers=headers).json()["user"]["points"]
    assert points >= 1
    c.post(
        f"/api/orders/{order}/pay",
        headers=headers,
        json={"payment_method": "wechat_demo"},
    )
    assert (
        c.get("/api/member/summary", headers=headers).json()["user"]["points"] == points
    )


def test_request_context_concurrency(env):
    _, c, accounts = env
    product = c.get("/api/products").json()["products"][0]

    def add(role):
        return c.post(
            f"/api/cart/items/{product['id']}/add",
            headers=auth(accounts, role),
            json={},
        ).status_code

    roles = ["user"] * 7 + ["merchant"] * 4
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert all(code == 200 for code in pool.map(add, roles))
    assert c.get("/api/state", headers=auth(accounts)).json()["cart"]["item_count"] == 7
    assert (
        c.get("/api/state", headers=auth(accounts, "merchant")).json()["cart"][
            "item_count"
        ]
        == 4
    )


def test_validation_and_binary_response(env):
    _, c, accounts = env
    assert (
        c.post(
            "/api/auth/login",
            content="{bad",
            headers={"Content-Type": "application/json"},
        ).status_code
        == 400
    )
    assert (
        c.post("/api/voice/transcribe", headers=auth(accounts), files={}).status_code
        == 400
    )
    assert (
        c.post(
            "/api/voice/transcribe",
            headers=auth(accounts),
            files={"audio": ("bad.xyz", b"abc")},
        ).status_code
        == 400
    )
    assert c.get("/api/camera/frame", headers=auth(accounts)).status_code in (
        204,
        404,
        503,
    )
    assert (
        c.post("/api/cart/items/nope/add", headers=auth(accounts), json={}).status_code
        == 422
    )
    assert (
        c.post(
            "/api/cart/items/999999/add", headers=auth(accounts), json={}
        ).status_code
        == 404
    )


def test_knowledge_and_layout_revision(env):
    _, c, accounts = env
    headers = auth(accounts, "merchant")
    r = c.post(
        "/api/admin/knowledge",
        headers=headers,
        json={
            "title": "测试资料",
            "source": "测试门店",
            "content": "早餐可以选择苹果。",
        },
    )
    assert r.status_code == 200, r.text
    document = r.json()["id"]
    document_revision = next(d["revision"] for d in r.json()["documents"] if d["id"] == document)
    assert (
        c.put(
            f"/api/admin/knowledge/{document}",
            headers=headers,
            json={
                "title": "更新资料",
                "expected_revision": document_revision,
                "source": "测试门店",
                "content": "早餐选择水果。",
            },
        ).status_code
        == 200
    )
    assert (
        c.request("DELETE",f"/api/admin/knowledge/{document}", headers=headers,json={"expected_revision":next(d["revision"] for d in c.get("/api/admin/knowledge",headers=headers).json()["documents"] if d["id"]==document)}).status_code == 200
    )
    data = c.get("/api/store-map").json()
    payload = {"layout": data["layout"], "revision": data["revision"]}
    assert (
        c.put("/api/admin/store-layout", headers=headers, json=payload).status_code
        == 200
    )
    assert (
        c.put("/api/admin/store-layout", headers=headers, json=payload).status_code
        == 409
    )
    with_knowledge = c.post(
        "/api/shopping/plan", json={"purpose": "早餐", "use_knowledge": True}
    ).json()
    without = c.post(
        "/api/shopping/plan", json={"purpose": "早餐", "use_knowledge": False}
    ).json()
    assert with_knowledge["rag"]["enabled"] is True
    assert without["rag"]["enabled"] is False


def test_role_changes_and_disabled_accounts_take_effect(env):
    app, c, accounts = env
    user_id = accounts["merchant"]["user"]["id"]
    app.extensions["database"].set_user_role(user_id, "user")
    assert c.get(
        "/api/admin/products", headers=auth(accounts, "merchant")
    ).status_code in (401, 403)
    app.extensions["database"].deactivate_user(accounts["user"]["user"]["id"])
    assert c.get("/api/state", headers=auth(accounts)).status_code == 401


def test_assistant_confirmation_is_scoped_to_user(env):
    _, c, accounts = env
    p = c.get("/api/products").json()["products"][0]
    headers = auth(accounts)
    c.post(f"/api/cart/items/{p['id']}/add", headers=headers, json={})
    query = c.post(
        "/api/voice/command", headers=headers, json={"text": "购物车里有什么？"}
    )
    assert query.status_code == 200, query.text
    assert p["name"] in query.json()["text"]
    clear = c.post("/api/voice/command", headers=headers, json={"text": "清空购物车"})
    assert clear.status_code == 200, clear.text
    token = clear.json()["confirmation_token"]
    assert c.get("/api/state", headers=headers).json()["cart"]["item_count"] == 1
    wrong = c.post(
        "/api/voice/command",
        headers=auth(accounts, "merchant"),
        json={"text": "确认", "confirmation_token": token, "confirmed": True},
    )
    assert wrong.json()["action"] == "none"
    confirmed = c.post(
        "/api/voice/command",
        headers=headers,
        json={"text": "确认", "confirmation_token": token, "confirmed": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert c.get("/api/state", headers=headers).json()["cart"]["item_count"] == 0


def test_gift_management_and_redemption(env):
    app, c, accounts = env
    headers = auth(accounts, "merchant")
    response = c.post(
        "/api/admin/gifts",
        headers=headers,
        json={
            "gift_code": "TEST-GIFT",
            "name": "验收礼品",
            "description": "兑换测试",
            "points_cost": 1,
            "stock_quantity": 1,
        },
    )
    assert response.status_code == 201, response.text
    gift = response.json()["gift"]
    assert (
        c.put(
            f"/api/admin/gifts/{gift['id']}",
            headers=headers,
            json={"name": "更新的礼品", "points_cost": 1},
        ).status_code
        == 200
    )
    user_headers = auth(accounts)
    p = c.get("/api/products").json()["products"][0]
    c.post(f"/api/cart/items/{p['id']}/add", headers=user_headers, json={})
    order = c.post("/api/checkout", headers=user_headers, json={}).json()["order"][
        "order_number"
    ]
    c.post(
        f"/api/orders/{order}/pay",
        headers=user_headers,
        json={"payment_method": "wechat_demo"},
    )
    result = c.post(
        "/api/member/redeem", headers=user_headers, json={"gift_id": gift["id"]}
    )
    assert result.status_code == 200, result.text
    assert result.json()["redemptions"][0]["gift_name"] == "更新的礼品"
    assert (
        c.post(
            "/api/member/redeem", headers=user_headers, json={"gift_id": gift["id"]}
        ).status_code
        == 409
    )
