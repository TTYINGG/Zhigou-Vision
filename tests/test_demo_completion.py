from database import Database
from demo_data import enrich_demo_catalog
from knowledge_base import initialize_knowledge, list_documents, delete_document, retrieve
from store_map import initialize_layout_store, get_saved_layout, locate_product, save_layout
from tests.authenticated_app import create_app
from shopping_guide import build_shopping_plan


def database(tmp_path):
    db = Database(tmp_path / 'demo.db')
    db.initialize()
    initialize_layout_store(db)
    return db


def test_demo_maps_entire_catalog_and_preserves_edits(tmp_path):
    db = database(tmp_path)
    assert enrich_demo_catalog(db)['remaining'] == []
    layout, revision = get_saved_layout(db)
    assert all(locate_product(p, layout)['map_status'] == 'located' for p in db.list_admin_products())
    apple = db.get_product_by_label('apple')
    db.update_product(apple['id'], level='第3层', purpose_tags='商家自定义')
    assert enrich_demo_catalog(db)['updated'] == 0
    assert db.get_product_by_label('apple')['id'] == apple['id']
    edited = next(p for p in db.list_admin_products() if p['id'] == apple['id'])
    assert edited['level'] == '第3层' and edited['purpose_tags'] == '商家自定义'
    layout['shelves'][0]['name'] = '新水果货架'
    save_layout(db, layout, revision)
    assert enrich_demo_catalog(db)['remaining'] == []


def test_actual_store_does_not_get_demo_positions(tmp_path):
    db = database(tmp_path)
    layout, revision = get_saved_layout(db)
    layout['is_demo'] = False
    save_layout(db, layout, revision)
    assert enrich_demo_catalog(db)['updated'] == 0
    assert all(not p['zone'] for p in db.list_admin_products())


def test_knowledge_upgrade_retains_deleted_and_custom_documents(tmp_path):
    db = database(tmp_path)
    initialize_knowledge(db)
    assert len(list_documents(db)) == 20
    hit = retrieve('出差旅行', list_documents(db))[0]
    assert hit['title'] == '出差旅行行李清单'
    delete_document(db, hit['document_id'])
    initialize_knowledge(db)
    assert len(list_documents(db)) == 19


def test_demo_home_and_cart_navigation(tmp_path):
    app = create_app(tmp_path / 'api.db', start_serial=False, start_video=False)
    enrich_demo_catalog(app.extensions['cart_runtime'].database)
    client = app.test_client()
    page = client.get('/demo')
    assert page.status_code == 200
    assert '37/37' in page.text
    assert '20 篇知识资料' in page.text
    assert 'cart-back' in client.get('/').text
    assert client.get('/static/demo.js').status_code == 200


def test_new_scenarios_do_not_pull_weakly_related_products(tmp_path):
    db = database(tmp_path)
    initialize_knowledge(db)
    enrich_demo_catalog(db)
    plan = build_shopping_plan('开学准备宿舍用品', db.list_admin_products(), documents=list_documents(db))
    names = {p['name'] for p in plan['items']}
    assert {'书本', '牙刷', '中性笔'} <= names
    assert not names & {'蛋糕', '披萨', '玩具熊'}
