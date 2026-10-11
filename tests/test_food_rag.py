"""Food RAG and additive demo upgrade regressions against temporary databases."""
import pytest
from fastapi.testclient import TestClient

from zhigou.api.app import create_app
from zhigou.domain.food_catalog import FOOD_PRODUCTS, initialize_demo_foods
from zhigou.domain.knowledge_base import list_documents, initialize_knowledge, save_document, delete_document
from zhigou.domain.shopping_guide import build_shopping_plan
from zhigou.domain.store_map import get_saved_layout, save_layout, locate_product
from zhigou.infrastructure.database import Database


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', '')
    app = create_app(tmp_path / 'food.db')
    return app, app.extensions['database']


@pytest.mark.parametrize(('question', 'expected'), [
    ('做番茄炒蛋要买什么', {'番茄', '鸡蛋'}),
    ('想做酸辣土豆丝', {'土豆', '青椒', '陈醋'}),
    ('下班煮番茄鸡蛋汤面', {'面条', '番茄', '鸡蛋'}),
    ('想煮香菇豆腐汤', {'香菇', '豆腐'}),
    ('准备蛋炒饭的食材', {'鸡蛋', '胡萝卜', '大米'}),
    ('朋友吃火锅买点荤素食材', {'豆腐', '生菜'}),
    ('准备水果拼盘', {'葡萄', '草莓'}),
    ('想买厨房油盐酱醋', {'食用油', '食盐', '生抽', '陈醋'}),
])
def test_food_questions_have_catalog_backed_evidence(store, question, expected):
    _, db = store
    plan = build_shopping_plan(question, db.list_admin_products(False), documents=list_documents(db))
    assert expected <= {item['name'] for item in plan['items']}
    assert plan['rag']['evidence']
    assert all(item['id'] in {p['id'] for p in db.list_products()} for item in plan['items'])
    assert plan['total_cents'] == sum(item['price_cents'] for item in plan['items'])
    assert db.get_cart()['item_count'] == 0


def test_no_cooker_and_existing_staples_do_not_reverse_knowledge_qualifiers(store):
    _, db = store
    plan = build_shopping_plan('宿舍没有锅想买点便携食物', db.list_admin_products(False), documents=list_documents(db))
    names = {item['name'] for item in plan['items']}
    assert {'全麦面包', '酸奶'} <= names
    assert not names & {'面条', '速冻饺子', '鸡胸肉', '大米'}
    plan = build_shopping_plan('家里有米只补配菜', db.list_admin_products(False), documents=list_documents(db))
    assert not {item['name'] for item in plan['items']} & {'大米', '面条'}


def test_food_upgrade_is_once_and_preserves_merchant_edits_cart_and_deletions(store):
    _, db = store
    foods = [p for p in db.list_admin_products() if p['sku'].startswith('FOOD-')]
    assert len(foods) == len(FOOD_PRODUCTS) == 40
    assert len([p for p in db.list_products() if p['recognition_mode'] == 'vision']) == 32
    tomato = next(p for p in foods if p['name'] == '番茄')
    db.update_product(tomato['id'], name='商家番茄', price_cents=1234, purpose_tags='商家自定用途')
    db.adjust_stock(tomato['id'], -3, reason='商家盘点')
    db.add_qr_item(tomato['sku'])
    deleted = next(p for p in foods if p['name'] == '桃子')
    with db._connect() as conn:
        conn.execute('DELETE FROM product_shelf_assignments WHERE product_id=?', (deleted['id'],))
        conn.execute('DELETE FROM inventory_logs WHERE product_id=?', (deleted['id'],))
        conn.execute('DELETE FROM products WHERE id=?', (deleted['id'],))
    assert initialize_demo_foods(db) == 0
    current = next(p for p in db.list_admin_products() if p['id'] == tomato['id'])
    assert current['name'] == '商家番茄' and current['price_cents'] == 1234
    assert current['purpose_tags'] == '商家自定用途' and current['stock_quantity'] == 37
    assert db.get_cart()['item_count'] == 1
    assert not any(p['id'] == deleted['id'] for p in db.list_products())


def test_real_layout_is_not_populated_with_demo_stock(tmp_path):
    path = tmp_path / 'actual.db'
    db = Database(path)
    db.initialize()
    from zhigou.domain.store_map import initialize_layout_store
    initialize_layout_store(db)
    layout, revision = get_saved_layout(db)
    layout['is_demo'] = False
    save_layout(db, layout, revision)
    app = create_app(path)
    assert not any(p['sku'].startswith('FOOD-') for p in app.extensions['database'].list_products())


def test_new_knowledge_survives_restart_and_respects_custom_edits_and_deletion(store):
    _, db = store
    assert len(list_documents(db)) == 52
    doc = next(d for d in list_documents(db) if d['title'] == '番茄炒蛋食材清单')
    save_document(db, {'title': doc['title'], 'content': '商家自己的食材说明，只选番茄。', 'source': '商家维护'}, doc['id'])
    removed = next(d for d in list_documents(db) if d['title'] == '菌菇豆腐汤')
    delete_document(db, removed['id'])
    initialize_knowledge(db)
    assert len(list_documents(db)) == 51
    assert next(d for d in list_documents(db) if d['id'] == doc['id'])['source'] == '商家维护'
    assert not any(d['id'] == removed['id'] for d in list_documents(db))


def test_real_api_new_food_can_be_manually_added_and_stock_filters_rag(store):
    app, db = store
    account = db.register_user('food_customer', '食品测试', 'food-test-password')
    headers = {'X-User-Token': account['token']}
    with TestClient(app) as client:
        products = client.get('/api/products').json()['products']
        tomato = next(p for p in products if p['name'] == '番茄')
        assert locate_product(tomato, get_saved_layout(db)[0])['map_status'] == 'located'
        added = client.post(f"/api/cart/items/{tomato['id']}/add", json={}, headers=headers)
        assert added.status_code == 200 and added.json()['cart']['item_count'] == 1
        db.adjust_stock(tomato['id'], -40, reason='临时库缺货测试')
        plan = client.post('/api/shopping/plan', json={'purpose': '番茄炒蛋，不要鸡蛋', 'use_knowledge': True}, headers=headers).json()
        assert not {p['name'] for p in plan['items']} & {'番茄', '鸡蛋'}
