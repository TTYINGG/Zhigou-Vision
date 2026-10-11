"""One-time food examples for demo stores; not device recognition classes.

Prices and opening stock are editable demonstration data. No purchase profile,
supply conversion or safety attribute is marked verified by this initializer.
"""
from zhigou.domain.store_map import get_saved_layout

# key, name, price in cents, category, sales unit, shopping tags, demo shelf
FOOD_PRODUCTS = (
    ('tomato', '番茄', 450, '蔬菜', '1份', '番茄炒蛋、汤面、沙拉、做饭', 'fruit-a02'),
    ('cucumber', '黄瓜', 350, '蔬菜', '1份', '凉拌黄瓜、沙拉、蔬菜', 'fruit-a02'),
    ('potato', '土豆', 400, '蔬菜', '1份', '土豆丝、炖菜、做饭', 'fruit-a02'),
    ('cabbage', '白菜', 500, '蔬菜', '1份', '火锅、炖菜、蔬菜', 'fruit-a02'),
    ('lettuce', '生菜', 400, '蔬菜', '1份', '沙拉、火锅、蔬菜', 'fruit-a02'),
    ('spinach', '菠菜', 450, '蔬菜', '1份', '汤面、蔬菜、做饭', 'fruit-a02'),
    ('shiitake', '香菇', 650, '蔬菜', '1盒', '菌菇、火锅、煲汤、做饭', 'fruit-a02'),
    ('corn', '玉米', 500, '蔬菜', '1根', '玉米汤、蒸煮、烧烤', 'fruit-a02'),
    ('onion', '洋葱', 350, '蔬菜', '1份', '炒饭、配菜、做饭', 'fruit-a02'),
    ('pepper', '青椒', 450, '蔬菜', '1份', '土豆丝、炒菜、配菜', 'fruit-a02'),
    ('eggplant', '茄子', 550, '蔬菜', '1份', '烧烤、炒菜、做饭', 'fruit-a02'),
    ('pumpkin', '南瓜', 600, '蔬菜', '1份', '蒸煮、南瓜粥、煲汤', 'fruit-a02'),
    ('lotus', '莲藕', 700, '蔬菜', '1份', '莲藕汤、火锅、炖菜', 'fruit-a02'),
    ('enoki', '金针菇', 400, '蔬菜', '1盒', '菌菇、火锅、烧烤', 'fruit-a02'),
    ('zucchini', '西葫芦', 500, '蔬菜', '1份', '炒菜、配菜、做饭', 'fruit-a02'),
    ('eggs', '鸡蛋', 750, '蛋奶豆肉', '1盒', '番茄炒蛋、蛋炒饭、早餐、汤面', 'food-b02'),
    ('tofu', '豆腐', 400, '蛋奶豆肉', '1盒', '火锅、菌菇汤、炒菜', 'food-b02'),
    ('chicken', '鸡胸肉', 1800, '蛋奶豆肉', '1盒', '便当、鸡肉饭、做饭', 'food-b02'),
    ('beef', '牛肉片', 2800, '蛋奶豆肉', '1盒', '火锅、聚餐、做饭', 'food-b02'),
    ('shrimp', '虾仁', 2600, '蛋奶豆肉', '1袋', '虾仁炒饭、汤面、做饭', 'food-b02'),
    ('rice', '大米', 1800, '粮油主食', '1袋', '主食、米饭、蛋炒饭、粥', 'food-b02'),
    ('noodles', '面条', 650, '粮油主食', '1袋', '主食、汤面、午餐', 'food-b02'),
    ('oats', '燕麦片', 1200, '粮油主食', '1袋', '燕麦早餐、早餐、主食', 'food-b02'),
    ('bread', '全麦面包', 850, '粮油主食', '1袋', '面包、早餐、便携简餐', 'food-b02'),
    ('dumplings', '速冻饺子', 1600, '粮油主食', '1袋', '饺子、简餐、主食', 'food-b02'),
    ('riceballs', '汤圆', 1200, '粮油主食', '1袋', '元宵、汤圆、节日', 'food-b03'),
    ('yogurt', '酸奶', 650, '饮料乳品', '1杯', '酸奶、加餐、早餐', 'drink-c01'),
    ('soymilk', '豆浆', 550, '饮料乳品', '1瓶', '豆浆、早餐、饮料', 'drink-c01'),
    ('grapes', '葡萄', 1500, '水果', '1盒', '水果拼盘、野餐、水果', 'fruit-a01'),
    ('strawberries', '草莓', 1800, '水果', '1盒', '水果拼盘、下午茶、水果', 'fruit-a01'),
    ('pear', '梨', 600, '水果', '1个', '水果、下午茶、分享', 'fruit-a01'),
    ('peach', '桃子', 700, '水果', '1个', '水果、野餐、分享', 'fruit-a01'),
    ('biscuits', '饼干', 650, '休闲食品', '1袋', '观影、零食、分享、便携', 'food-b03'),
    ('nuts', '混合坚果', 1500, '休闲食品', '1袋', '零食、分享、下午茶', 'food-b03'),
    ('seaweed', '海苔', 700, '休闲食品', '1袋', '零食、分享、便携', 'food-b03'),
    ('oil', '食用油', 2500, '粮油调味', '1瓶', '调味、炒菜、番茄炒蛋、炒饭', 'food-b02'),
    ('soy-sauce', '生抽', 1000, '粮油调味', '1瓶', '调味、炒菜、炒饭', 'food-b02'),
    ('vinegar', '陈醋', 800, '粮油调味', '1瓶', '调味、凉拌黄瓜、土豆丝', 'food-b02'),
    ('salt', '食盐', 300, '粮油调味', '1袋', '调味、炒菜、煲汤', 'food-b02'),
    ('hotpot-base', '火锅底料', 1500, '粮油调味', '1袋', '火锅、聚餐、调味', 'food-b02'),
)


