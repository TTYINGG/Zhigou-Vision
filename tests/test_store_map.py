import copy
import json

import pytest

from tests.authenticated_app import create_app
from database import Database
from store_map import build_store_map, load_layout, locate_product


def test_product_location_matches_zone_and_shelf_and_bottom_up_level():
    layout = load_layout()
    product = {"zone": "演示水果区", "shelf": "A-01货架", "level": "第二层"}
    result = locate_product(product, layout)
    assert result["map_shelf_id"] == "fruit-a01"
    assert result["map_level"] == 2
    assert result["map_status"] == "located"
    assert "从下往上" in result["map_message"]
    assert locate_product({**product, "zone": "其他门店"}, layout)["map_shelf_id"] is None
    assert locate_product({**product, "shelf": "未建模货架"}, layout)["map_status"] == "unmapped"


@pytest.mark.parametrize("level", ["第4层", "第0层", "", "冰柜左边", "-1", "第二层右侧"])
def test_unknown_or_out_of_range_level_never_marks_a_wrong_level(level):
    result = locate_product({"zone": "演示水果区", "shelf": "A-01货架", "level": level}, load_layout())
    assert result["map_shelf_id"] == "fruit-a01"
    assert result["map_level"] is None
    assert result["map_status"] == "shelf_only"


@pytest.mark.parametrize("change", ["duplicate", "outside", "levels", "nan", "color", "entrance"])
def test_invalid_layout_rejected(tmp_path, change):
    layout = copy.deepcopy(load_layout())
    if change == "duplicate": layout["shelves"].append(layout["shelves"][0])
    if change == "outside": layout["shelves"][0]["x"] = 100
    if change == "levels": layout["shelves"][0]["levels"] = 0
    if change == "nan": layout["width"] = float("nan")
    if change == "color": layout["shelves"][0]["color"] = 123
    if change == "entrance": layout["entrance"]["x"] = -1
    path = tmp_path / "layout.json"
    path.write_text(json.dumps(layout), encoding="utf-8")
    with pytest.raises(ValueError): load_layout(path)


def test_admin_position_edits_update_map_without_changing_cart(tmp_path):
    path = tmp_path / "map.db"
    app = create_app(path, require_user_auth=True)
    client = app.test_client()
    database = Database(path)
    apple = database.get_product_by_label("apple")
    database.sync_cart_snapshot({"apple": 1})
    response = client.put(f"/api/admin/products/{apple['id']}", json={"zone": "演示饮料区", "shelf": "C-01货架", "level": "第3层"})
    assert response.status_code == 200
    payload = client.get("/api/store-map").get_json()
    product = next(item for item in payload["products"] if item["id"] == apple["id"])
    assert product["map_shelf_id"] == "drink-c01"
    assert product["map_level"] == 3
    assert product["price_cents"] == apple["price_cents"]
    assert database.get_cart()["item_count"] == 1
    database.set_product_active(apple["id"], False)
    assert apple["id"] not in [item["id"] for item in client.get("/api/store-map").get_json()["products"]]
    assert client.get("/map").status_code == 200
    assert client.get("/assets/store-model.js").status_code == 200


def test_missing_product_position_not_guessed(tmp_path):
    database = Database(tmp_path / "unmapped.db")
    database.initialize()
    payload = build_store_map(database.list_admin_products())
    assert all(item["map_shelf_id"] is None for item in payload["products"])
