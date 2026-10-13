"""Demand-level precision checks; all products and documents live in temporary databases."""
import pytest

from zhigou.infrastructure.database import Database
from zhigou.infrastructure.deepseek_service import DeepSeekService
from zhigou.domain.store_map import initialize_layout_store
from zhigou.domain.food_catalog import initialize_demo_foods
from zhigou.domain.knowledge_base import initialize_knowledge, list_documents, retrieve
from zhigou.domain.shopping_guide import build_shopping_plan


@pytest.fixture
def catalog(tmp_path):
    db = Database(tmp_path / 'intent-quality.db')
    db.initialize()
    initialize_layout_store(db)
    initialize_demo_foods(db)
    initialize_knowledge(db)
    return db.list_admin_products(False), list_documents(db)


def names(plan):
    return {item['name'] for item in plan['items']}


def test_recipe_does_not_import_adjacent_breakfast_or_noodle_ingredients(catalog):
    products, docs = catalog
    plan = build_shopping_plan('做番茄炒蛋要买什么', products, documents=docs)
    assert {'番茄', '鸡蛋'} <= names(plan)
    assert names(plan) <= {'番茄', '鸡蛋', '食用油', '食盐', '生抽'}


def test_owned_oil_and_salt_are_not_recommended_again(catalog):
    products, docs = catalog
    plan = build_shopping_plan('做番茄炒蛋，家里有油和盐', products, documents=docs)
    assert {'番茄', '鸡蛋'} <= names(plan)
    assert not names(plan) & {'食用油', '食盐'}


def test_meat_exclusion_does_not_exclude_tofu_in_same_catalog_category(catalog):
    products, docs = catalog
    plan = build_shopping_plan('不想吃肉，买火锅食材', products, documents=docs)
    assert '豆腐' in names(plan)
    assert not names(plan) & {'牛肉片', '鸡胸肉', '虾仁'}


def test_first_clause_exclusion_keeps_positive_scene_evidence(catalog):
    products, docs = catalog
    plan = build_shopping_plan('不要鸡蛋，想做番茄炒蛋', products, documents=docs)
    assert '番茄' in names(plan) and '鸡蛋' not in names(plan)
    assert any('番茄炒蛋' in hit['title'] for hit in plan['rag']['evidence'])


def test_short_ingredient_alias_is_not_confused_with_cake(catalog):
    products, docs = catalog
    assert names(build_shopping_plan('买蛋', products, documents=docs)) == {'鸡蛋'}
    assert '鸡蛋' not in names(build_shopping_plan('买蛋糕', products, documents=docs))


def test_generic_verbs_do_not_make_an_unknown_question_relevant(catalog):
    products, docs = catalog
    plan = build_shopping_plan('准备购买宇宙飞船', products, documents=docs)
    assert not plan['items']
    assert not plan['rag']['evidence']


def test_negative_document_mention_is_not_purchase_evidence(catalog):
    products, _ = catalog
    documents = [{'id': 1, 'title': '橙色时刻采购说明', 'content': '橙色时刻，本次不要购买鸡蛋，家里已有。', 'source': 'synthetic regression'}]
    plan = build_shopping_plan('橙色时刻', products, documents=documents)
    assert '鸡蛋' not in names(plan)


def test_ai_cannot_reintroduce_owned_or_unrelated_items(catalog):
    import json
    products, docs = catalog
    ids = [p['id'] for p in products if p['name'] in {'番茄', '鸡蛋', '食用油', '香蕉'}]
    service = DeepSeekService(api_key='test-only')
    service._request = lambda request: json.dumps({'choices': [{'message': {'content': json.dumps({'product_ids': ids})}}]}).encode()
    plan = build_shopping_plan('做番茄炒蛋，已有食用油', products, service=service, documents=docs)
    assert names(plan) == {'番茄', '鸡蛋'}


def test_chunk_citations_change_when_content_changes():
    document = {'id': 1, 'title': '早八早餐', 'content': '早八早餐可以选择三明治。', 'source': 'synthetic'}
    first = retrieve('早八早餐', [document])[0]
    revised = retrieve('早八早餐', [{**document, 'content': '早八早餐可以选择香蕉。'}])[0]
    assert first['content_hash'] != revised['content_hash']
    assert first['id'] != revised['id']


def test_merchant_scene_configuration_also_controls_original_guide(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from zhigou.api.app import create_app
    from zhigou.domain.knowledge_base import save_document
    monkeypatch.setenv('DEEPSEEK_API_KEY', '')
    app = create_app(tmp_path / 'merchant-guide.db')
    db = app.extensions['database']
    account = db.register_user('scene_owner', '临时测试商家', 'test-password-only')
    db.set_user_role(account['user']['id'], 'merchant')
    doc = save_document(db, {'title': '合成专用时刻', 'content': '合成专用时刻可买苹果或香蕉。', 'source': 'synthetic fixture'})
    with TestClient(app) as client:
        identity = client.post('/api/auth/login', json={'identifier': 'scene_owner', 'password': 'test-password-only'})
        assert identity.status_code == 200
        headers = {'X-User-Token': identity.json()['token']}
        response = client.get('/api/admin/knowledge/scenarios', headers=headers)
        assert response.status_code == 200
        configuration = response.json()
        scene = {'id': 'synthetic-only-apples', 'title': '合成专用采购', 'triggers': ['合成专用时刻'],
                 'document_ids': [doc], 'active': True, 'ingredients': [
                    {'key': 'apple', 'title': '苹果', 'aliases': ['苹果'], 'role': 'required', 'groups': []}]}
        response = client.put('/api/admin/knowledge/scenarios', headers=headers, json={
            'expected_configuration_revision': configuration['configuration_revision'],
            'scenarios': [*configuration['scenarios'], scene]})
        assert response.status_code == 200
        response = client.post('/api/shopping/plan', json={'purpose': '合成专用时刻', 'use_knowledge': True})
        assert response.status_code == 200
        assert names(response.json()) == {'苹果'}


def test_owned_ingredient_does_not_ban_shared_sku_for_another_needed_ingredient(catalog):
    products, _ = catalog
    product = {**products[0], 'name': 'Alpha Beta'}
    document = {'id': 1, 'title': '共享场景', 'content': '共享场景可选 Alpha Beta。', 'source': 'synthetic fixture'}
    scenario = {'id': 'shared', 'title': '共享场景', 'triggers': ['共享场景'], 'active': True,
                'document_ids': [1], 'ingredients': [
                    {'key': 'alpha', 'title': 'Alpha', 'aliases': ['Alpha'], 'role': 'required', 'groups': []},
                    {'key': 'beta', 'title': 'Beta', 'aliases': ['Beta'], 'role': 'required', 'groups': []}]}
    plan = build_shopping_plan('共享场景，家里有Beta', [product], documents=[document], scenarios=[scenario])
    assert names(plan) == {'Alpha Beta'}
