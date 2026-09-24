"""Catalog and store-location schema, kept in one transactional database.

The layout JSON owns geometry. ``store_shelves`` is its relational projection;
``product_shelf_assignments`` is the stable product-to-shelf association.
"""


def ensure_catalog_schema(connection):
    statements = (
        """CREATE TABLE IF NOT EXISTS store_shelves (
            id TEXT PRIMARY KEY,
            floor_id TEXT NOT NULL,
            zone TEXT NOT NULL,
            name TEXT NOT NULL,
            levels INTEGER NOT NULL CHECK(levels BETWEEN 1 AND 10)
        )""",
        """CREATE TABLE IF NOT EXISTS product_shelf_assignments (
            product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
            shelf_id TEXT NOT NULL REFERENCES store_shelves(id) ON DELETE RESTRICT
        )""",
        """CREATE TABLE IF NOT EXISTS product_location_holds (
            product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE INDEX IF NOT EXISTS idx_product_shelf_assignments_shelf
            ON product_shelf_assignments(shelf_id)""",
        """CREATE TABLE IF NOT EXISTS product_images (
            product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
            mime_type TEXT NOT NULL CHECK(mime_type='image/webp'),
            image_data BLOB NOT NULL,
            width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 1600),
            height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 1600),
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""",
    )
    for statement in statements:
        connection.execute(statement)
