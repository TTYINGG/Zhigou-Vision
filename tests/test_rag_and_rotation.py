import copy
import json

import pytest

from tests.authenticated_app import create_app
from database import Database
from deepseek_service import DeepSeekService
from knowledge_base import initialize_knowledge, list_documents, save_document, delete_document, retrieve
from shopping_guide import build_shopping_plan
from store_map import load_layout, validate_layout, initialize_layout_store, save_layout, get_saved_layout


@pytest.fixture
def db(tmp_path):
    db = Database(tmp_path / 'rag.db')
    db.initialize()
    initialize_knowledge(db)
    initialize_layout_store(db)
    return db


def test_retrieval_adds_products_for_unfamiliar_scenario(db):
    products = db.list_admin_products()
    query = '赶早八，想边走边吃'
    plain = build_shopping_plan(query, products)
    rag = build_shopping_plan(query, products, documents=list_documents(db))
    assert plain['items'] == []
    assert {'香蕉', '三明治'} <= {p['name'] for p in rag['items']}
    assert rag['rag']['evidence'][0]['title'] == '赶早八的早餐方案'
    assert all(p['evidence_ids'] for p in rag['items'])
    assert '未调用大模型' in rag['rag']['generator']
    assert db.get_cart()['item_count'] == 0


def test_knowledge_changes_retrieval_immediately_and_survives_restart(db):
    doc_id = save_document(db, {'title': '橙色时刻专属活动', 'content': '橙色时刻请准备苹果。旧价格1分钱不是实际价格。', 'source': '商家活动手册'})
    initialize_knowledge(db)
    hit = retrieve('橙色时刻', list_documents(db))[0]
    assert hit['document_id'] == doc_id
    apple = next(p for p in db.list_admin_products() if p['recognition_label'] == 'apple')
    db.update_product(apple['id'], price_cents=12345)
    plan = build_shopping_plan('橙色时刻', db.list_admin_products(), documents=list_documents(db))
    assert plan['items'][0]['price_cents'] == 12345
    save_document(db, {'title': '橙色时刻专属活动', 'content': '橙色时刻请准备香蕉。', 'source': '更新手册'}, doc_id)
    plan = build_shopping_plan('橙色时刻', db.list_admin_products(), documents=list_documents(db))
    assert [p['name'] for p in plan['items']] == ['香蕉']
    assert delete_document(db, doc_id)
    assert not retrieve('橙色时刻', list_documents(db))


def test_unknown_query_and_disabled_or_excluded_products(db):
    assert not build_shopping_plan('星际飞船', db.list_admin_products(), documents=list_documents(db))['items']
    banana = next(p for p in db.list_admin_products() if p['recognition_label'] == 'banana')
    plan = build_shopping_plan('赶早八，不要香蕉', db.list_admin_products(), documents=list_documents(db))
    assert banana['id'] not in [p['id'] for p in plan['items']]
    db.set_product_active(banana['id'], False)
    plan = build_shopping_plan('赶早八', db.list_admin_products(), documents=list_documents(db))
    assert banana['id'] not in [p['id'] for p in plan['items']]


def test_model_receives_evidence_and_cannot_override_exclusion(db):
    service = DeepSeekService(api_key='test')
    products = db.list_admin_products()
    banana = next(p for p in products if p['recognition_label'] == 'banana')
    captured = []
    def request(req):
        captured.append(json.loads(req.data))
        return json.dumps({'choices': [{'message': {'content': json.dumps({'product_ids': [banana['id'], 999999]})}}]}).encode()
    service._request = request
    plan = build_shopping_plan('赶早八，不要香蕉', products, service, list_documents(db))
    assert json.loads(captured[0]['messages'][1]['content'])['knowledge']
    assert plan['items'] == []


def test_knowledge_crud_routes_and_demo(tmp_path):
    client = create_app(tmp_path / 'api.db').test_client()
    assert client.get('/demo/rag').status_code == 200
    assert client.post('/api/shopping/plan', json={'purpose':'早餐','use_knowledge':'false'}).status_code == 400
    result = client.post('/api/admin/knowledge', json={'title': '测试资料', 'content': '自定义需求苹果', 'source': '测试'})
    assert result.status_code == 200
    doc_id = result.json['id']
    assert client.put(f'/api/admin/knowledge/{doc_id}', json={'title': '', 'content': 'x'}).status_code == 400
    assert client.delete(f'/api/admin/knowledge/{doc_id}').status_code == 200
    assert client.delete(f'/api/admin/knowledge/{doc_id}').status_code == 404
    assert client.post('/api/shopping/plan', json={'purpose': '早八', 'use_knowledge': False}).json['rag']['enabled'] is False


def test_rotation_uses_rotated_corners_and_persists(db):
    layout = load_layout()
    obj = layout['shelves'][0]
    obj.update(x=5, z=5, rotation=37)
    saved, revision = save_layout(db, layout, 0)
    assert get_saved_layout(db)[0]['shelves'][0]['rotation'] == 37
    obj.update(x=0, z=0, rotation=45)
    with pytest.raises(ValueError, match='边界'):
        save_layout(db, layout, revision)
    assert get_saved_layout(db)[1] == revision


@pytest.mark.parametrize('angle', [True, 'north', None, float('nan'), float('inf')])
def test_invalid_rotation_rejected(angle):
    layout = load_layout()
    layout['shelves'][0]['rotation'] = angle
    with pytest.raises(ValueError): validate_layout(layout)


def test_modules_validate_and_survive_restart(db):
    layout = load_layout()
    shelf = copy.deepcopy(layout['shelves'][0])
    shelf.update(x=5, z=5, rotation=23)
    layout['modules'] = [{'id': 'fruit-module', 'name': '水果区组合', 'width': 20, 'depth': 16, 'shelves': [shelf], 'walls': []}]
    save_layout(db, layout, 0)
    assert get_saved_layout(db)[0]['modules'][0]['shelves'][0]['rotation'] == 23
    layout['modules'][0]['shelves'][0]['rotation'] = 'invalid'
    with pytest.raises(ValueError): save_layout(db, layout, 1)
    assert get_saved_layout(db)[1] == 1
