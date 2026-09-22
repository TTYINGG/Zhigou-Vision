import sqlite3

import pytest

from database import Database


def test_decrement_last_visual_item_with_legacy_positive_total_constraint(tmp_path):
    db = Database(tmp_path / 'legacy-positive.db')
    db.initialize()
    other = db.register_user('other_shopper', '其他用户', 'Test-only-49382')['user']['id']
    apple = db.add_vision_item('apple')['product']['id']
    db.add_vision_item('apple', user_id=other)
    with db._connect() as connection:
        connection.execute('''CREATE TRIGGER legacy_positive_total BEFORE UPDATE ON cart_items
            WHEN NEW.vision_quantity + NEW.qr_quantity <= 0
            BEGIN SELECT RAISE(ABORT, 'legacy positive total'); END''')
    assert db.decrement_vision_item(apple)['item_count'] == 0
    assert db.get_cart(other)['item_count'] == 1


def test_initialize_seeds_queryable_products(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    apple = db.get_product_by_label("apple")
    assert apple == {
        "id": apple["id"],
        "sku": "1001",
        "recognition_label": "apple",
        "recognition_mode": "vision",
        "name": "苹果",
        "price_cents": 350,
        "price_display": "¥3.50",
        "active": True,
    }
    assert db.get_product_by_label("person") is None
    assert "banana" in {item["recognition_label"] for item in db.list_products()}


def test_initialize_seeds_visual_and_qr_catalogs(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    product_list = db.list_products()
    products = {item["recognition_label"]: item for item in product_list}
    assert len([item for item in product_list if item["recognition_mode"] == "vision"]) == 32
    assert len([item for item in product_list if item["recognition_mode"] == "qr"]) == 5
    assert products["bottle"]["name"] == "矿泉水/瓶装饮料"
    assert products["bottle"]["price_cents"] == 500
    assert products["book"]["name"] == "书本"
    assert products["cell phone"]["name"] == "手机"
    assert products["laptop"]["name"] == "笔记本电脑"
    assert products["tablet"]["sku"] == "9001"
    assert products["tablet"]["recognition_mode"] == "qr"


def test_reinitialize_adds_products_and_preserves_orders_and_bottle_price(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    order = db.checkout()

    with db._connect() as connection:
        connection.execute(
            "UPDATE products SET name = ?, price_cents = ? WHERE recognition_label = ?",
            ("瓶装饮料", 575, "bottle"),
        )
        connection.execute("DELETE FROM products WHERE recognition_label = ?", ("book",))

    db.initialize()
    bottle = db.get_product_by_label("bottle")
    assert bottle["name"] == "矿泉水/瓶装饮料"
    assert bottle["price_cents"] == 575
    assert len(db.list_products()) == 37
    assert db.list_orders(1)[0]["order_number"] == order["order_number"]


def test_snapshot_replaces_cart_counts_and_reports_unknown(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    first = db.sync_cart_snapshot({"apple": 2, "banana": 1, "person": 1})
    assert first["unknown_labels"] == ["person"]
    assert first["cart"]["item_count"] == 3
    assert first["cart"]["total_cents"] == 950

    second = db.sync_cart_snapshot({"apple": 1})
    assert second["cart"]["item_count"] == 1
    assert second["cart"]["total_cents"] == 350
    assert [item["recognition_label"] for item in second["cart"]["items"]] == ["apple"]

    empty = db.sync_cart_snapshot({})
    assert empty["cart"]["items"] == []
    assert empty["cart"]["total_cents"] == 0


def test_checkout_snapshots_items_and_clears_cart(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 2, "banana": 1})

    order = db.checkout()

    assert order["order_number"].startswith("SC-")
    assert order["total_cents"] == 950
    assert order["item_count"] == 3
    assert len(order["items"]) == 2
    assert db.get_cart()["items"] == []
    assert db.list_orders(1)[0]["order_number"] == order["order_number"]


def test_checkout_creates_pending_payment_order(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})

    order = db.checkout("checkout-demo-001")

    assert order["payment_status"] == "pending"
    assert order["payment_status_display"] == "待支付"
    assert order["payment_method"] is None
    assert order["payment_method_display"] is None
    assert order["paid_at"] is None
    assert order["payment_number"] is None


def test_checkout_reuses_order_for_same_checkout_token_after_cart_is_cleared(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"banana": 1})

    first = db.checkout("checkout-demo-retry")
    retry = db.checkout("checkout-demo-retry")

    assert db.get_cart()["items"] == []
    assert retry["order_number"] == first["order_number"]
    assert len(db.list_orders()) == 1


def test_pay_order_is_idempotent_and_preserves_checkout_snapshot(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 2})
    created = db.checkout("checkout-demo-pay")

    with db._connect() as connection:
        connection.execute(
            "UPDATE products SET price_cents = ? WHERE recognition_label = ?",
            (99999, "apple"),
        )

    paid = db.pay_order(created["order_number"], "wechat_demo")
    repeated = db.pay_order(created["order_number"], "alipay_demo")

    assert paid["payment_status"] == "paid"
    assert paid["payment_status_display"] == "已支付"
    assert paid["payment_method"] == "wechat_demo"
    assert paid["payment_method_display"] == "微信支付（演示）"
    assert paid["payment_number"].startswith("PAY-")
    assert paid["paid_at"] is not None
    assert paid["total_cents"] == 700
    assert repeated["payment_number"] == paid["payment_number"]
    assert repeated["payment_method"] == "wechat_demo"


