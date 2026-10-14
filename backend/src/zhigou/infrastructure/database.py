import sqlite3
from zhigou.infrastructure.catalog_schema import ensure_catalog_schema
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
from pathlib import Path
from uuid import uuid4

SCHEMA_VERSION = 5

PRODUCT_GUIDE_FIELDS = {
    "category": 40, "unit": 40, "purpose_tags": 300,
    "description": 500, "zone": 60, "shelf": 60, "level": 40,
}
DEFAULT_USER_ID = 1
PASSWORD_HASH_ITERATIONS = 120000
USERNAME_PATTERN = re.compile(r"^[\w.-]{3,32}$", re.UNICODE)


class InvalidCredentialsError(ValueError):
    pass


class AccountDisabledError(ValueError):
    def __init__(self, user):
        super().__init__("账号已停用")
        self.user = user

INVENTORY_SOURCE_DISPLAY = {
    "initial": "初始库存",
    "manual_in": "手动入库",
    "manual_out": "手动出库",
    "sale": "销售出库",
    "legacy": "历史记录",
    "gift_redeem": "积分兑换出库",
}

SALES_TIME_BANDS = (
    (0, 6, "00:00-06:00"),
    (6, 10, "06:00-10:00"),
    (10, 14, "10:00-14:00"),
    (14, 18, "14:00-18:00"),
    (18, 22, "18:00-22:00"),
    (22, 24, "22:00-24:00"),
)

_VISION_PRODUCT_DETAILS = (
    ("apple", "苹果", 350),
    ("banana", "香蕉", 250),
    ("orange", "橙子", 400),
    ("bottle", "矿泉水/瓶装饮料", 500),
    ("cup", "杯装饮料", 450),
    ("sandwich", "三明治", 1200),
    ("pizza", "披萨", 1800),
    ("donut", "甜甜圈", 800),
    ("cake", "蛋糕", 2200),
    ("wine glass", "红酒杯", 1200),
    ("bowl", "碗", 800),
    ("broccoli", "西兰花", 650),
    ("carrot", "胡萝卜", 300),
    ("hot dog", "热狗", 1000),
    ("toothbrush", "牙刷", 600),
    ("book", "书本", 2800),
    ("cell phone", "手机", 299900),
    ("laptop", "笔记本电脑", 599900),
    ("mouse", "鼠标", 5900),
    ("keyboard", "键盘", 12900),
    ("remote", "遥控器", 3900),
    ("backpack", "双肩包", 8900),
    ("handbag", "手提包", 15900),
    ("umbrella", "雨伞", 3900),
    ("suitcase", "行李箱", 29900),
    ("fork", "叉子", 800),
    ("knife", "餐刀", 1200),
    ("spoon", "勺子", 800),
    ("scissors", "剪刀", 1500),
    ("clock", "时钟", 5900),
    ("sports ball", "运动球", 7900),
    ("teddy bear", "玩具熊", 6900),
)

VISION_PRODUCTS = tuple(
    (str(1001 + index), label, name, price_cents, "vision")
    for index, (label, name, price_cents) in enumerate(_VISION_PRODUCT_DETAILS)
)

# Retained for databases created by older QR-capable builds. Current user and
# device interfaces expose visual products only.
QR_PRODUCTS = (
    ("9001", "tablet", "平板电脑", 249900, "qr"),
    ("9002", "boxed milk", "盒装牛奶", 550, "qr"),
    ("9003", "tissue", "纸巾", 450, "qr"),
    ("9004", "potato chips", "袋装薯片", 800, "qr"),
    ("9005", "gel pen", "中性笔", 250, "qr"),
)

DEFAULT_PRODUCTS = VISION_PRODUCTS + QR_PRODUCTS
CHINA_TIMEZONE = timezone(timedelta(hours=8))
PAYMENT_METHODS = {
    "wechat_demo": "微信支付（演示）",
    "alipay_demo": "支付宝（演示）",
}
PAYMENT_STATUS_DISPLAY = {
    "pending": "待支付",
    "paid": "已支付",
}
MEMBERSHIP_LEVEL_DISPLAY = {
    "basic": "普通会员",
    "silver": "银卡会员",
    "gold": "金卡会员",
}
DEFAULT_GIFTS = (
    ("gift-cup", "定制保温杯", "会员专属定制保温杯", 100, 20),
    ("gift-bag", "环保购物袋", "智购视界环保购物袋", 60, 50),
    ("gift-notebook", "品牌笔记本", "智购视界品牌笔记本", 40, 100),
)


def format_money(cents):
    return f"¥{cents / 100:.2f}"


def format_order_created_at(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return value
    localized = parsed.replace(tzinfo=timezone.utc).astimezone(CHINA_TIMEZONE)
    return localized.strftime("%Y-%m-%d %H:%M:%S")


def _hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_HASH_ITERATIONS, salt.hex(), digest.hex()
    )


