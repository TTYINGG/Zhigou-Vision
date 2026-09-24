import io
import copy
import pytest

from PIL import Image
from fastapi.testclient import TestClient

from zhigou.api.app import create_app
from zhigou.domain.store_map import get_saved_layout, initialize_layout_store, save_layout
from zhigou.domain.store_map import load_layout, locate_product, validate_layout
from zhigou.domain.demo_data import enrich_demo_catalog
from zhigou.infrastructure.database import Database


def test_product_image_upload_is_optional_and_validated(tmp_path):
    app = create_app(tmp_path / "catalog.db")
    db = app.extensions["database"]
    account = db.register_user("merchant_media", "商户", "test-password-123")
    db.set_user_role(account["user"]["id"], "merchant")
    token = db.authenticate_user("merchant_media", "test-password-123")["token"]
    headers = {"X-User-Token": token}
    with TestClient(app) as client:
        payload = {"sku": "media-1", "recognition_label": "media-1", "recognition_mode": "qr", "name": "图片商品", "price_cents": 100}
        created = client.post("/api/admin/products", json=payload, headers=headers)
        assert created.status_code == 201
        product = created.json()["product"]
        assert product["image_url"] is None
        assert client.get(f"/api/products/{product['id']}/image").status_code == 404
        bad = client.post(f"/api/admin/products/{product['id']}/image", files={"file": ("bad.png", b"not-image", "image/png")}, headers=headers)
        assert bad.status_code == 400
        assert client.post(f"/api/admin/products/{product['id']}/image", files={"file": ("too-big.png", b"x" * (3 * 1024 * 1024 + 1), "image/png")}, headers=headers).status_code == 413
        assert client.post(f"/api/admin/products/{product['id']}/image", files={"file": ("bad.png", b"not-image", "image/png")}).status_code == 401
        picture = io.BytesIO()
        Image.new("RGB", (32, 32), "#419f84").save(picture, format="PNG")
        uploaded = client.post(f"/api/admin/products/{product['id']}/image", files={"file": ("item.png", picture.getvalue(), "image/png")}, headers=headers)
        assert uploaded.status_code == 200
        url = uploaded.json()["product"]["image_url"]
        assert url == f"/api/products/{product['id']}/image"
        image = client.get(url)
        assert image.status_code == 200 and image.headers["content-type"] == "image/webp"
        assert db.list_products()[-1]["image_url"] == url


def test_layout_shelves_and_product_placement_are_relational(tmp_path):
    db = Database(tmp_path / "relations.db")
    db.initialize()
    initialize_layout_store(db)
    shelves = db.list_store_shelves()
    assert any(shelf["id"] == "fruit-a01" for shelf in shelves)
    product = db.create_product("placement-1", "placement-1", "qr", "关联商品", 200, shelf_id="fruit-a01", level="第2层")
    assert product["shelf_id"] == "fruit-a01"
    with db._connect() as connection:
        assert connection.execute("SELECT shelf_id FROM product_shelf_assignments WHERE product_id=?", (product["id"],)).fetchone()[0] == "fruit-a01"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    layout, revision = get_saved_layout(db)
    layout["shelves"] = [s for s in layout["shelves"] if s["id"] != "fruit-a01"]
    with pytest.raises(ValueError, match="关联商品"):
        save_layout(db, layout, revision)


def test_fixture_library_is_persisted_but_cannot_be_used_as_product_shelf(tmp_path):
    db = Database(tmp_path / "fixtures.db")
    db.initialize()
    initialize_layout_store(db)
    layout, revision = get_saved_layout(db)
    layout["fixtures"].append({
        "id": "checkout-1", "name": "一号收银台", "floor_id": "floor-1",
        "kind": "checkout", "x": 0.5, "z": 0.5, "width": 2,
        "depth": 1, "height": 1, "rotation": 0, "color": "#71848d",
    })
    save_layout(db, layout, revision)
    assert get_saved_layout(db)[0]["fixtures"][0]["kind"] == "checkout"
    with pytest.raises(ValueError, match="货架"):
        db.create_product("fixture-only", "fixture-only", "qr", "不可放在收银台", 100, shelf_id="checkout-1")
    invalid = copy.deepcopy(load_layout())
    invalid["fixtures"] = [{**layout["fixtures"][0], "kind": "unknown"}]
    with pytest.raises(ValueError, match="设施类型"):
        validate_layout(invalid)


def test_legacy_text_location_backfills_and_survives_shelf_rename(tmp_path):
    db = Database(tmp_path / "legacy-location.db")
    db.initialize()
    legacy = db.create_product("legacy-loc", "legacy-loc", "qr", "旧商品", 100,
                               zone="演示水果区", shelf="A-01货架", level="第2层")
    initialize_layout_store(db)
    assert next(p for p in db.list_admin_products() if p["id"] == legacy["id"])["shelf_id"] == "fruit-a01"
    layout, revision = get_saved_layout(db)
    layout["shelves"][0]["name"] = "新货架名"
    save_layout(db, layout, revision)
    updated = next(p for p in db.list_admin_products() if p["id"] == legacy["id"])
    assert updated["shelf_id"] == "fruit-a01"
    assert updated["shelf"] == "新货架名"


def test_explicitly_unplacing_product_survives_restart(tmp_path):
    db = Database(tmp_path / "unplace.db")
    db.initialize()
    initialize_layout_store(db)
    product = db.create_product("unplace-1", "unplace-1", "qr", "待上架商品", 100,
                                shelf_id="fruit-a01", level="第2层")
    cleared = db.update_product(product["id"], shelf_id=None)
    assert cleared["shelf_id"] is None
    assert not cleared["zone"] and not cleared["shelf"] and not cleared["level"]
    initialize_layout_store(db)
    after_restart = next(p for p in db.list_admin_products() if p["id"] == product["id"])
    assert after_restart["shelf_id"] is None
    assert locate_product(after_restart, get_saved_layout(db)[0])["map_status"] == "unmapped"


def test_demo_enrichment_respects_explicit_unplaced_decision(tmp_path):
    db = Database(tmp_path / "demo-unplace.db")
    db.initialize()
    initialize_layout_store(db)
    enrich_demo_catalog(db)
    apple = next(p for p in db.list_admin_products() if p["recognition_label"] == "apple")
    assert apple["shelf_id"] == "fruit-a01"
    db.update_product(apple["id"], shelf_id=None)
    initialize_layout_store(db)
    enrich_demo_catalog(db)
    apple = next(p for p in db.list_admin_products() if p["id"] == apple["id"])
    assert apple["shelf_id"] is None and not apple["zone"]
    db.update_product(apple["id"], shelf_id="fruit-a02")
    enrich_demo_catalog(db)
    apple = next(p for p in db.list_admin_products() if p["id"] == apple["id"])
    assert apple["shelf_id"] == "fruit-a02"
