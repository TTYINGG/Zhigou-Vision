"""Repeatable sample catalog enrichment; preserve merchant-authored locations."""
from zhigou.domain.store_map import get_saved_layout, locate_product
from zhigou.domain.food_catalog import initialize_demo_foods

GROUPS = (
    ('水果', '1个', '水果、早餐、野餐', 'fruit-a01', ('apple', 'banana', 'orange')),
    ('蔬菜', '1份', '做饭、晚餐、蔬菜', 'fruit-a02', ('broccoli', 'carrot')),
    ('食品', '1份', '早餐、便携简餐', 'food-b02', ('sandwich', 'hot dog', 'donut')),
    ('食品', '1份', '聚会、生日、分享', 'food-b03', ('pizza', 'cake', 'potato chips')),
    ('饮料', '1瓶/杯', '饮料、野餐、通勤', 'drink-c01', ('bottle', 'cup', 'boxed milk')),
    ('餐具', '1件', '餐具、厨房、聚会', 'drink-c02', ('wine glass', 'bowl', 'fork', 'knife', 'spoon')),
    ('日用品', '1件', '日用、居家、出行', 'daily-d01', ('toothbrush', 'tissue', 'umbrella', 'backpack', 'handbag', 'suitcase')),
    ('文体数码', '1件', '学习、办公、文体', 'daily-d02', ('book', 'cell phone', 'laptop', 'mouse', 'keyboard', 'remote', 'tablet', 'gel pen', 'scissors', 'clock', 'sports ball', 'teddy bear')),
)

def enrich_demo_catalog(database):
    layout, _ = get_saved_layout(database)
    if not layout['is_demo']:
        return {'updated': 0, 'remaining': []}
    initialize_demo_foods(database)
    shelves = {s['id']: s for s in layout['shelves']}
    rules = {label: (category, unit, tags, shelf_id, index)
             for category, unit, tags, shelf_id, labels in GROUPS
             for index, label in enumerate(labels)}
    updated = 0
    with database._connect() as conn:
        for row in conn.execute('SELECT * FROM products').fetchall():
            product = dict(row)
            held = conn.execute('SELECT 1 FROM product_location_holds WHERE product_id=?', (product['id'],)).fetchone()
            rule = rules.get(product['recognition_label'])
            if not rule:
                continue
            category, unit, tags, shelf_id, index = rule
            shelf = shelves.get(shelf_id)
            values = {k: v for k, v in {'category': category, 'unit': unit, 'purpose_tags': tags}.items() if not product[k].strip()}
            if shelf and not held and not any(product[k].strip() for k in ('zone', 'shelf', 'level')):
                values.update(zone=shelf['zone'], shelf=shelf['name'], level=f"第{index % shelf['levels'] + 1}层")
            if values:
                conn.execute('UPDATE products SET ' + ','.join(f'{k}=?' for k in values) + ' WHERE id=?', (*values.values(), product['id']))
                updated += 1
            if shelf and not held and not conn.execute(
                'SELECT 1 FROM product_shelf_assignments WHERE product_id=?', (product['id'],)
            ).fetchone() and (values.get('shelf') == shelf['name'] or
                               (product['zone'] == shelf['zone'] and product['shelf'] == shelf['name'])):
                database._set_product_shelf(conn, product['id'], shelf_id)
    remaining = [p['name'] for p in database.list_admin_products(False) if locate_product(p, layout)['map_status'] != 'located']
    return {'updated': updated, 'remaining': remaining}
