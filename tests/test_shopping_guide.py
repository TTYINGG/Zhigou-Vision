import json

import pytest

from tests.authenticated_app import create_app
from database import Database, PRODUCT_GUIDE_FIELDS
from deepseek_service import DeepSeekService, DeepSeekRequestError
from shopping_guide import build_shopping_plan


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "guide.db")
    database.initialize()
    return database


def test_guide_metadata_survives_restart_and_partial_edit(db):
    product = db.create_product("guide-1", "guide-food", "qr", "早餐面包", 650,
                                stock_quantity=8, unit="1袋", purpose_tags="早餐、野餐",
                                category="食品", zone="食品区", shelf="A-03", level="第2层")
    db.update_product(product["id"], price_cents=700)
    db.initialize()
    updated = next(item for item in db.list_products() if item["id"] == product["id"])
    assert updated["location_display"] == "食品区 · A-03 · 第2层"
    assert updated["purpose_tags"] == "早餐、野餐"
    assert updated["price_cents"] == 700


def test_existing_database_gets_empty_location_without_losing_cart(db):
    db.sync_cart_snapshot({"apple": 2})
    with db._connect() as connection:
        for field in PRODUCT_GUIDE_FIELDS:
            connection.execute(f"ALTER TABLE products DROP COLUMN {field}")
    db.initialize()
    assert db.get_cart()["item_count"] == 2
    assert db.list_products()[0]["location_display"] == "位置待商家补充"


def test_invalid_metadata_does_not_partially_update(db):
    product = db.list_products()[0]
    with pytest.raises(ValueError):
        db.update_product(product["id"], name="不应保存", zone=["A"])
    assert db.list_products()[0]["name"] == product["name"]
    with pytest.raises(ValueError):
        db.create_product("bad-1", "bad-1", "qr", "无效商品", 100, level="a" * 41)
    assert not any(item["sku"] == "bad-1" for item in db.list_products())


def test_plan_excludes_unavailable_and_preserves_canonical_price(db):
    apple = db.get_product_by_label("apple")
    banana = db.get_product_by_label("banana")
    db.update_product(apple["id"], price_cents=1234, zone="水果区", shelf="F-01", level="第3层")
    db.set_product_active(banana["id"], False)
    db.adjust_stock(apple["id"], -100)
    plan = build_shopping_plan("想买水果", db.list_admin_products())
    assert apple["id"] not in [item["id"] for item in plan["items"]]
    assert banana["id"] not in [item["id"] for item in plan["items"]]
    db.adjust_stock(apple["id"], 1)
    plan = build_shopping_plan("想买苹果", db.list_admin_products())
    assert plan["items"][0]["price_cents"] == 1234
    assert plan["items"][0]["location_display"] == "水果区 · F-01 · 第3层"
    assert plan["total_cents"] == sum(item["price_cents"] for item in plan["items"])
    assert db.get_cart()["item_count"] == 0


def test_purpose_tags_work_for_new_product_and_exclusions(db):
    product = db.create_product("clean-1", "clean-1", "qr", "多用途抹布", 900, stock_quantity=4, purpose_tags="打扫、清洁")
    plan = build_shopping_plan("今天打扫家里", db.list_admin_products())
    assert product["id"] in [item["id"] for item in plan["items"]]
    plan = build_shopping_plan("准备生日聚会，不要饮料和蛋糕", db.list_admin_products())
    assert all("饮料" not in item["name"] and "蛋糕" not in item["name"] for item in plan["items"])
    assert build_shopping_plan("买宇宙飞船", db.list_admin_products())["items"] == []


def test_provider_cannot_inject_products_or_change_price(db):
    product = db.get_product_by_label("apple")
    service = DeepSeekService(api_key="test-only")
    service._request = lambda request: json.dumps({"choices": [{"message": {"content": json.dumps({"product_ids": [product["id"], 999999, product["id"]]})}}]}).encode("utf-8")
    plan = build_shopping_plan("想买点水果", db.list_admin_products(), service)
    assert plan["source"] == "deepseek"
    assert len(plan["items"]) == 1
    assert plan["items"][0]["price_cents"] == product["price_cents"]


def test_provider_failure_falls_back(db):
    service = DeepSeekService(api_key="test-only")
    def fail(request):
        raise DeepSeekRequestError("offline")
    service._request = fail
    plan = build_shopping_plan("准备早餐", db.list_admin_products(), service)
    assert plan["source"] == "local_fallback"
    assert plan["items"]


def test_admin_to_guide_api_flow(tmp_path, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    import app as app_module
    monkeypatch.setattr(app_module, "get_deepseek_service", lambda: DeepSeekService())
    client = create_app(tmp_path / "flow.db", require_user_auth=True).test_client()
    created = client.post("/api/admin/products", json={"sku": "guide-api", "recognition_label": "guide-api", "recognition_mode": "qr", "name": "露营专用纸巾", "price_cents": 399, "stock_quantity": 10, "purpose_tags": "露营", "zone": "日用品区", "shelf": "C-02", "level": "第1层"})
    assert created.status_code == 201
    product = created.get_json()["product"]
    assert client.put(f"/api/admin/products/{product['id']}", json={"level": "第2层"}).status_code == 200
    response = client.post("/api/shopping/plan", json={"purpose": "准备露营"})
    assert response.status_code == 200
    item = next(item for item in response.get_json()["items"] if item["id"] == product["id"])
    assert item["location_display"] == "日用品区 · C-02 · 第2层"
    assert client.post("/api/shopping/plan", json={"purpose": []}).status_code == 400
    assert client.post("/api/shopping/plan", json={"purpose": "a" * 501}).status_code == 400
    assert client.get("/guide").status_code == 200