def test_pending_order_can_be_cancelled_and_cannot_be_paid(tmp_path):
    db = Database(tmp_path / "cancel-order.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    created = db.checkout("cancel-order-001")

    cancelled = db.cancel_order(created["order_number"])

    assert cancelled["order_status"] == "cancelled"
    assert cancelled["order_status_display"] == "已取消"
    assert cancelled["payment_status"] == "pending"
    with pytest.raises(ValueError, match="订单已取消"):
        db.pay_order(created["order_number"], "wechat_demo")


def test_paid_order_cannot_be_cancelled(tmp_path):
    db = Database(tmp_path / "paid-cancel.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    created = db.checkout("paid-cancel-001")
    db.pay_order(created["order_number"], "wechat_demo")

    with pytest.raises(ValueError, match="订单已支付"):
        db.cancel_order(created["order_number"])


def test_get_order_returns_complete_checkout_snapshot_and_preserves_history(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 2, "banana": 1})

    created = db.checkout()
    db.sync_cart_snapshot({"apple": 1})

    found = db.get_order(created["order_number"])

    assert found == created
    assert found["items"][0]["recognition_label"] == "apple"
    assert db.get_order("SC-MISSING") is None


@pytest.mark.parametrize(
    ("stored_created_at", "expected_created_at"),
    [
        ("2026-08-05 02:34:59", "2026-08-05 10:34:59"),
        ("2026-08-05 20:30:00", "2026-08-06 04:30:00"),
        ("legacy-time", "legacy-time"),
    ],
)
def test_order_created_at_is_returned_in_china_standard_time(
    tmp_path,
    stored_created_at,
    expected_created_at,
):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    created = db.checkout()

    with db._connect() as connection:
        connection.execute(
            "UPDATE orders SET created_at = ? WHERE order_number = ?",
            (stored_created_at, created["order_number"]),
        )

    assert db.get_order(created["order_number"])["created_at"] == expected_created_at
    assert db.list_orders(1)[0]["created_at"] == expected_created_at


def test_checkout_rejects_empty_cart(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    with pytest.raises(ValueError, match="购物车为空，无法下单"):
        db.checkout()


def test_add_vision_item_accumulates_without_snapshot_removal(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    first = db.add_vision_item("apple")
    second = db.add_vision_item("apple")

    assert first["cart"]["item_count"] == 1
    assert second["cart"]["item_count"] == 2
    assert second["cart"]["total_cents"] == 700
    assert second["cart"]["items"][0]["vision_quantity"] == 2


def test_add_vision_item_rejects_unknown_label(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    with pytest.raises(ValueError, match="unknown vision product"):
        db.add_vision_item("person")


def test_decrement_and_remove_visual_cart_item(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.add_vision_item("apple", 2)
    apple_id = db.get_product_by_label("apple")["id"]

    decremented = db.decrement_vision_item(apple_id)
    assert decremented["item_count"] == 1
    assert decremented["total_cents"] == 350

    removed = db.remove_cart_item(apple_id)
    assert removed["items"] == []
    assert removed["total_cents"] == 0


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5])
def test_visual_cart_mutations_require_positive_integer_quantity(tmp_path, quantity):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    apple_id = db.get_product_by_label("apple")["id"]

    with pytest.raises(ValueError, match="positive integer"):
        db.add_vision_item("apple", quantity)
    with pytest.raises(ValueError, match="positive integer"):
        db.decrement_vision_item(apple_id, quantity)


def create_legacy_database(path):
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE products (
                id INTEGER PRIMARY KEY,
                recognition_label TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                price_cents INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE cart_items (
                product_id INTEGER PRIMARY KEY REFERENCES products(id),
                quantity INTEGER NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                order_number TEXT NOT NULL UNIQUE,
                total_cents INTEGER NOT NULL,
                item_count INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE order_items (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                recognition_label TEXT NOT NULL,
                name TEXT NOT NULL,
                unit_price_cents INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                subtotal_cents INTEGER NOT NULL
            );
            INSERT INTO products(id, recognition_label, name, price_cents)
            VALUES (1, 'apple', '苹果', 350);
            INSERT INTO cart_items(product_id, quantity) VALUES (1, 2);
            INSERT INTO orders(id, order_number, total_cents, item_count)
            VALUES (1, 'SC-LEGACY', 350, 1);
            INSERT INTO order_items(
                order_id, product_id, recognition_label, name,
                unit_price_cents, quantity, subtotal_cents
            ) VALUES (1, 1, 'apple', '苹果', 350, 1, 350);
            """
        )


def test_initialize_migrates_v1_cart_and_preserves_orders(tmp_path):
    path = tmp_path / "legacy.db"
    create_legacy_database(path)
    db = Database(path)

    db.initialize()

    cart = db.get_cart()
    assert cart["items"][0]["vision_quantity"] == 2
    assert cart["items"][0]["qr_quantity"] == 0
    assert db.list_orders(10)[0]["order_number"] == "SC-LEGACY"
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 4


def test_initialize_migrates_legacy_orders_to_paid_payment_state(tmp_path):
    path = tmp_path / "legacy-payment.db"
    create_legacy_database(path)
    db = Database(path)

    db.initialize()

    order = db.get_order("SC-LEGACY")
    assert order["payment_status"] == "paid"
    assert order["payment_status_display"] == "已支付"
    assert order["payment_method"] is None
    assert order["paid_at"] is None
    assert order["payment_number"] is None
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 4


def test_initialize_repairs_a_partially_upgraded_v1_cart_schema(tmp_path):
    path = tmp_path / "partial-v2.db"
    create_legacy_database(path)
    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE products ADD COLUMN sku TEXT")
        connection.execute("ALTER TABLE products ADD COLUMN recognition_mode TEXT")
        connection.execute(
            "UPDATE products SET sku = '1001', recognition_mode = 'vision' WHERE id = 1"
        )
        connection.execute("PRAGMA user_version = 1")

    db = Database(path)
    db.initialize()

    cart = db.get_cart()
    assert cart["items"][0]["vision_quantity"] == 2
    assert cart["items"][0]["qr_quantity"] == 0
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 4


def test_visual_snapshot_does_not_delete_qr_quantity(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    result = db.add_qr_item("9001")
    assert result["cart"]["total_cents"] == 249900

    db.sync_cart_snapshot({"apple": 1})
    cart = db.get_cart()
    by_sku = {item["sku"]: item for item in cart["items"]}
    assert by_sku["9001"]["qr_quantity"] == 1
    assert by_sku["1001"]["vision_quantity"] == 1

    db.sync_cart_snapshot({})
    cart = db.get_cart()
    assert [item["sku"] for item in cart["items"]] == ["9001"]
    assert cart["items"][0]["qr_quantity"] == 1


def test_qr_remove_cannot_remove_visual_quantity(tmp_path):
    db = Database(tmp_path / "cart.db")
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    apple = db.get_product_by_label("apple")

    with pytest.raises(ValueError, match="请将商品移出摄像头范围"):
        db.remove_qr_item(apple["id"], 1)


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5])
def test_add_qr_item_requires_positive_integer_quantity(tmp_path, quantity):
    db = Database(tmp_path / "cart.db")
    db.initialize()

    with pytest.raises(ValueError, match="positive integer"):
        db.add_qr_item("9001", quantity)