def initialize_demo_foods(database):
    layout, _ = get_saved_layout(database)
    if not layout['is_demo']:
        return 0
    shelves = {shelf['id']: shelf for shelf in layout['shelves']}
    version = 'food-catalog-2026-10-v1'
    added = 0
    with database._connect() as connection:
        connection.execute('CREATE TABLE IF NOT EXISTS catalog_seed_versions (version TEXT PRIMARY KEY)')
        if connection.execute('SELECT 1 FROM catalog_seed_versions WHERE version=?', (version,)).fetchone():
            return 0
        for index, (key, name, cents, category, unit, tags, shelf_id) in enumerate(FOOD_PRODUCTS):
            sku, label = f'FOOD-{key.upper()}', f'demo_food_{key}'
            # Never replace a merchant-authored SKU, including before first upgrade.
            if connection.execute('SELECT 1 FROM products WHERE sku=? OR recognition_label=?', (sku, label)).fetchone():
                continue
            shelf = shelves.get(shelf_id)
            zone, shelf_name, level = (shelf['zone'], shelf['name'], f"第{index % shelf['levels'] + 1}层") if shelf else ('', '', '')
            cursor = connection.execute('''INSERT INTO products(
                sku,recognition_label,recognition_mode,name,price_cents,stock_quantity,
                category,unit,purpose_tags,description,zone,shelf,level
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                sku, label, 'qr', name, cents, 40, category, unit, tags,
                f'演示食品商品，可用于{tags}。售价和初始库存为演示数据；具体包装、配料与储存条件由商家核实。支持目录手动选购，非新增视觉识别类别。',
                zone, shelf_name, level,
            ))
            if shelf:
                database._set_product_shelf(connection, cursor.lastrowid, shelf_id)
            connection.execute('''INSERT INTO inventory_logs(
                product_id,change_quantity,stock_after,reason,source,reference_id
            ) VALUES (?,?,?,?,'initial',?)''',
                (cursor.lastrowid, 40, 40, '新增演示食品初始库存（非实测）', sku))
            added += 1
        connection.execute('INSERT INTO catalog_seed_versions(version) VALUES(?)', (version,))
    return added
