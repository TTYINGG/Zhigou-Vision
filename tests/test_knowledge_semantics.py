import pytest
from zhigou.domain.purchase_intent import default_scenarios, compile_purchase_intent


def compile(query):
    return compile_purchase_intent(query,[],[],[],default_scenarios([]))


@pytest.mark.parametrize(('query','scene'),[
    ('想做水果沙拉','fruit_salad'),('想做蔬菜沙拉','salad'),
    ('想做虾仁炒饭','shrimp_fried_rice'),('想做蛋炒饭','fried_rice'),
    ('玉米莲藕汤','corn_lotus_soup'),('凉拌黄瓜','cucumber_salad'),
    ('南瓜粥','pumpkin_porridge'),('燕麦早餐','oat_breakfast'),
])
def test_specific_food_scenes(query,scene):
    assert compile(query)['scenario']['id']==scene


def test_explicit_shrimp_is_required_and_not_inferred_quantity():
    value=compile('做虾仁炒饭，家里有米')
    items={i['key']:i for i in value['ingredients']}
    assert items['shrimp']['state']=='needed' and items['shrimp']['role']=='required'
    assert items['rice']['state']=='omitted_owned'
    assert all(i['quantity'] is None for i in value['ingredients'])


@pytest.mark.parametrize('query',[
    '家里有鸡蛋但还想买几个鸡蛋做番茄炒蛋',
    '做番茄炒蛋，已有鸡蛋，还要买鸡蛋',
    '准备番茄炒蛋，家里有油盐但再买食用油',
])
def test_explicit_purchase_is_not_discarded_as_owned(query):
    key='oil' if '再买食用油' in query else 'egg'
    assert next(i for i in compile(query)['ingredients'] if i['key']==key)['state']=='needed'


def test_exclusions_and_multiple_dishes_remain_explicit():
    value=compile('番茄炒蛋，不买鸡蛋')
    assert next(i for i in value['ingredients'] if i['key']=='egg')['state']=='omitted_excluded'
    value=compile('蛋炒饭还是虾仁炒饭')
    assert value['scenario'] is None
    assert {s['id'] for s in value['scenario_candidates']}=={'fried_rice','shrimp_fried_rice'}
    assert compile('番茄炒蛋和水果沙拉都要')['scenario'] is None
