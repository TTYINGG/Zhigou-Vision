import importlib


def compiler():
    module = importlib.import_module('zhigou.domain.purchase_intent')
    return module, module.default_scenarios([])


def test_budget_owned_people_and_no_invented_units():
    m, scenes = compiler()
    value = m.compile_purchase_intent('两个人做番茄炒蛋，预算30元，家里有油和盐', [], [], [], scenes)
    assert value['budget_cents'] == 3000
    assert value['people_context']
    states = {i['key']: i['state'] for i in value['ingredients']}
    assert states['oil'] == states['salt'] == 'omitted_owned'
    assert states['tomato'] == states['egg'] == 'needed'
    assert all(i['quantity'] is None and not i['bindings'] for i in value['ingredients'])


def test_negative_first_and_meat_group_preserves_tofu():
    m, scenes = compiler()
    v = m.compile_purchase_intent('不想吃肉，准备火锅', [], [], [], scenes)
    assert v['scenario']['id'] == 'hotpot'
    states = {i['key']: i['state'] for i in v['ingredients']}
    assert states['beef'] == 'omitted_excluded'
    assert states['tofu'] != 'omitted_excluded'


def test_ambiguous_and_generic_queries_require_selection():
    m, scenes = compiler()
    assert m.compile_purchase_intent('番茄炒蛋还是蛋炒饭', [], [], [], scenes)['scenario'] is None
    assert not m.compile_purchase_intent('随便看看', [], [], [], scenes)['ingredients']


def test_verified_only_exact_egg_alias():
    m, scenes = compiler()
    products = [{'id':1,'name':'鸡蛋','active':True}, {'id':2,'name':'蛋糕','active':True}]
    rule = {'id':1,'product_id':1,'title':'鸡蛋','requirement_key':'eggs','unit_code':'box','verified':True}
    v = m.compile_purchase_intent('番茄炒蛋，家里有蛋',products,[rule],[],scenes)
    egg = next(i for i in v['ingredients'] if i['key']=='egg')
    assert egg['candidate_product_ids'] == [1]
    assert egg['state'] == 'omitted_owned'
    assert egg['bindings'][0]['unit_code'] == 'box'


def test_predicate_scopes_keep_recipe_and_missing_ingredients():
    m, scenes = compiler()
    assert m.compile_purchase_intent('不吃肉想做番茄炒蛋', [], [], [], scenes)['scenario']['id']=='tomato_eggs'
    owned=m.compile_purchase_intent('家里有油盐想做番茄炒蛋', [], [], [], scenes)
    assert owned['scenario']['id']=='tomato_eggs'
    assert {i['key']:i['state'] for i in owned['ingredients']}['oil']=='omitted_owned'
    excluded=m.compile_purchase_intent('番茄炒蛋不要盐', [], [], [], scenes)
    assert excluded['scenario']['id']=='tomato_eggs'
    assert {i['key']:i['state'] for i in excluded['ingredients']}['salt']=='omitted_excluded'
    missing=m.compile_purchase_intent('想做番茄炒蛋，家里有鸡蛋但没有番茄', [], [], [], scenes)
    states={i['key']:i['state'] for i in missing['ingredients']}
    assert states['egg']=='omitted_owned' and states['tomato']=='needed'
    assert m.compile_purchase_intent('不想做番茄炒蛋', [], [], [], scenes)['scenario'] is None