def _verify_password(password, encoded):
    try:
        algorithm, iterations, salt_hex, digest_hex = str(encoded).split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (TypeError, ValueError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def _normalize_username(value):
    username = str(value or "").strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError("账号名需为3至32位字母、数字、下划线、点或短横线")
    return username


def _normalize_password(value, field="密码"):
    password = str(value or "")
    if len(password) < 6 or len(password) > 72:
        raise ValueError(f"{field}长度应为6至72位")
    return password


def _normalize_nickname(value):
    nickname = str(value or "").strip()[:40]
    if not nickname:
        raise ValueError("昵称不能为空")
    return nickname


def _normalize_phone(value):
    phone = str(value or "").strip()[:30] or None
    if phone and (len(phone) < 6 or len(phone) > 30):
        raise ValueError("手机号格式不正确")
    return phone


class Database:
    def __init__(self, path):
        self.path = str(Path(path))

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _table_exists(connection, name):
        return connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone() is not None

    @staticmethod
    def _table_columns(connection, name):
        return {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({name})").fetchall()
        }

    @staticmethod
    def _schema_version(connection):
        return connection.execute("PRAGMA user_version").fetchone()[0]

    @staticmethod
    def _create_schema_v3(connection):
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY,
                sku TEXT NOT NULL UNIQUE,
                recognition_label TEXT NOT NULL UNIQUE,
                recognition_mode TEXT NOT NULL
                    CHECK(recognition_mode IN ('vision', 'qr')),
                name TEXT NOT NULL,
                price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
                active INTEGER NOT NULL DEFAULT 1,
                stock_quantity INTEGER NOT NULL DEFAULT 100
                    CHECK(stock_quantity >= 0),
                stock_warning INTEGER NOT NULL DEFAULT 10
                    CHECK(stock_warning >= 0),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS cart_items (
                user_id INTEGER NOT NULL REFERENCES users(id),
                product_id INTEGER NOT NULL REFERENCES products(id),
                vision_quantity INTEGER NOT NULL DEFAULT 0
                    CHECK(vision_quantity >= 0),
                qr_quantity INTEGER NOT NULL DEFAULT 0
                    CHECK(qr_quantity >= 0),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, product_id),
                CHECK(vision_quantity + qr_quantity > 0)
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                order_number TEXT NOT NULL UNIQUE,
                total_cents INTEGER NOT NULL,
                item_count INTEGER NOT NULL,
                checkout_token TEXT,
                payment_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(payment_status IN ('pending', 'paid')),
                payment_method TEXT,
                paid_at TEXT,
                payment_number TEXT,
                order_status TEXT NOT NULL DEFAULT 'active'
                    CHECK(order_status IN ('active', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_checkout_token
                ON orders(checkout_token)
                WHERE checkout_token IS NOT NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_number
                ON orders(payment_number)
                WHERE payment_number IS NOT NULL;
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(id),
                product_id INTEGER NOT NULL,
                recognition_label TEXT NOT NULL,
                name TEXT NOT NULL,
                unit_price_cents INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                subtotal_cents INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS inventory_logs (
                id INTEGER PRIMARY KEY,
                product_id INTEGER NOT NULL REFERENCES products(id),
                change_quantity INTEGER NOT NULL,
                stock_after INTEGER NOT NULL CHECK(stock_after >= 0),
                reason TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'legacy',
                reference_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_inventory_logs_product
                ON inventory_logs(product_id, id DESC);
            """
        )

    @staticmethod
    def _ensure_admin_schema(connection):
        columns = Database._table_columns(connection, "products")
        additions = (
            ("stock_quantity", "INTEGER NOT NULL DEFAULT 100"),
            ("stock_warning", "INTEGER NOT NULL DEFAULT 10"),
            ("updated_at", "TEXT NOT NULL DEFAULT ''"),
        )
        for name, definition in additions:
            if name not in columns:
                connection.execute(f"ALTER TABLE products ADD COLUMN {name} {definition}")
        connection.execute(
            "UPDATE products SET updated_at = CURRENT_TIMESTAMP "
            "WHERE updated_at IS NULL OR updated_at = ''"
        )
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS inventory_logs (
                id INTEGER PRIMARY KEY,
                product_id INTEGER NOT NULL REFERENCES products(id),
                change_quantity INTEGER NOT NULL,
                stock_after INTEGER NOT NULL CHECK(stock_after >= 0),
                reason TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'legacy',
                reference_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        log_columns = Database._table_columns(connection, "inventory_logs")
        for name, definition in (
            ("source", "TEXT NOT NULL DEFAULT 'legacy'"),
            ("reference_id", "TEXT"),
        ):
            if name not in log_columns:
                connection.execute(
                    f"ALTER TABLE inventory_logs ADD COLUMN {name} {definition}"
                )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_inventory_logs_product "
            "ON inventory_logs(product_id, id DESC)"
        )

    @staticmethod
    def _ensure_user_schema(connection):
        """Add identity and membership tables without disturbing legacy data."""
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                user_code TEXT NOT NULL UNIQUE,
                nickname TEXT NOT NULL,
                username TEXT,
                password_hash TEXT,
                phone TEXT,
                avatar_url TEXT,
                membership_level TEXT NOT NULL DEFAULT 'basic',
                points INTEGER NOT NULL DEFAULT 0 CHECK(points >= 0),
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_login_at TEXT
            );
            CREATE TABLE IF NOT EXISTS user_sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_user_sessions_user
                ON user_sessions(user_id);
            CREATE TABLE IF NOT EXISTS gifts (
                id INTEGER PRIMARY KEY,
                gift_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                points_cost INTEGER NOT NULL CHECK(points_cost > 0),
                stock_quantity INTEGER NOT NULL DEFAULT 0 CHECK(stock_quantity >= 0),
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS gift_redemptions (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                gift_id INTEGER NOT NULL REFERENCES gifts(id),
                gift_name TEXT NOT NULL,
                points_cost INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_gift_redemptions_user
                ON gift_redemptions(user_id, id DESC);
            CREATE TABLE IF NOT EXISTS points_ledger (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                change_points INTEGER NOT NULL,
                balance_after INTEGER NOT NULL CHECK(balance_after >= 0),
                reason TEXT NOT NULL,
                reference_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_points_ledger_user
                ON points_ledger(user_id, id DESC);
            CREATE TABLE IF NOT EXISTS gift_inventory_logs (
                id INTEGER PRIMARY KEY,
                gift_id INTEGER NOT NULL REFERENCES gifts(id),
                change_quantity INTEGER NOT NULL,
                stock_after INTEGER NOT NULL CHECK(stock_after >= 0),
                reason TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'legacy',
                reference_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_gift_inventory_logs_gift
                ON gift_inventory_logs(gift_id, id DESC);
            """
        )
        user_columns = Database._table_columns(connection, "users")
        for name, definition in (
            ("username", "TEXT"),
            ("password_hash", "TEXT"),
        ):
            if name not in user_columns:
                connection.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")

        Database._migrate_legacy_user_constraints(connection)
        if "role" not in Database._table_columns(connection, "users"):
            connection.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','merchant','admin'))")

        order_columns = Database._table_columns(connection, "orders")
        for name, definition in (
            ("user_id", f"INTEGER NOT NULL DEFAULT {DEFAULT_USER_ID}"),
            ("points_awarded", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if name not in order_columns:
                connection.execute(f"ALTER TABLE orders ADD COLUMN {name} {definition}")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, id DESC)"
        )
        # Checkout tokens are client idempotency keys and may be reused by a
        # different user without exposing the first user's order.
        connection.execute("DROP INDEX IF EXISTS idx_orders_checkout_token")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_orders_checkout_token "
            "ON orders(checkout_token)"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_active "
            "ON users(username COLLATE NOCASE) "
            "WHERE active = 1 AND username IS NOT NULL AND username <> ''"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_phone_active "
            "ON users(phone) WHERE active = 1 AND phone IS NOT NULL AND phone <> ''"
        )
        default_password_hash = _hash_password("demo123456")
        connection.execute(
            """
            INSERT OR IGNORE INTO users(
                id, user_code, nickname, username, password_hash,
                membership_level, points
            ) VALUES (?, 'U100001', '演示用户', 'demo', ?, 'basic', 0)
            """,
            (DEFAULT_USER_ID, default_password_hash),
        )
        connection.execute(
            "UPDATE users SET username = COALESCE(NULLIF(username, ''), ?), "
            "password_hash = COALESCE(NULLIF(password_hash, ''), ?) "
            "WHERE id = ?",
            ("user_" + str(DEFAULT_USER_ID), default_password_hash, DEFAULT_USER_ID),
        )
        connection.execute(
            "UPDATE users SET username = 'demo' WHERE id = ? AND username = ?",
            (DEFAULT_USER_ID, "user_" + str(DEFAULT_USER_ID)),
        )
        Database._migrate_cart_to_user_scope(connection)
        rows = connection.execute(
            "SELECT id FROM users WHERE username IS NULL OR username = '' "
            "OR password_hash IS NULL OR password_hash = ''"
        ).fetchall()
        for row in rows:
            connection.execute(
                "UPDATE users SET username = ?, password_hash = ? WHERE id = ?",
                (f"user_{row['id']}", _hash_password(secrets.token_urlsafe(24)), row["id"]),
            )
        connection.executemany(
            """
            INSERT OR IGNORE INTO gifts(
                gift_code, name, description, points_cost, stock_quantity
            ) VALUES (?, ?, ?, ?, ?)
            """,
            DEFAULT_GIFTS,
        )

    @staticmethod
    def _migrate_legacy_user_constraints(connection):
        table_sql = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
        ).fetchone()[0] or ""
        if "PHONE TEXT UNIQUE" not in table_sql.upper():
            return

        connection.commit()
        connection.execute("PRAGMA foreign_keys = OFF")
        try:
            connection.execute(
                """
                CREATE TABLE users_replacement (
                    id INTEGER PRIMARY KEY,
                    user_code TEXT NOT NULL UNIQUE,
                    nickname TEXT NOT NULL,
                    username TEXT,
                    password_hash TEXT,
                    phone TEXT,
                    avatar_url TEXT,
                    membership_level TEXT NOT NULL DEFAULT 'basic',
                    points INTEGER NOT NULL DEFAULT 0 CHECK(points >= 0),
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    last_login_at TEXT
                )
                """
            )
            connection.execute(
                """
                INSERT INTO users_replacement(
                    id, user_code, nickname, username, password_hash, phone,
                    avatar_url, membership_level, points, active, created_at, last_login_at
                ) SELECT id, user_code, nickname, username, password_hash, phone,
                    avatar_url, membership_level, points, active, created_at, last_login_at
                FROM users
                """
            )
            connection.execute("DROP TABLE users")
            connection.execute("ALTER TABLE users_replacement RENAME TO users")
        finally:
            connection.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _migrate_cart_to_user_scope(connection):
        columns = Database._table_columns(connection, "cart_items")
        if "user_id" in columns:
            return

        connection.execute("ALTER TABLE cart_items RENAME TO cart_items_legacy")
        connection.execute(
            """
            CREATE TABLE cart_items (
                user_id INTEGER NOT NULL REFERENCES users(id),
                product_id INTEGER NOT NULL REFERENCES products(id),
                vision_quantity INTEGER NOT NULL DEFAULT 0 CHECK(vision_quantity >= 0),
                qr_quantity INTEGER NOT NULL DEFAULT 0 CHECK(qr_quantity >= 0),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, product_id),
                CHECK(vision_quantity + qr_quantity > 0)
            )
            """
        )
        if "vision_quantity" in columns:
            connection.execute(
                """
                INSERT INTO cart_items(
                    user_id, product_id, vision_quantity, qr_quantity, updated_at
                ) SELECT ?, product_id, vision_quantity, qr_quantity, updated_at
                FROM cart_items_legacy
                """,
                (DEFAULT_USER_ID,),
            )
        else:
            connection.execute(
                """
                INSERT INTO cart_items(
                    user_id, product_id, vision_quantity, qr_quantity, updated_at
                ) SELECT ?, product_id, quantity, 0, updated_at
                FROM cart_items_legacy
                """,
                (DEFAULT_USER_ID,),
            )
        connection.execute("DROP TABLE cart_items_legacy")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_cart_items_user ON cart_items(user_id, product_id)"
        )

    def _migrate_v2_to_v3(self, connection):
        columns = self._table_columns(connection, "orders")
        additions = (
            ("checkout_token", "TEXT"),
            ("payment_status", "TEXT NOT NULL DEFAULT 'paid'"),
            ("payment_method", "TEXT"),
            ("paid_at", "TEXT"),
            ("payment_number", "TEXT"),
            ("order_status", "TEXT NOT NULL DEFAULT 'active'"),
        )
        for name, definition in additions:
            if name not in columns:
                connection.execute(f"ALTER TABLE orders ADD COLUMN {name} {definition}")

        connection.execute(
            "UPDATE orders SET payment_status = 'paid' "
            "WHERE payment_status IS NULL OR payment_status = ''"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_checkout_token "
            "ON orders(checkout_token) WHERE checkout_token IS NOT NULL"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_number "
            "ON orders(payment_number) WHERE payment_number IS NOT NULL"
        )

    def _migrate_v1_to_v2(self, connection):
        old_products = connection.execute(
            """
            SELECT id, recognition_label, name, price_cents, active
            FROM products
            ORDER BY id
            """
        ).fetchall()
        old_cart = connection.execute(
            "SELECT product_id, quantity, updated_at FROM cart_items"
        ).fetchall()
        sku_by_label = {
            label: sku for sku, label, _name, _price, _mode in DEFAULT_PRODUCTS
        }

        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("BEGIN IMMEDIATE")
        try:
            connection.execute("ALTER TABLE products RENAME TO products_v1")
            connection.execute("ALTER TABLE cart_items RENAME TO cart_items_v1")
            connection.execute(
                """
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    sku TEXT NOT NULL UNIQUE,
                    recognition_label TEXT NOT NULL UNIQUE,
                    recognition_mode TEXT NOT NULL
                        CHECK(recognition_mode IN ('vision', 'qr')),
                    name TEXT NOT NULL,
                    price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
                    active INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE cart_items (
                    product_id INTEGER PRIMARY KEY REFERENCES products(id),
                    vision_quantity INTEGER NOT NULL DEFAULT 0
                        CHECK(vision_quantity >= 0),
                    qr_quantity INTEGER NOT NULL DEFAULT 0
                        CHECK(qr_quantity >= 0),
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    CHECK(vision_quantity + qr_quantity > 0)
                )
                """
            )
            for row in old_products:
                sku = sku_by_label.get(row["recognition_label"], f"8{row['id']:03d}")
                connection.execute(
                    """
                    INSERT INTO products(
                        id, sku, recognition_label, recognition_mode,
                        name, price_cents, active
                    ) VALUES (?, ?, ?, 'vision', ?, ?, ?)
                    """,
                    (
                        row["id"],
                        sku,
                        row["recognition_label"],
                        row["name"],
                        row["price_cents"],
                        row["active"],
                    ),
                )
            for row in old_cart:
                connection.execute(
                    """
                    INSERT INTO cart_items(
                        product_id, vision_quantity, qr_quantity, updated_at
                    ) VALUES (?, ?, 0, ?)
                    """,
                    (row["product_id"], row["quantity"], row["updated_at"]),
            )
            connection.execute("DROP TABLE cart_items_v1")
            connection.execute("DROP TABLE products_v1")
            self._migrate_v2_to_v3(connection)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.execute("PRAGMA foreign_keys = ON")

    def initialize(self):
        with self._connect() as connection:
            if not self._table_exists(connection, "products"):
                self._create_schema_v3(connection)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            elif (
                not {"sku", "recognition_mode"}.issubset(
                    self._table_columns(connection, "products")
                )
                or not {"vision_quantity", "qr_quantity"}.issubset(
                    self._table_columns(connection, "cart_items")
                )
            ):
                self._migrate_v1_to_v2(connection)
            elif (
                self._schema_version(connection) < 4
                or not {
                    "checkout_token",
                    "payment_status",
                    "payment_method",
                    "paid_at",
                    "payment_number",
                    "order_status",
                }.issubset(self._table_columns(connection, "orders"))
            ):
                self._migrate_v2_to_v3(connection)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

            self._ensure_admin_schema(connection)
            self._ensure_user_schema(connection)
            columns = self._table_columns(connection, "products")
            for field in PRODUCT_GUIDE_FIELDS:
                if field not in columns:
                    connection.execute(f"ALTER TABLE products ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")

            ensure_catalog_schema(connection)

            connection.executemany(
                """
                INSERT OR IGNORE INTO products(
                    sku, recognition_label, name, price_cents, recognition_mode
                ) VALUES (?, ?, ?, ?, ?)
                """,
                DEFAULT_PRODUCTS,
            )
            connection.execute(
                "UPDATE products SET name = ? WHERE recognition_label = ?",
                ("矿泉水/瓶装饮料", "bottle"),
            )
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _user_dict(row):
        if row is None:
            return None
        return {
            "id": row["id"],
            "user_code": row["user_code"],
            "username": row["username"],
            "role": row["role"],
            "role_display": {"user": "用户", "merchant": "商户", "admin": "管理员"}.get(row["role"], "用户"),
            "nickname": row["nickname"],
            "phone": row["phone"],
            "avatar_url": row["avatar_url"],
            "membership_level": row["membership_level"],
            "membership_level_display": MEMBERSHIP_LEVEL_DISPLAY.get(
                row["membership_level"], row["membership_level"]
            ),
            "points": row["points"],
            "active": bool(row["active"]),
            "status": "active" if row["active"] else "disabled",
            "created_at": format_order_created_at(row["created_at"]),
            "last_login_at": format_order_created_at(row["last_login_at"])
            if row["last_login_at"] else None,
        }

    def get_user(self, user_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE id = ? AND active = 1", (user_id,)
            ).fetchone()
            return self._user_dict(row)

    def get_user_any(self, user_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            return self._user_dict(row)

    def get_user_by_token(self, token):
        if not isinstance(token, str) or not token.strip():
            return None
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT users.*
                FROM user_sessions
                JOIN users ON users.id = user_sessions.user_id
                WHERE user_sessions.token = ? AND users.active = 1
                  AND user_sessions.created_at > datetime('now', '-7 days')
                """,
                (token.strip(),),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE user_sessions SET last_seen_at = CURRENT_TIMESTAMP WHERE token = ?",
                (token.strip(),),
            )
            return self._user_dict(row)

    def _issue_session(self, connection, user_id):
        token = f"user-{uuid4().hex}"
        connection.execute(
            "INSERT INTO user_sessions(token, user_id) VALUES (?, ?)",
            (token, user_id),
        )
        user = connection.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return {"token": token, "user": self._user_dict(user)}

    def is_valid_session_digest(self, user_id, digest):
        """Validate a device lease without retaining the login credential."""
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT user_sessions.token FROM user_sessions
                   JOIN users ON users.id = user_sessions.user_id
                   WHERE users.id = ? AND users.active = 1
                     AND user_sessions.created_at > datetime('now', '-7 days')""",
                (user_id,),
            ).fetchall()
            return any(
                hmac.compare_digest(hashlib.sha256(row["token"].encode()).hexdigest(), digest)
                for row in rows
            )

    def register_user(self, username, nickname, password, phone=None):
        username = _normalize_username(username)
        nickname = _normalize_nickname(nickname)
        password = _normalize_password(password)
        phone = _normalize_phone(phone)
        with self._connect() as connection:
            conflict = connection.execute(
                """
                SELECT username, phone FROM users
                WHERE active = 1 AND (username COLLATE NOCASE = ? OR (? IS NOT NULL AND phone = ?))
                LIMIT 1
                """,
                (username, phone, phone),
            ).fetchone()
            if conflict is not None:
                if conflict["username"] and conflict["username"].lower() == username.lower():
                    raise ValueError("账号名已被使用")
                raise ValueError("手机号已被其他用户使用")
            user_code = f"U{datetime.now().strftime('%y%m%d')}{uuid4().hex[:6].upper()}"
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO users(
                        user_code, username, password_hash, nickname, phone, last_login_at
                    ) VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (user_code, username, _hash_password(password), nickname, phone),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("账号名或手机号已被使用") from exc
            return self._issue_session(connection, cursor.lastrowid)

    def authenticate_user(self, identifier, password):
        identifier = str(identifier or "").strip()
        password = _normalize_password(password)
        if not identifier:
            raise InvalidCredentialsError("账号或密码错误")
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM users
                WHERE username COLLATE NOCASE = ? OR phone = ?
                ORDER BY active DESC, id DESC LIMIT 1
                """,
                (identifier, identifier),
            ).fetchone()
            if row is None or not _verify_password(password, row["password_hash"]):
                raise InvalidCredentialsError("账号或密码错误")
            if not row["active"]:
                raise AccountDisabledError(self._user_dict(row))
            connection.execute(
                "UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?",
                (row["id"],),
            )
            return self._issue_session(connection, row["id"])

    def login_user(self, nickname, phone=None):
        """Compatibility helper for older integrations without password fields."""
        nickname = _normalize_nickname(nickname)
        phone = _normalize_phone(phone)
        if phone:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT id FROM users WHERE phone = ? AND active = 1",
                    (phone,),
                ).fetchone()
                if row is not None:
                    connection.execute(
                        "UPDATE users SET nickname = ?, last_login_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (nickname, row["id"]),
                    )
                    return self._issue_session(connection, row["id"])
        username = phone or f"legacy_{uuid4().hex[:12]}"
        return self.register_user(username, nickname, "demo123456", phone)

    def change_password(self, user_id, old_password, new_password):
        old_password = _normalize_password(old_password, "旧密码")
        new_password = _normalize_password(new_password, "新密码")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT password_hash FROM users WHERE id = ? AND active = 1",
                (user_id,),
            ).fetchone()
            if row is None or not _verify_password(old_password, row["password_hash"]):
                raise InvalidCredentialsError("旧密码错误")
            connection.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (_hash_password(new_password), user_id),
            )
            self._revoke_user_sessions(connection, user_id)
            return self._user_dict(
                connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            )

    @staticmethod
    def _revoke_user_sessions(connection, user_id):
        connection.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))

    def revoke_user_sessions(self, user_id):
        with self._connect() as connection:
            self._revoke_user_sessions(connection, user_id)

    def deactivate_user(self, user_id):
        if int(user_id) == DEFAULT_USER_ID:
            raise ValueError("演示用户不能被移出")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                raise ValueError("用户不存在")
            if row["role"] == "admin" and row["active"] and connection.execute("SELECT count(*) FROM users WHERE role='admin' AND active=1").fetchone()[0] <= 1:
                raise ValueError("不能停用最后一位管理员")
            connection.execute(
                "UPDATE users SET active = 0 WHERE id = ?", (user_id,)
            )
            self._revoke_user_sessions(connection, user_id)
            return self._user_dict(
                connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            )

    def activate_user(self, user_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                raise ValueError("用户不存在")
            conflict = connection.execute(
                """
                SELECT id FROM users WHERE active = 1 AND id <> ?
                AND (username COLLATE NOCASE = ? OR (? IS NOT NULL AND phone = ?))
                LIMIT 1
                """,
                (user_id, row["username"], row["phone"], row["phone"]),
            ).fetchone()
            if conflict is not None:
                raise ValueError("账号名或手机号已被其他活跃用户使用")
            connection.execute("UPDATE users SET active = 1 WHERE id = ?", (user_id,))
            return self._user_dict(
                connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            )

    def update_user(self, user_id, nickname=None, phone=None, avatar_url=None):
        values = {}
        if nickname is not None:
            nickname = str(nickname).strip()[:40]
            if not nickname:
                raise ValueError("昵称不能为空")
            values["nickname"] = nickname
        if phone is not None:
            phone = _normalize_phone(phone)
            values["phone"] = phone
        if avatar_url is not None:
            values["avatar_url"] = str(avatar_url).strip()[:500]
        if not values:
            return self.get_user(user_id)
        assignments = ", ".join(f"{name} = ?" for name in values)
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    f"UPDATE users SET {assignments} WHERE id = ?",
                    (*values.values(), user_id),
                )
                if cursor.rowcount == 0:
                    raise ValueError("用户不存在")
                return self._user_dict(
                    connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("手机号已被其他用户使用") from exc

    def create_replacement_user(self, username, nickname, password, phone=None):
        return self.register_user(username, nickname, password, phone)

    def list_users(self, limit=100, query=None):
        limit = max(1, min(int(limit), 500))
        parameters = []
        condition = ""
        if query:
            condition = "WHERE username LIKE ? OR nickname LIKE ? OR user_code LIKE ? OR phone LIKE ?"
            term = f"%{str(query).strip()}%"
            parameters.extend((term, term, term, term))
        parameters.append(limit)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM users {condition} ORDER BY id DESC LIMIT ?", parameters
            ).fetchall()
            return [self._user_dict(row) for row in rows]

    def set_user_role(self, user_id, role):
        if role not in ("user", "merchant", "admin"):
            raise ValueError("角色必须为用户、商户或管理员")
        if user_id == DEFAULT_USER_ID and role != "user":
            raise ValueError("内置演示账号不能提升权限，请创建独立账号")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row: raise ValueError("用户不存在")
            if row["role"] == role: return self._user_dict(row)
            if row["role"] == "admin" and row["active"] and role != "admin" and connection.execute("SELECT count(*) FROM users WHERE role='admin' AND active=1").fetchone()[0] <= 1:
                raise ValueError("不能移除最后一位管理员的权限")
            connection.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
            self._revoke_user_sessions(connection, user_id)
            return self._user_dict(connection.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())

    def revoke_session(self, token):
        with self._connect() as connection:
            connection.execute("DELETE FROM user_sessions WHERE token=?", (token,))

    @staticmethod
    def _gift_dict(row):
        return {
            "id": row["id"],
            "gift_code": row["gift_code"],
            "name": row["name"],
            "description": row["description"],
            "points_cost": row["points_cost"],
            "stock_quantity": row["stock_quantity"],
            "active": bool(row["active"]),
            "stock_status": "已兑完" if row["stock_quantity"] <= 0 else "可兑换",
        }

    def list_gifts(self, include_inactive=False):
        with self._connect() as connection:
            query = "SELECT * FROM gifts"
            if not include_inactive:
                query += " WHERE active = 1"
            query += " ORDER BY points_cost, id"
            return [self._gift_dict(row) for row in connection.execute(query).fetchall()]

    @staticmethod
    def _validate_gift_values(gift_code, name, description, points_cost, stock_quantity=0):
        for label, value in (("礼品编码", gift_code), ("礼品名称", name), ("礼品描述", description)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{label}不能为空")
        for label, value in (("兑换积分", points_cost), ("库存", stock_quantity)):
            if isinstance(value, bool) or not isinstance(value, int) or value <= (0 if label == "兑换积分" else -1):
                raise ValueError(f"{label}必须是非负整数" if label == "库存" else f"{label}必须是正整数")
        return gift_code.strip(), name.strip(), description.strip(), points_cost, stock_quantity

    def create_gift(self, gift_code, name, description, points_cost, stock_quantity=0):
        values = self._validate_gift_values(gift_code, name, description, points_cost, stock_quantity)
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO gifts(gift_code, name, description, points_cost, stock_quantity, active)
                    VALUES (?, ?, ?, ?, ?, 1)
                    """,
                    values,
                )
                return self._gift_dict(connection.execute("SELECT * FROM gifts WHERE id = ?", (cursor.lastrowid,)).fetchone())
        except sqlite3.IntegrityError as exc:
            raise ValueError("礼品编码已经存在") from exc

    def update_gift(self, gift_id, **values):
        allowed = {"gift_code", "name", "description", "points_cost"}
        unknown = set(values) - allowed
        if unknown:
            raise ValueError("包含不支持的礼品字段")
        with self._connect() as connection:
            current = connection.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone()
            if current is None:
                raise ValueError("礼品不存在")
            merged = {
                "gift_code": values.get("gift_code", current["gift_code"]),
                "name": values.get("name", current["name"]),
                "description": values.get("description", current["description"]),
                "points_cost": values.get("points_cost", current["points_cost"]),
                "stock_quantity": current["stock_quantity"],
            }
            self._validate_gift_values(**merged)
            try:
                connection.execute(
                    "UPDATE gifts SET gift_code = ?, name = ?, description = ?, points_cost = ? WHERE id = ?",
                    (merged["gift_code"], merged["name"], merged["description"], merged["points_cost"], gift_id),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("礼品编码已经存在") from exc
            return self._gift_dict(connection.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone())

    def set_gift_active(self, gift_id, active):
        with self._connect() as connection:
            cursor = connection.execute("UPDATE gifts SET active = ? WHERE id = ?", (1 if active else 0, gift_id))
            if cursor.rowcount == 0:
                raise ValueError("礼品不存在")
            return self._gift_dict(connection.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone())

    def adjust_gift_stock(self, gift_id, change_quantity):
        if isinstance(change_quantity, bool) or not isinstance(change_quantity, int) or change_quantity == 0:
            raise ValueError("库存变动数量必须是非零整数")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT stock_quantity FROM gifts WHERE id = ?", (gift_id,)).fetchone()
            if row is None:
                raise ValueError("礼品不存在")
            stock_after = row["stock_quantity"] + change_quantity
            if stock_after < 0:
                raise ValueError("库存不足，不能减到负数")
            connection.execute("UPDATE gifts SET stock_quantity = ? WHERE id = ?", (stock_after, gift_id))
            connection.execute(
                """
                INSERT INTO gift_inventory_logs(
                    gift_id, change_quantity, stock_after, reason, source
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    gift_id, change_quantity, stock_after,
                    "手动入库" if change_quantity > 0 else "手动出库",
                    "manual_in" if change_quantity > 0 else "manual_out",
                ),
            )
            return self._gift_dict(connection.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone())

    def list_user_redemptions(self, user_id, limit=20):
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, gift_id, gift_name, points_cost, status, created_at
                FROM gift_redemptions WHERE user_id = ? ORDER BY id DESC LIMIT ?
                """,
                (user_id, max(1, min(int(limit), 100))),
            ).fetchall()
            return [
                {
                    "id": row["id"], "gift_id": row["gift_id"],
                    "gift_name": row["gift_name"], "points_cost": row["points_cost"],
                    "status": row["status"], "status_display": "待领取" if row["status"] == "pending" else row["status"],
                    "created_at": format_order_created_at(row["created_at"]),
                }
                for row in rows
            ]

    def list_points_ledger(self, user_id, limit=20):
        """Return the user's recent points changes with an explicit direction."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, change_points, balance_after, reason, reference_id, created_at
                FROM points_ledger
                WHERE user_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (user_id, max(1, min(int(limit), 100))),
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "change_points": row["change_points"],
                    "change_display": (
                        f"+{row['change_points']}" if row["change_points"] > 0
                        else str(row["change_points"])
                    ),
                    "balance_after": row["balance_after"],
                    "reason": row["reason"],
                    "reference_id": row["reference_id"],
                    "direction": "earned" if row["change_points"] > 0 else "spent",
                    "created_at": format_order_created_at(row["created_at"]),
                }
                for row in rows
            ]

    def get_member_summary(self, user_id):
        user = self.get_user(user_id)
        if user is None:
            raise ValueError("用户不存在")
        return {
            "user": user,
            "gifts": self.list_gifts(),
            "redemptions": self.list_user_redemptions(user_id),
            "points_ledger": self.list_points_ledger(user_id),
            "points_rule": "积分 = 消费金额 × 0.1，四舍五入计算，单笔最低 1 分（消费 10 元约得 1 分）",
        }

    def redeem_gift(self, user_id, gift_id):
        if isinstance(gift_id, bool) or not isinstance(gift_id, int):
            raise ValueError("礼品编号无效")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            user = connection.execute(
                "SELECT points FROM users WHERE id = ? AND active = 1", (user_id,)
            ).fetchone()
            gift = connection.execute(
                "SELECT * FROM gifts WHERE id = ? AND active = 1", (gift_id,)
            ).fetchone()
            if user is None:
                raise ValueError("用户不存在")
            if gift is None:
                raise ValueError("礼品不存在或已下架")
            if gift["stock_quantity"] <= 0:
                raise ValueError("礼品库存不足")
            if user["points"] < gift["points_cost"]:
                raise ValueError(f"积分不足，还差{gift['points_cost'] - user['points']}分")
            balance = user["points"] - gift["points_cost"]
            connection.execute("UPDATE users SET points = ? WHERE id = ?", (balance, user_id))
            connection.execute(
                "UPDATE gifts SET stock_quantity = stock_quantity - 1 WHERE id = ?",
                (gift_id,),
            )
            cursor = connection.execute(
                """
                INSERT INTO gift_redemptions(user_id, gift_id, gift_name, points_cost)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, gift_id, gift["name"], gift["points_cost"]),
            )
            connection.execute(
                """
                INSERT INTO points_ledger(user_id, change_points, balance_after, reason, reference_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, -gift["points_cost"], balance, "兑换礼品", str(cursor.lastrowid)),
            )
            connection.execute(
                """
                INSERT INTO gift_inventory_logs(
                    gift_id, change_quantity, stock_after, reason, source, reference_id
                ) VALUES (?, -1, ?, ?, 'gift_redeem', ?)
                """,
                (
                    gift_id, gift["stock_quantity"] - 1,
                    "积分兑换出库", str(cursor.lastrowid),
                ),
            )
        return self.get_member_summary(user_id)

    def list_products(self):
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT products.*,
                       EXISTS(SELECT 1 FROM product_images WHERE product_id=products.id) AS has_image,
                       (SELECT shelf_id FROM product_shelf_assignments WHERE product_id=products.id) AS shelf_id
                FROM products
                ORDER BY id
                """
            ).fetchall()
            return [self._product_dict(row) for row in rows]

    def list_admin_products(self, include_inactive=True):
        with self._connect() as connection:
            query = """
                SELECT products.*,
                       EXISTS(SELECT 1 FROM product_images WHERE product_id=products.id) AS has_image,
                       (SELECT shelf_id FROM product_shelf_assignments WHERE product_id=products.id) AS shelf_id
                FROM products
            """
            if not include_inactive:
                query += " WHERE active = 1"
            query += " ORDER BY active DESC, id"
            rows = connection.execute(query).fetchall()
            return [self._admin_product_dict(row) for row in rows]

    def create_product(
        self,
        sku,
        recognition_label,
        recognition_mode,
        name,
        price_cents,
        stock_quantity=0,
        stock_warning=10,
        **guide_values,
    ):
        shelf_id = guide_values.pop("shelf_id", None)
        guide_values = self._validate_guide_values(guide_values)
        values = self._validate_product_values(
            sku, recognition_label, recognition_mode, name,
            price_cents, stock_quantity, stock_warning,
        )
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO products(
                        sku, recognition_label, recognition_mode, name,
                        price_cents, active, stock_quantity, stock_warning,
                        updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    values,
                )
                self._write_guide_values(connection, cursor.lastrowid, guide_values)
                if shelf_id:
                    self._set_product_shelf(connection, cursor.lastrowid, shelf_id)
                if values[5] > 0:
                    connection.execute(
                        """
                        INSERT INTO inventory_logs(
                            product_id, change_quantity, stock_after, reason,
                            source, reference_id
                        ) VALUES (?, ?, ?, ?, 'initial', ?)
                        """,
                        (
                            cursor.lastrowid, values[5], values[5],
                            "新建商品初始库存", values[0],
                        ),
                    )
                return self._get_admin_product(connection, cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise ValueError("SKU 或识别标签已经存在") from exc

    def update_product(self, product_id, **values):
        shelf_id = values.pop("shelf_id", None) if "shelf_id" in values else ...
        allowed = {
            "sku", "recognition_label", "recognition_mode", "name",
            "price_cents", "stock_warning",
        }
        allowed.update(PRODUCT_GUIDE_FIELDS)
        guide_values = self._validate_guide_values({key: value for key, value in values.items() if key in PRODUCT_GUIDE_FIELDS})
        unknown = set(values) - allowed
        if unknown:
            raise ValueError("包含不支持的商品字段")
        with self._connect() as connection:
            current = connection.execute(
                "SELECT * FROM products WHERE id = ?", (product_id,)
            ).fetchone()
            if current is None:
                raise ValueError("商品不存在")
            merged = {
                "sku": values.get("sku", current["sku"]),
                "recognition_label": values.get(
                    "recognition_label", current["recognition_label"]
                ),
                "recognition_mode": values.get(
                    "recognition_mode", current["recognition_mode"]
                ),
                "name": values.get("name", current["name"]),
                "price_cents": values.get("price_cents", current["price_cents"]),
                "stock_quantity": current["stock_quantity"],
                "stock_warning": values.get("stock_warning", current["stock_warning"]),
            }
            self._validate_product_values(**merged)
            try:
                connection.execute(
                    """
                    UPDATE products SET sku = ?, recognition_label = ?,
                        recognition_mode = ?, name = ?, price_cents = ?,
                        stock_warning = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        merged["sku"], merged["recognition_label"],
                        merged["recognition_mode"], merged["name"],
                        merged["price_cents"], merged["stock_warning"], product_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("SKU 或识别标签已经存在") from exc
            self._write_guide_values(connection, product_id, guide_values)
            if shelf_id is not ...:
                self._set_product_shelf(connection, product_id, shelf_id)
            return self._get_admin_product(connection, product_id)

    @staticmethod
    def _set_product_shelf(connection, product_id, shelf_id):
        if shelf_id is None or shelf_id == "":
            connection.execute("DELETE FROM product_shelf_assignments WHERE product_id=?", (product_id,))
            connection.execute("INSERT OR IGNORE INTO product_location_holds(product_id) VALUES(?)", (product_id,))
            connection.execute("UPDATE products SET zone='', shelf='', level='' WHERE id=?", (product_id,))
            return
        if not isinstance(shelf_id, str) or not connection.execute(
            "SELECT 1 FROM store_shelves WHERE id=?", (shelf_id,)
        ).fetchone():
            raise ValueError("请选择地图中存在的货架")
        connection.execute(
            "INSERT INTO product_shelf_assignments(product_id,shelf_id) VALUES(?,?) "
            "ON CONFLICT(product_id) DO UPDATE SET shelf_id=excluded.shelf_id",
            (product_id, shelf_id),
        )
        connection.execute("DELETE FROM product_location_holds WHERE product_id=?", (product_id,))
        shelf = connection.execute("SELECT zone,name FROM store_shelves WHERE id=?", (shelf_id,)).fetchone()
        connection.execute("UPDATE products SET zone=?, shelf=? WHERE id=?", (shelf["zone"], shelf["name"], product_id))

    def list_store_shelves(self):
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT id,floor_id,zone,name,levels FROM store_shelves ORDER BY floor_id,zone,name"
            ).fetchall()]

    def save_product_image(self, product_id, image_bytes, width, height):
        with self._connect() as connection:
            if not connection.execute("SELECT 1 FROM products WHERE id=?", (product_id,)).fetchone():
                raise ValueError("商品不存在")
            connection.execute(
                "INSERT INTO product_images(product_id,mime_type,image_data,width,height,updated_at) "
                "VALUES(?,'image/webp',?,?,?,CURRENT_TIMESTAMP) "
                "ON CONFLICT(product_id) DO UPDATE SET image_data=excluded.image_data,width=excluded.width,height=excluded.height,updated_at=CURRENT_TIMESTAMP",
                (product_id, image_bytes, width, height),
            )
            return self._get_admin_product(connection, product_id)

    def get_product_image(self, product_id):
        with self._connect() as connection:
            row = connection.execute("SELECT image_data FROM product_images WHERE product_id=?", (product_id,)).fetchone()
            return row["image_data"] if row else None

    @staticmethod
    def _validate_guide_values(values):
        if set(values) - PRODUCT_GUIDE_FIELDS.keys():
            raise ValueError("包含不支持的商品字段")
        for field, value in values.items():
            if not isinstance(value, str) or len(value.strip()) > PRODUCT_GUIDE_FIELDS[field]:
                raise ValueError(f"{field} 必须是最多 {PRODUCT_GUIDE_FIELDS[field]} 字的文本")
        return {field: value.strip() for field, value in values.items()}

    @staticmethod
    def _write_guide_values(connection, product_id, values):
        if values:
            assignments = ", ".join(f"{field} = ?" for field in values)
            connection.execute(f"UPDATE products SET {assignments} WHERE id = ?", (*values.values(), product_id))

    @staticmethod
    def _guide_product_dict(row):
        values = {field: row[field] if field in row.keys() else "" for field in PRODUCT_GUIDE_FIELDS}
        values["location_display"] = " · ".join(values[field] for field in ("zone", "shelf", "level") if values[field]) or "位置待商家补充"
        return values

    def set_product_active(self, product_id, active):
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE products SET active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (1 if active else 0, product_id),
            )
            if cursor.rowcount == 0:
                raise ValueError("商品不存在")
            return self._get_admin_product(connection, product_id)

    def list_inventory_logs(self, limit=100, product_id=None, source=None):
        limit = max(1, min(int(limit), 500))
        if product_id is not None:
            if isinstance(product_id, bool) or not isinstance(product_id, int):
                raise ValueError("商品编号必须是整数")
        if source is not None and source not in INVENTORY_SOURCE_DISPLAY:
            raise ValueError("库存变动类型无效")

        with self._connect() as connection:
            conditions = []
            parameters = []
            if product_id is not None:
                conditions.append("logs.product_id = ?")
                parameters.append(product_id)
            if source is not None:
                conditions.append("logs.source = ?")
                parameters.append(source)
            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            rows = connection.execute(
                f"""
                SELECT logs.id, logs.product_id, products.name,
                       logs.change_quantity, logs.stock_after,
                       logs.reason, logs.source, logs.reference_id,
                       logs.created_at
                FROM inventory_logs AS logs
                JOIN products ON products.id = logs.product_id
                {where_clause}
                ORDER BY logs.id DESC LIMIT ?
                """, (*parameters, limit)
            ).fetchall()
            return [
                {
                    "id": row["id"], "product_id": row["product_id"],
                    "name": row["name"], "change_quantity": row["change_quantity"],
                    "stock_after": row["stock_after"], "reason": row["reason"],
                    "source": row["source"],
                    "source_display": INVENTORY_SOURCE_DISPLAY.get(
                        row["source"], "其他变动"
                    ),
                    "reference_id": row["reference_id"],
                    "created_at": format_order_created_at(row["created_at"]),
                }
                for row in rows
            ]

    def list_gift_inventory_logs(self, limit=100, gift_id=None, source=None):
        limit = max(1, min(int(limit), 500))
        if gift_id is not None and (isinstance(gift_id, bool) or not isinstance(gift_id, int)):
            raise ValueError("礼品编号必须是整数")
        if source is not None and source not in {"manual_in", "manual_out", "gift_redeem", "legacy"}:
            raise ValueError("库存变动类型无效")
        with self._connect() as connection:
            conditions = []
            parameters = []
            if gift_id is not None:
                conditions.append("logs.gift_id = ?")
                parameters.append(gift_id)
            if source is not None:
                conditions.append("logs.source = ?")
                parameters.append(source)
            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            rows = connection.execute(
                f"""
                SELECT logs.id, logs.gift_id, gifts.name,
                       logs.change_quantity, logs.stock_after,
                       logs.reason, logs.source, logs.reference_id,
                       logs.created_at
                FROM gift_inventory_logs AS logs
                JOIN gifts ON gifts.id = logs.gift_id
                {where_clause}
                ORDER BY logs.id DESC LIMIT ?
                """,
                (*parameters, limit),
            ).fetchall()
            return [
                {
                    "id": row["id"], "item_type": "gift", "gift_id": row["gift_id"],
                    "name": row["name"], "change_quantity": row["change_quantity"],
                    "stock_after": row["stock_after"], "reason": row["reason"],
                    "source": row["source"],
                    "source_display": INVENTORY_SOURCE_DISPLAY.get(row["source"], "其他变动"),
                    "reference_id": row["reference_id"],
                    "created_at": format_order_created_at(row["created_at"]),
                }
                for row in rows
            ]

    def list_all_inventory_logs(self, limit=100, product_id=None, source=None):
        if source == "gift_redeem":
            return self.list_gift_inventory_logs(limit, source=source)
        product_logs = self.list_inventory_logs(limit, product_id, source)
        gift_logs = [] if product_id is not None else self.list_gift_inventory_logs(limit, source=source)
        return sorted(product_logs + gift_logs, key=lambda row: (row.get("created_at", ""), row["id"]), reverse=True)[:max(1, min(int(limit), 500))]

    def adjust_stock(self, product_id, change_quantity, reason="手动调整"):
        if isinstance(change_quantity, bool) or not isinstance(change_quantity, int):
            raise ValueError("库存变动数量必须是整数")
        if change_quantity == 0:
            raise ValueError("库存变动数量不能为零")
        reason = str(reason or "手动调整").strip()[:80] or "手动调整"
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT stock_quantity FROM products WHERE id = ?", (product_id,)
            ).fetchone()
            if row is None:
                raise ValueError("商品不存在")
            stock_after = row["stock_quantity"] + change_quantity
            if stock_after < 0:
                raise ValueError("库存不足，不能减到负数")
            connection.execute(
                "UPDATE products SET stock_quantity = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (stock_after, product_id),
            )
            connection.execute(
                """INSERT INTO inventory_logs(
                    product_id, change_quantity, stock_after, reason,
                    source
                ) VALUES (?, ?, ?, ?, ?)""",
                (
                    product_id, change_quantity, stock_after, reason,
                    "manual_in" if change_quantity > 0 else "manual_out",
                ),
            )
            return self._get_admin_product(connection, product_id)

    def get_admin_overview(self):
        with self._connect() as connection:
            today = "date('now', '+8 hours')"
            summary = connection.execute(
                f"""
                SELECT COUNT(*) AS order_count,
                       COALESCE(SUM(total_cents), 0) AS sales_cents,
                       COALESCE(SUM(item_count), 0) AS item_count
                FROM orders
                WHERE payment_status = 'paid'
                  AND date(COALESCE(paid_at, created_at), '+8 hours') = {today}
                """
            ).fetchone()
            low_stock_count = connection.execute(
                """
                SELECT COUNT(*) FROM products
                WHERE active = 1 AND stock_quantity <= stock_warning
                """
            ).fetchone()[0]
            low_stock = connection.execute(
                """
                SELECT id, name, stock_quantity, stock_warning
                FROM products WHERE active = 1 AND stock_quantity <= stock_warning
                ORDER BY stock_quantity, id LIMIT 10
            """
            ).fetchall()
            active_member_count = connection.execute(
                "SELECT COUNT(*) FROM users WHERE active = 1"
            ).fetchone()[0]
            points_issued_today = connection.execute(
                f"""
                SELECT COALESCE(SUM(change_points), 0)
                FROM points_ledger
                WHERE change_points > 0
                  AND reason = '购物奖励'
                  AND date(created_at, '+8 hours') = {today}
                """
            ).fetchone()[0]
            ranking = connection.execute(
                f"""
                SELECT order_items.product_id, order_items.name,
                       SUM(order_items.quantity) AS quantity,
                       SUM(order_items.subtotal_cents) AS sales_cents
                FROM order_items JOIN orders ON orders.id = order_items.order_id
                WHERE orders.payment_status = 'paid'
                  AND date(COALESCE(orders.paid_at, orders.created_at), '+8 hours') = {today}
                GROUP BY order_items.product_id, order_items.name
                ORDER BY quantity DESC, sales_cents DESC LIMIT 10
                """
            ).fetchall()
            return {
                "date": datetime.now(CHINA_TIMEZONE).strftime("%Y-%m-%d"),
                "sales_cents": summary["sales_cents"],
                "sales_display": format_money(summary["sales_cents"]),
                "order_count": summary["order_count"],
                "item_count": summary["item_count"],
                "product_count": connection.execute(
                    "SELECT COUNT(*) FROM products WHERE active = 1"
                ).fetchone()[0],
                "active_member_count": active_member_count,
                "points_issued_today": points_issued_today,
                "low_stock_count": low_stock_count,
                "low_stock": [dict(row) for row in low_stock],
                "top_products": [
                    {
                        "product_id": row["product_id"], "name": row["name"],
                        "quantity": row["quantity"],
                        "sales_cents": row["sales_cents"],
                        "sales_display": format_money(row["sales_cents"]),
                    }
                    for row in ranking
                ],
            }

    def list_admin_orders(self, limit=100, status=None):
        return self.list_order_page(page_size=limit, status=status, user_id=None)["orders"]

    def get_sales_analytics(self, days=7):
        days = max(1, min(int(days), 90))
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT date(COALESCE(paid_at, created_at), '+8 hours') AS sale_date,
                       COUNT(*) AS order_count,
                       COALESCE(SUM(total_cents), 0) AS sales_cents,
                       COALESCE(SUM(item_count), 0) AS item_count
                FROM orders
                WHERE payment_status = 'paid'
                  AND date(COALESCE(paid_at, created_at), '+8 hours')
                      >= date('now', '+8 hours', ?)
                GROUP BY sale_date
                ORDER BY sale_date
                """,
                (f"-{days - 1} days",),
            ).fetchall()
            values_by_date = {row["sale_date"]: row for row in rows}
            today = datetime.now(CHINA_TIMEZONE).date()
            result = []
            for offset in range(days - 1, -1, -1):
                sale_date = (today - timedelta(days=offset)).isoformat()
                row = values_by_date.get(sale_date)
                sales_cents = row["sales_cents"] if row else 0
                result.append({
                    "date": sale_date,
                    "order_count": row["order_count"] if row else 0,
                    "sales_cents": sales_cents,
                    "sales_display": format_money(sales_cents),
                    "item_count": row["item_count"] if row else 0,
                })
            return result

    def get_product_ranking(self, limit=10, days=None):
        limit = max(1, min(int(limit), 100))
        parameters = []
        period_condition = ""
        if days is not None:
            days = max(1, min(int(days), 90))
            period_condition = """
                AND date(COALESCE(orders.paid_at, orders.created_at), '+8 hours')
                    >= date('now', '+8 hours', ?)
            """
            parameters.append(f"-{days - 1} days")
        parameters.append(limit)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT order_items.product_id, order_items.name,
                       SUM(order_items.quantity) AS quantity,
                       SUM(order_items.subtotal_cents) AS sales_cents
                FROM order_items
                JOIN orders ON orders.id = order_items.order_id
                WHERE orders.payment_status = 'paid'
                  {period_condition}
                GROUP BY order_items.product_id, order_items.name
                ORDER BY quantity DESC, sales_cents DESC, order_items.product_id
                LIMIT ?
                """,
                parameters,
            ).fetchall()
            return [
                {
                    "product_id": row["product_id"],
                    "name": row["name"],
                    "quantity": row["quantity"],
                    "sales_cents": row["sales_cents"],
                    "sales_display": format_money(row["sales_cents"]),
                }
                for row in rows
            ]

    def get_sales_time_distribution(self, days=7):
        """Return paid-order sales grouped into fixed local-time bands."""
        days = max(1, min(int(days), 90))
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT CAST(strftime('%H', COALESCE(paid_at, created_at), '+8 hours') AS INTEGER) AS sale_hour,
                       COUNT(*) AS order_count,
                       COALESCE(SUM(total_cents), 0) AS sales_cents,
                       COALESCE(SUM(item_count), 0) AS item_count
                FROM orders
                WHERE payment_status = 'paid'
                  AND date(COALESCE(paid_at, created_at), '+8 hours')
                      >= date('now', '+8 hours', ?)
                GROUP BY sale_hour
                ORDER BY sale_hour
                """,
                (f"-{days - 1} days",),
            ).fetchall()

        by_hour = {int(row["sale_hour"]): row for row in rows}
        result = []
        for start_hour, end_hour, label in SALES_TIME_BANDS:
            values = [by_hour[hour] for hour in range(start_hour, end_hour) if hour in by_hour]
            sales_cents = sum(row["sales_cents"] for row in values)
            result.append({
                "label": label,
                "start_hour": start_hour,
                "end_hour": end_hour,
                "order_count": sum(row["order_count"] for row in values),
                "sales_cents": sales_cents,
                "sales_display": format_money(sales_cents),
                "item_count": sum(row["item_count"] for row in values),
            })
        return result

    def get_product_by_label(self, label):
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, sku, recognition_label, recognition_mode,
                       name, price_cents, active
                FROM products
                WHERE recognition_label = ?
                """,
                (label,),
            ).fetchone()
            return self._product_dict(row) if row else None

    def get_product_by_sku(self, sku):
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, sku, recognition_label, recognition_mode,
                       name, price_cents, active
                FROM products
                WHERE sku = ?
                """,
                (str(sku),),
            ).fetchone()
            return self._product_dict(row) if row else None

    def sync_cart_snapshot(self, items, user_id=DEFAULT_USER_ID):
        with self._connect() as connection:
            products = connection.execute(
                """
                SELECT id, recognition_label, name, price_cents
                FROM products
                WHERE active = 1 AND recognition_mode = 'vision'
                ORDER BY id
                """
            ).fetchall()
            product_by_label = {row["recognition_label"]: row for row in products}

            unknown_labels = []
            snapshot = {}
            for label, quantity in items.items():
                if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 0:
                    raise ValueError("quantity must be a non-negative integer")
                if label in product_by_label:
                    snapshot[label] = quantity
                else:
                    unknown_labels.append(label)

            unknown_labels = sorted(set(unknown_labels))
            visible_product_ids = []
            for label, quantity in snapshot.items():
                if quantity <= 0:
                    continue
                product = product_by_label[label]
                visible_product_ids.append(product["id"])
                connection.execute(
                    """
                    INSERT INTO cart_items(
                        user_id, product_id, vision_quantity, qr_quantity, updated_at
                    ) VALUES (?, ?, ?, 0, CURRENT_TIMESTAMP)
                    ON CONFLICT(user_id, product_id) DO UPDATE SET
                        vision_quantity = excluded.vision_quantity,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (user_id, product["id"], quantity),
                )

            if visible_product_ids:
                placeholders = ",".join("?" for _ in visible_product_ids)
                excluded = f"product_id NOT IN ({placeholders})"
                connection.execute(
                    f"""
                    DELETE FROM cart_items
                    WHERE user_id = ? AND vision_quantity > 0 AND qr_quantity = 0 AND {excluded}
                    """,
                    [user_id, *visible_product_ids],
                )
                connection.execute(
                    f"""
                    UPDATE cart_items
                    SET vision_quantity = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ? AND vision_quantity > 0 AND qr_quantity > 0 AND {excluded}
                    """,
                    [user_id, *visible_product_ids],
                )
            else:
                connection.execute(
                    "DELETE FROM cart_items WHERE user_id = ? AND vision_quantity > 0 AND qr_quantity = 0",
                    (user_id,),
                )
                connection.execute(
                    """
                    UPDATE cart_items
                    SET vision_quantity = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ? AND vision_quantity > 0 AND qr_quantity > 0
                    """,
                    (user_id,),
                )

            return {"cart": self._get_cart(connection, user_id), "unknown_labels": unknown_labels}

    def add_catalog_item(self, product_id, quantity=1, user_id=DEFAULT_USER_ID):
        """Add the selected SKU by identity, independent of legacy recognition fields."""
        self._validate_positive_quantity(quantity)
        with self._connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            product=connection.execute('SELECT id,stock_quantity FROM products WHERE id=? AND active=1',(product_id,)).fetchone()
            if product is None:raise ValueError('商品不存在或已下架')
            row=connection.execute('SELECT vision_quantity+qr_quantity FROM cart_items WHERE user_id=? AND product_id=?',(user_id,product_id)).fetchone()
            if (row[0] if row else 0)+quantity>product['stock_quantity']:raise ValueError('商品库存不足')
            connection.execute('''INSERT INTO cart_items(user_id,product_id,vision_quantity,qr_quantity,updated_at)
                VALUES(?,?,?,0,CURRENT_TIMESTAMP) ON CONFLICT(user_id,product_id) DO UPDATE SET
                vision_quantity=cart_items.vision_quantity+excluded.vision_quantity,updated_at=CURRENT_TIMESTAMP''',(user_id,product_id,quantity))
            return {'cart':self._get_cart(connection,user_id),'product':self._get_product(connection,product_id)}

    def add_vision_item(self, label, quantity=1, user_id=DEFAULT_USER_ID, connection=None):
        self._validate_positive_quantity(quantity)
        if not isinstance(label, str) or not label:
            raise ValueError("vision product label must be a non-empty string")

        from contextlib import nullcontext
        with (nullcontext(connection) if connection is not None else self._connect()) as connection:
            product = connection.execute(
                """
                SELECT id
                FROM products
                WHERE recognition_label = ?
                  AND active = 1
                  AND recognition_mode = 'vision'
                """,
                (label,),
            ).fetchone()
            if product is None:
                raise ValueError(f"unknown vision product: {label}")

            connection.execute(
                """
                    INSERT INTO cart_items(
                        user_id, product_id, vision_quantity, qr_quantity, updated_at
                    ) VALUES (?, ?, ?, 0, CURRENT_TIMESTAMP)
                    ON CONFLICT(user_id, product_id) DO UPDATE SET
                        vision_quantity = cart_items.vision_quantity + excluded.vision_quantity,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                (user_id, product["id"], quantity),
            )
            return {
                "cart": self._get_cart(connection, user_id),
                "product": self._get_product(connection, product["id"]),
            }

    def decrement_vision_item(self, product_id, quantity=1, user_id=DEFAULT_USER_ID):
        self._validate_positive_quantity(quantity)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT vision_quantity FROM cart_items WHERE user_id = ? AND product_id = ?",
                (user_id, product_id),
            ).fetchone()
            if row is None or row["vision_quantity"] <= 0:
                raise ValueError("visual cart item not found")

            # Older databases enforce a positive total on every UPDATE.
            # Delete the final unit first instead of temporarily writing zero.
            connection.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND product_id = ? "
                "AND qr_quantity = 0 AND vision_quantity <= ?",
                (user_id, product_id, quantity),
            )
            connection.execute(
                """
                UPDATE cart_items
                SET vision_quantity = MAX(0, vision_quantity - ?),
                    updated_at = CURRENT_TIMESTAMP
                WHERE product_id = ?
                  AND user_id = ?
                """,
                (quantity, product_id, user_id),
            )
            connection.execute(
                """
                DELETE FROM cart_items
                WHERE user_id = ? AND product_id = ? AND vision_quantity + qr_quantity = 0
                """,
                (user_id, product_id),
            )
            return self._get_cart(connection, user_id)

    def decrement_cart_item(self, product_id, quantity=1, user_id=DEFAULT_USER_ID):
        self._validate_positive_quantity(quantity)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT vision_quantity, qr_quantity FROM cart_items WHERE user_id=? AND product_id=?",
                (user_id, product_id),
            ).fetchone()
            if row is None:
                raise ValueError("cart item not found")
            # Consume visual units first, then QR units, in the same transaction.
            vision = max(0, row["vision_quantity"] - quantity)
            qr = max(0, row["qr_quantity"] - max(0, quantity - row["vision_quantity"]))
            if vision + qr == 0:
                connection.execute("DELETE FROM cart_items WHERE user_id=? AND product_id=?", (user_id, product_id))
            else:
                connection.execute(
                    "UPDATE cart_items SET vision_quantity=?, qr_quantity=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND product_id=?",
                    (vision, qr, user_id, product_id),
                )
            return self._get_cart(connection, user_id)

    def remove_cart_item(self, product_id, user_id=DEFAULT_USER_ID):
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND product_id = ?",
                (user_id, product_id),
            )
            if cursor.rowcount == 0:
                raise ValueError("cart item not found")
            return self._get_cart(connection, user_id)

    def add_qr_item(self, sku, quantity=1, user_id=DEFAULT_USER_ID):
        self._validate_positive_quantity(quantity)
        with self._connect() as connection:
            product = connection.execute(
                """
                SELECT id
                FROM products
                WHERE sku = ? AND active = 1 AND recognition_mode = 'qr'
                """,
                (str(sku),),
            ).fetchone()
            if product is None:
                raise ValueError("二维码商品不存在或未启用")
            connection.execute(
                """
                INSERT INTO cart_items(
                    user_id, product_id, vision_quantity, qr_quantity, updated_at
                ) VALUES (?, ?, 0, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id, product_id) DO UPDATE SET
                    qr_quantity = cart_items.qr_quantity + excluded.qr_quantity,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, product["id"], quantity),
            )
            return {
                "cart": self._get_cart(connection, user_id),
                "product": self._get_product(connection, product["id"]),
            }

    def remove_qr_item(self, product_id, quantity=1, user_id=DEFAULT_USER_ID):
        self._validate_positive_quantity(quantity)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT qr_quantity FROM cart_items WHERE user_id = ? AND product_id = ?",
                (user_id, product_id),
            ).fetchone()
            if row is None or row["qr_quantity"] <= 0:
                raise ValueError("该商品由视觉识别，请将商品移出摄像头范围")
            connection.execute(
                "DELETE FROM cart_items WHERE user_id=? AND product_id=? AND vision_quantity=0 AND qr_quantity<=?",
                (user_id, product_id, quantity),
            )
            connection.execute(
                """
                UPDATE cart_items
                SET qr_quantity = MAX(0, qr_quantity - ?),
                    updated_at = CURRENT_TIMESTAMP
                WHERE product_id = ?
                  AND user_id = ?
                """,
                (quantity, product_id, user_id),
            )
            connection.execute(
                """
                DELETE FROM cart_items
                WHERE user_id = ? AND product_id = ? AND vision_quantity + qr_quantity = 0
                """,
                (user_id, product_id),
            )
            return self._get_cart(connection, user_id)

    @staticmethod
    def _validate_positive_quantity(quantity):
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")

    def get_cart(self, user_id=DEFAULT_USER_ID):
        with self._connect() as connection:
            return self._get_cart(connection, user_id)

    def clear_cart(self, user_id=DEFAULT_USER_ID):
        with self._connect() as connection:
            connection.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))

    def checkout(self, checkout_token=None, user_id=DEFAULT_USER_ID, connection=None):
        if checkout_token is not None and not isinstance(checkout_token, str):
            raise ValueError("checkout token must be a string")
        checkout_token = checkout_token.strip() if checkout_token else None

        from contextlib import nullcontext
        external_transaction = connection is not None
        with (nullcontext(connection) if external_transaction else self._connect()) as connection:
            if not external_transaction and connection.execute("SELECT 1 FROM sqlite_master WHERE name='shopping_tasks'").fetchone():
                if connection.execute("SELECT 1 FROM shopping_tasks WHERE user_id=? AND status IN ('active','awaiting_payment')", (user_id,)).fetchone():
                    raise ValueError("RECONCILE_REQUIRED: 请通过任务核对后结算")
            if checkout_token:
                existing = connection.execute(
                    "SELECT id FROM orders WHERE checkout_token = ? AND user_id = ?",
                    (checkout_token, user_id),
                ).fetchone()
                if existing is not None:
                    return self._get_order(connection, existing["id"])

            cart = self._get_cart(connection, user_id)
            if not cart["items"]:
                raise ValueError("购物车为空，无法下单")

            order_number = datetime.now().strftime("SC-%Y%m%d-%H%M%S-%f")
            try:
                connection.execute(
                    """
                    INSERT INTO orders(
                        order_number,
                        total_cents,
                        item_count,
                        user_id,
                        checkout_token,
                        payment_status,
                        order_status,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, 'pending', 'active', CURRENT_TIMESTAMP)
                    """,
                    (
                        order_number,
                        cart["total_cents"],
                        cart["item_count"],
                        user_id,
                        checkout_token,
                    ),
                )
            except sqlite3.IntegrityError:
                if checkout_token:
                    existing = connection.execute(
                        "SELECT id FROM orders WHERE checkout_token = ? AND user_id = ?",
                        (checkout_token, user_id),
                    ).fetchone()
                    if existing is not None:
                        return self._get_order(connection, existing["id"])
                raise

            order_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
            for item in cart["items"]:
                connection.execute(
                    """
                    INSERT INTO order_items(
                        order_id,
                        product_id,
                        recognition_label,
                        name,
                        unit_price_cents,
                        quantity,
                        subtotal_cents
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        item["product_id"],
                        item["recognition_label"],
                        item["name"],
                        item["unit_price_cents"],
                        item["quantity"],
                        item["subtotal_cents"],
                    ),
                )
            connection.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            return self._get_order(connection, order_id)

    def pay_order(self, order_number, payment_method, user_id=None):
        if payment_method not in PAYMENT_METHODS:
            raise ValueError("invalid payment method")

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT id, user_id, total_cents, points_awarded,
                       payment_status, order_status
                FROM orders WHERE order_number = ?
                """,
                (order_number,),
            ).fetchone()
            if row is None:
                return None
            if user_id is not None and row["user_id"] != user_id:
                return None

            if row["order_status"] == "cancelled":
                raise ValueError("订单已取消，不能继续支付")

            if row["payment_status"] == "pending":
                order_items = connection.execute(
                    """
                    SELECT product_id, name, quantity
                    FROM order_items
                    WHERE order_id = ?
                    ORDER BY id
                    """,
                    (row["id"],),
                ).fetchall()
                products = {}
                for item in order_items:
                    product = connection.execute(
                        "SELECT stock_quantity FROM products WHERE id = ?",
                        (item["product_id"],),
                    ).fetchone()
                    if product is None or product["stock_quantity"] < item["quantity"]:
                        available = 0 if product is None else product["stock_quantity"]
                        raise ValueError(
                            f"库存不足：{item['name']}，可用{available}件，需要{item['quantity']}件"
                        )
                    products[item["product_id"]] = (
                        product["stock_quantity"], item["quantity"], item["name"]
                    )

                for product_id, (stock_before, quantity, name) in products.items():
                    stock_after = stock_before - quantity
                    connection.execute(
                        """
                        UPDATE products
                        SET stock_quantity = ?, updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (stock_after, product_id),
                    )
                    connection.execute(
                        """
                        INSERT INTO inventory_logs(
                            product_id, change_quantity, stock_after, reason,
                            source, reference_id
                        ) VALUES (?, ?, ?, ?, 'sale', ?)
                        """,
                        (
                            product_id, -quantity, stock_after,
                            "销售出库", order_number,
                        ),
                    )
                payment_number = (
                    f"PAY-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-"
                    f"{uuid4().hex[:8].upper()}"
                )
                connection.execute(
                    """
                    UPDATE orders
                    SET payment_status = 'paid',
                        payment_method = ?,
                        paid_at = CURRENT_TIMESTAMP,
                        payment_number = ?
                    WHERE id = ?
                    """,
                    (payment_method, payment_number, row["id"]),
                )
                # Points are stored as whole numbers: 10% of the paid amount,
                # rounded to the nearest point with a one-point minimum.
                points_awarded = max(1, (row["total_cents"] + 500) // 1000)
                member = connection.execute(
                    "SELECT points FROM users WHERE id = ? AND active = 1",
                    (row["user_id"],),
                ).fetchone()
                if member is not None and row["points_awarded"] == 0:
                    balance = member["points"] + points_awarded
                    connection.execute(
                        "UPDATE users SET points = ? WHERE id = ?",
                        (balance, row["user_id"]),
                    )
                    connection.execute(
                        "UPDATE orders SET points_awarded = ? WHERE id = ?",
                        (points_awarded, row["id"]),
                    )
                    connection.execute(
                        """
                        INSERT INTO points_ledger(
                            user_id, change_points, balance_after, reason, reference_id
                        ) VALUES (?, ?, ?, '购物奖励', ?)
                        """,
                        (row["user_id"], points_awarded, balance, order_number),
                    )
            return self._get_order(connection, row["id"])

    def cancel_order(self, order_number, user_id=None):
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id, user_id, payment_status, order_status FROM orders WHERE order_number = ?",
                (order_number,),
            ).fetchone()
            if row is None:
                return None
            if user_id is not None and row["user_id"] != user_id:
                return None
            if row["payment_status"] == "paid":
                raise ValueError("订单已支付，不能取消")
            if row["order_status"] == "active":
                connection.execute(
                    "UPDATE orders SET order_status = 'cancelled' WHERE id = ?",
                    (row["id"],),
                )
            return self._get_order(connection, row["id"])

    @staticmethod
    def _validate_product_values(
        sku,
        recognition_label,
        recognition_mode,
        name,
        price_cents,
        stock_quantity,
        stock_warning,
    ):
        fields = {
            "SKU": sku,
            "识别标签": recognition_label,
            "商品名称": name,
        }
        for label, value in fields.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{label}不能为空")
        if recognition_mode not in {"vision", "qr"}:
            raise ValueError("识别模式必须是 vision 或 qr")
        for label, value in (
            ("售价", price_cents),
            ("库存", stock_quantity),
            ("库存预警", stock_warning),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{label}必须是非负整数")
        return (
            sku.strip(), recognition_label.strip(), recognition_mode,
            name.strip(), price_cents, stock_quantity, stock_warning,
        )

    @staticmethod
    def _admin_product_dict(row):
        return {
            **Database._guide_product_dict(row),
            "id": row["id"],
            "image_url": f"/api/products/{row['id']}/image" if row["has_image"] else None,
            "shelf_id": row["shelf_id"],
            "sku": row["sku"],
            "recognition_label": row["recognition_label"],
            "recognition_mode": row["recognition_mode"],
            "name": row["name"],
            "price_cents": row["price_cents"],
            "price_display": format_money(row["price_cents"]),
            "active": bool(row["active"]),
            "stock_quantity": row["stock_quantity"],
            "stock_warning": row["stock_warning"],
            "stock_status": "low" if row["stock_quantity"] <= row["stock_warning"] else "normal",
            "updated_at": format_order_created_at(row["updated_at"]),
        }

    @staticmethod
    def _get_admin_product(connection, product_id):
        row = connection.execute(
            """
            SELECT products.*,
                   EXISTS(SELECT 1 FROM product_images WHERE product_id=products.id) AS has_image,
                   (SELECT shelf_id FROM product_shelf_assignments WHERE product_id=products.id) AS shelf_id
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()
        if row is None:
            raise ValueError("商品不存在")
        return Database._admin_product_dict(row)

    def list_orders(self, limit=10, user_id=DEFAULT_USER_ID):
        where_clause = "" if user_id is None else "WHERE user_id = ?"
        parameters = (limit,) if user_id is None else (user_id, limit)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT
                    id,
                    order_number,
                    total_cents,
                    item_count,
                    user_id,
                    points_awarded,
                    checkout_token,
                    payment_status,
                    payment_method,
                    paid_at,
                    payment_number,
                    order_status,
                    created_at
                FROM orders
                {where_clause}
                ORDER BY id DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()
            return [self._get_order(connection, row["id"], row) for row in rows]

    def list_order_page(self, page=1, page_size=10, status=None, search="", user_id=DEFAULT_USER_ID):
        clauses, parameters = [], []
        if user_id is not None:
            clauses.append("user_id = ?")
            parameters.append(user_id)
        if status == "pending":
            clauses.append("payment_status = 'pending' AND order_status != 'cancelled'")
        elif status == "paid":
            clauses.append("payment_status = 'paid'")
        elif status == "cancelled":
            clauses.append("order_status = 'cancelled'")
        if search:
            clauses.append("order_number LIKE ? ESCAPE '\\'")
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            parameters.append(f"%{escaped}%")
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        offset = (page - 1) * page_size
        with self._connect() as connection:
            # Count and rows reflect one snapshot even during concurrent payment.
            connection.execute("BEGIN")
            total = connection.execute(f"SELECT COUNT(*) FROM orders {where}", parameters).fetchone()[0]
            rows = connection.execute(
                f"SELECT * FROM orders {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*parameters, page_size, offset],
            ).fetchall()
            orders = [self._get_order(connection, row["id"], row) for row in rows]
        return {"orders": orders, "total": total, "page": page, "page_size": page_size,
                "has_more": offset + len(orders) < total}

    def get_order(self, order_number, user_id=None):
        where_clause = "" if user_id is None else "AND user_id = ?"
        parameters = (order_number,) if user_id is None else (order_number, user_id)
        with self._connect() as connection:
            row = connection.execute(
                f"""
                SELECT
                    id,
                    order_number,
                    total_cents,
                    item_count,
                    user_id,
                    points_awarded,
                    checkout_token,
                    payment_status,
                    payment_method,
                    paid_at,
                    payment_number,
                    order_status,
                    created_at
                FROM orders
                WHERE order_number = ? {where_clause}
                """,
                parameters,
            ).fetchone()
            return self._get_order(connection, row["id"], row) if row else None

    def get_order_by_checkout_token(self, checkout_token, user_id=None):
        if not isinstance(checkout_token, str) or not checkout_token.strip():
            return None

        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    id,
                    order_number,
                    total_cents,
                    item_count,
                    user_id,
                    points_awarded,
                    checkout_token,
                    payment_status,
                    payment_method,
                    paid_at,
                    payment_number,
                    order_status,
                    created_at
                FROM orders
                WHERE checkout_token = ?
                  AND (? IS NULL OR user_id = ?)
                """,
                (checkout_token.strip(), user_id, user_id),
            ).fetchone()
            return self._get_order(connection, row["id"], row) if row else None

    def _product_dict(self, row):
        return {
            **(self._guide_product_dict(row) if "purpose_tags" in row.keys() else {}),
            "id": row["id"],
            **({"image_url": f"/api/products/{row['id']}/image" if row["has_image"] else None} if "has_image" in row.keys() else {}),
            **({"shelf_id": row["shelf_id"]} if "shelf_id" in row.keys() else {}),
            "sku": row["sku"],
            "recognition_label": row["recognition_label"],
            "recognition_mode": row["recognition_mode"],
            "name": row["name"],
            "price_cents": row["price_cents"],
            "price_display": format_money(row["price_cents"]),
            "active": bool(row["active"]),
        }

    def _cart_item_dict(self, row):
        subtotal_cents = row["price_cents"] * row["quantity"]
        return {
            "product_id": row["product_id"],
            "image_url": f"/api/products/{row['product_id']}/image" if row["has_image"] else None,
            "sku": row["sku"],
            "recognition_label": row["recognition_label"],
            "recognition_mode": row["recognition_mode"],
            "name": row["name"],
            "unit_price_cents": row["price_cents"],
            "unit_price_display": format_money(row["price_cents"]),
            "quantity": row["quantity"],
            "vision_quantity": row["vision_quantity"],
            "qr_quantity": row["qr_quantity"],
            "subtotal_cents": subtotal_cents,
            "subtotal_display": format_money(subtotal_cents),
        }

    def _get_cart(self, connection, user_id=DEFAULT_USER_ID):
        rows = connection.execute(
            """
            SELECT
                cart_items.product_id,
                products.sku,
                products.recognition_label,
                products.recognition_mode,
                products.name,
                products.price_cents,
                EXISTS(SELECT 1 FROM product_images WHERE product_id=products.id) AS has_image,
                cart_items.vision_quantity,
                cart_items.qr_quantity,
                cart_items.vision_quantity + cart_items.qr_quantity AS quantity
            FROM cart_items
            JOIN products ON products.id = cart_items.product_id
            WHERE cart_items.user_id = ?
            ORDER BY products.id
            """
        , (user_id,)).fetchall()
        items = [self._cart_item_dict(row) for row in rows]
        item_count = sum(item["quantity"] for item in items)
        total_cents = sum(item["subtotal_cents"] for item in items)
        return {
            "items": items,
            "item_count": item_count,
            "total_cents": total_cents,
            "total_display": format_money(total_cents),
        }

    def _get_product(self, connection, product_id):
        row = connection.execute(
            """
            SELECT id, sku, recognition_label, recognition_mode,
                   name, price_cents, active
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()
        return self._product_dict(row) if row else None

    def _order_item_dict(self, row):
        subtotal_cents = row["subtotal_cents"]
        return {
            "product_id": row["product_id"],
            "image_url": f"/api/products/{row['product_id']}/image" if row["has_image"] else None,
            "recognition_label": row["recognition_label"],
            "name": row["name"],
            "unit_price_cents": row["unit_price_cents"],
            "unit_price_display": format_money(row["unit_price_cents"]),
            "quantity": row["quantity"],
            "subtotal_cents": subtotal_cents,
            "subtotal_display": format_money(subtotal_cents),
        }

    def _get_order(self, connection, order_id, order_row=None):
        if order_row is None:
            order_row = connection.execute(
                """
                SELECT
                    id,
                    order_number,
                    total_cents,
                    item_count,
                    user_id,
                    points_awarded,
                    checkout_token,
                    payment_status,
                    payment_method,
                    paid_at,
                    payment_number,
                    order_status,
                    created_at
                FROM orders
                WHERE id = ?
                """,
                (order_id,),
            ).fetchone()
        rows = connection.execute(
            """
            SELECT
                order_items.product_id,
                order_items.recognition_label,
                order_items.name,
                order_items.unit_price_cents,
                order_items.quantity,
                order_items.subtotal_cents,
                EXISTS(SELECT 1 FROM product_images WHERE product_id=order_items.product_id) AS has_image
            FROM order_items
            WHERE order_id = ?
            ORDER BY order_items.id
            """,
            (order_id,),
        ).fetchall()
        items = [self._order_item_dict(row) for row in rows]
        payment_status = order_row["payment_status"] or "paid"
        order_status = order_row["order_status"] or "active"
        payment_method = order_row["payment_method"]
        paid_at = order_row["paid_at"]
        user = connection.execute(
            "SELECT user_code, nickname, phone FROM users WHERE id = ?",
            (order_row["user_id"],),
        ).fetchone()
        return {
            "order_number": order_row["order_number"],
            "user_id": order_row["user_id"],
            "user_code": user["user_code"] if user else None,
            "user_nickname": user["nickname"] if user else None,
            "user_phone": user["phone"] if user else None,
            "created_at": format_order_created_at(order_row["created_at"]),
            "items": items,
            "item_count": order_row["item_count"],
            "total_cents": order_row["total_cents"],
            "total_display": format_money(order_row["total_cents"]),
            "payment_status": payment_status,
            "payment_status_display": PAYMENT_STATUS_DISPLAY[payment_status],
            "payment_method": payment_method,
            "payment_method_display": PAYMENT_METHODS.get(payment_method),
            "paid_at": format_order_created_at(paid_at) if paid_at else None,
            "payment_number": order_row["payment_number"],
            "points_awarded": order_row["points_awarded"],
            "order_status": order_status,
            "order_status_display": "已取消" if order_status == "cancelled" else "进行中",
        }
