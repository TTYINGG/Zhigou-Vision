import copy

import pytest

from tests.authenticated_app import create_app
from database import Database
from store_map import get_saved_layout, load_layout


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "store.db"
    client = create_app(path).test_client()
    return client, Database(path), path


def update(client, layout, revision=0):
    return client.put("/api/admin/store-layout", json={"layout": layout, "revision": revision})


def test_floors_walls_and_shelf_types_persist_after_restarting(store):
    client, database, path = store
    layout = client.get("/api/store-map").get_json()["layout"]
    layout["floors"].append({"id": "second", "name": "2楼", "width": 24, "depth": 18})
    layout["walls"].append({"id": "wall-one", "name": "北墙", "floor_id": "second", "x": 0, "z": 0, "width": 20, "depth": .2, "height": 3, "color": "#bbbbbb"})
    layout["shelves"][0].update(floor_id="second", kind="fridge", x=11, z=8)
    assert update(client, layout).status_code == 200
    restarted = create_app(path).test_client()
    saved = restarted.get("/api/store-map").get_json()
    assert saved["revision"] == 1
    assert saved["layout"]["walls"][0]["name"] == "北墙"
    shelf = saved["layout"]["shelves"][0]
    assert (shelf["floor_id"], shelf["kind"], shelf["x"], shelf["z"]) == ("second", "fridge", 11, 8)
    assert restarted.get("/map/edit").status_code == 200


def test_renaming_and_changing_floor_keeps_product_association(store):
    client, database, _ = store
    apple = database.get_product_by_label("apple")
    banana = database.get_product_by_label("banana")
    database.update_product(apple["id"], zone="演示水果区", shelf="A-01货架", level="第2层")
    database.update_product(banana["id"], zone="演示水果区", shelf="A-02货架", level="第1层")
    layout = load_layout()
    layout["floors"].append({"id": "upstairs", "name": "生鲜二楼", "width": 20, "depth": 16})
    # Swap labels: updating by original product IDs avoids cascading A->B->A mistakes.
    layout["shelves"][0].update(name="A-02货架", floor_id="upstairs")
    layout["shelves"][1]["name"] = "A-01货架"
    assert update(client, layout).status_code == 200
    products = {item["id"]: item for item in client.get("/api/store-map").get_json()["products"]}
    assert products[apple["id"]]["map_shelf_id"] == "fruit-a01"
    assert products[apple["id"]]["map_floor_name"] == "生鲜二楼"
    assert products[banana["id"]]["map_shelf_id"] == "fruit-a02"


def test_cannot_delete_occupied_shelf_or_reduce_occupied_level(store):
    client, database, _ = store
    apple = database.get_product_by_label("apple")
    database.update_product(apple["id"], zone="演示水果区", shelf="A-01货架", level="第2层")
    layout = load_layout()
    removed = copy.deepcopy(layout)
    removed["shelves"] = removed["shelves"][1:]
    assert update(client, removed).status_code == 400
    layout["shelves"][0]["levels"] = 1
    assert update(client, layout).status_code == 400
    assert get_saved_layout(database)[1] == 0
    assert database.list_products()[0]["shelf"] == "A-01货架"


def test_stale_revision_does_not_overwrite(store):
    client, database, _ = store
    layout = load_layout()
    layout["name"] = "第一个窗口的超市"
    assert update(client, layout).status_code == 200
    layout["name"] = "过期窗口的超市"
    assert update(client, layout).status_code == 409
    assert get_saved_layout(database)[0]["name"] == "第一个窗口的超市"


@pytest.mark.parametrize("invalid", ["no_floor", "bad_floor", "outside", "wall_id_collision", "bad_kind", "tiny_shelf"])
def test_invalid_edit_is_atomic(store, invalid):
    client, database, _ = store
    layout = load_layout()
    if invalid == "no_floor": layout["floors"] = []
    if invalid == "bad_floor": layout["shelves"][0]["floor_id"] = "missing"
    if invalid == "outside": layout["floors"][0]["width"] = 5
    if invalid == "wall_id_collision": layout["walls"] = [{**layout["shelves"][0]}]
    if invalid == "bad_kind": layout["shelves"][0]["kind"] = "unknown"
    if invalid == "tiny_shelf": layout["shelves"][0]["width"] = .1
    assert update(client, layout).status_code == 400
    assert get_saved_layout(database)[1] == 0
