"""Pure, local intent compilation. Names describe candidates; only verified rules bind units."""
import hashlib
import re
from decimal import Decimal
from zhigou.domain.task_inputs import canonical

INGREDIENTS = {
 'tomato':('番茄',['番茄','西红柿'],['vegetable']), 'egg':('鸡蛋',['鸡蛋','蛋'],['protein']),
 'oil':('食用油',['食用油','油','油盐'],['seasoning']), 'salt':('食盐',['食盐','盐','油盐'],['seasoning']),
 'potato':('土豆',['土豆'],['vegetable']), 'pepper':('青椒',['青椒'],['vegetable']),
 'vinegar':('陈醋',['陈醋','醋'],['seasoning']), 'noodles':('面条',['面条','面'],['staple']),
 'rice':('大米',['大米','米饭','米'],['staple']), 'carrot':('胡萝卜',['胡萝卜'],['vegetable']),
 'onion':('洋葱',['洋葱'],['vegetable']), 'shrimp':('虾仁',['虾仁','虾'],['meat']),
 'beef':('牛肉片',['牛肉片','牛肉'],['meat']), 'cabbage':('白菜',['白菜'],['vegetable']),
 'lettuce':('生菜',['生菜'],['vegetable']), 'mushroom':('香菇',['香菇'],['vegetable']),
 'enoki':('金针菇',['金针菇'],['vegetable']), 'tofu':('豆腐',['豆腐'],['protein']),
 'hotpot_base':('火锅底料',['火锅底料'],['seasoning']), 'spinach':('菠菜',['菠菜'],['vegetable']),
 'cucumber':('黄瓜',['黄瓜'],['vegetable']), 'apple':('苹果',['苹果'],['fruit']),
 'banana':('香蕉',['香蕉'],['fruit']), 'orange':('橙子',['橙子'],['fruit']),
 'grape':('葡萄',['葡萄'],['fruit']), 'strawberry':('草莓',['草莓'],['fruit']),
 'bread':('全麦面包',['全麦面包','面包'],['staple']), 'sandwich':('三明治',['三明治'],['staple']),
 'yogurt':('酸奶',['酸奶'],['dairy']), 'milk':('盒装牛奶',['盒装牛奶','牛奶'],['dairy']),
 'corn':('玉米',['玉米'],['vegetable']), 'lotus':('莲藕',['莲藕'],['vegetable']),
 'pumpkin':('南瓜',['南瓜'],['vegetable']), 'chicken':('鸡胸肉',['鸡胸肉','鸡肉'],['meat']),
 'eggplant':('茄子',['茄子'],['vegetable']), 'oats':('燕麦片',['燕麦片','燕麦'],['staple']),
 'broccoli':('西兰花',['西兰花'],['vegetable']),
}


def default_scenarios(documents, legacy=False):
    specs = [
      ('tomato_eggs','番茄炒蛋',['番茄炒蛋','西红柿炒鸡蛋','炒蛋配番茄'],'番茄炒蛋食材清单',['tomato','egg'],['oil','salt']),
      ('sour_potato','酸辣土豆丝',['酸辣土豆丝','青椒土豆丝','青椒炒土豆','土豆丝'],'青椒土豆丝与酸辣土豆丝',['potato'],['pepper','oil','salt','vinegar']),
      ('tomato_egg_noodles','番茄鸡蛋面',['番茄鸡蛋面','番茄鸡蛋汤面','汤面'],'番茄鸡蛋汤面',['noodles','tomato','egg'],['spinach','oil','salt']),
      ('fried_rice','蛋炒饭',['蛋炒饭','虾仁炒饭','炒饭'],'蛋炒饭与虾仁炒饭',['egg'],['rice','carrot','onion','shrimp','oil']),
      ('hotpot','火锅',['火锅'],'火锅荤素食材',[],['beef','cabbage','lettuce','mushroom','enoki','tofu','hotpot_base']),
      ('mushroom_tofu_soup','菌菇豆腐汤',['菌菇汤','菌菇豆腐汤','香菇豆腐汤'],'菌菇豆腐汤',['mushroom','tofu'],['enoki','spinach','salt']),
      ('salad','蔬菜沙拉',['沙拉'],'蔬菜沙拉备料',['lettuce','cucumber','tomato'],[]),
      ('fruit_platter','水果拼盘',['水果拼盘','水果盘'],'水果拼盘与下午茶',[],['apple','banana','orange','grape','strawberry']),
      ('portable','不开火便携食品',['没有锅','没有炉灶','不开火','便携食物'],'宿舍没有锅的便携食品',[],['bread','sandwich','yogurt','banana']),
      ('breakfast','早餐',['早餐','早饭','早八'],['赶早八的早餐方案','早餐面包与蛋奶组合'],[],['bread','sandwich','egg','milk','yogurt','banana']),
    ]
    if not legacy:
        specs[3] = ('fried_rice','蛋炒饭',['蛋炒饭','炒饭'],'蛋炒饭与虾仁炒饭',['egg'],['rice','carrot','onion','oil'])
        specs.extend([
          ('shrimp_fried_rice','虾仁炒饭',['虾仁炒饭'],'蛋炒饭与虾仁炒饭',['shrimp','egg'],['rice','carrot','onion','oil']),
          ('fruit_salad','水果沙拉',['水果沙拉'],'水果拼盘与下午茶',[],['apple','banana','orange','grape','strawberry']),
          ('corn_lotus_soup','玉米莲藕汤',['玉米莲藕汤','玉米汤','莲藕汤'],'玉米莲藕汤',['corn','lotus'],['carrot','salt']),
          ('cucumber_salad','凉拌黄瓜',['凉拌黄瓜','拍黄瓜'],'凉拌黄瓜采购',['cucumber'],['vinegar','salt']),
          ('pumpkin_porridge','南瓜粥',['南瓜粥'],'南瓜粥与燕麦早餐',['pumpkin'],['rice']),
          ('oat_breakfast','燕麦早餐',['燕麦早餐'],'南瓜粥与燕麦早餐',['oats'],['milk','yogurt']),
          ('chicken_rice','鸡肉饭便当',['鸡肉饭','鸡胸肉便当'],'鸡肉饭与上班便当',['chicken'],['rice','carrot','broccoli']),
          ('grilled_vegetables','烤蔬菜',['烤蔬菜','烤玉米'],'烧烤与烤蔬菜备料',[],['corn','eggplant','enoki','pepper']),
        ])
    result=[]
    for sid,title,triggers,doc_title,required,optional in specs:
        items=[]
        for key in required+optional:
            name,aliases,groups=INGREDIENTS[key]
            role='required' if key in required else ('if_missing' if key in {'oil','salt','vinegar','rice'} else 'optional')
            items.append(dict(key=key,title=name,aliases=aliases,groups=groups,role=role))
        titles=doc_title if isinstance(doc_title,list) else [doc_title]
        result.append(dict(id=sid,title=title,triggers=triggers,document_ids=[d['id'] for d in documents if d['title'] in titles],ingredients=items,active=True))
    return result


def _mentions(value, aliases):
    # Single-character aliases describe exact ingredients, never substrings of 蛋糕/面包.
    return any(a in value if len(a)>1 else bool(re.search(r'(?<![\u4e00-\u9fff])'+re.escape(a)+r'(?![\u4e00-\u9fff])',value)) for a in aliases)


_NEGATIVE = re.compile(r'不想做|不想吃|不想要|不需要|不吃|不要|不用(?:再)?买|不必(?:再)?买|无需(?:再)?买|别买|不买|排除')
_OWNED = re.compile(r'已有|家里有|已经有|有了|自备')
_POSITIVE = re.compile(r'(?<!不)想做|准备做|要做|(?<!不)做|想买|购买|(?<!不)买')
_SCOPE_END = re.compile(r'但|不过|却|而|没有|缺少|(?<!不)想做|准备做|要做|(?<!不)做|想买|购买|(?<!不)买')
_PURCHASE = re.compile(r'还想买|还要买|补买|补购|再买|想买|要买|购买|(?<!不)(?<!别)买')


def _scoped_mentions(clauses, marker, aliases, meat=False):
    return bool(scoped_positions(clauses,marker,aliases,meat))


def scoped_positions(clauses,marker,aliases,meat=False):
    positions=[]
    for n,clause in enumerate(clauses):
        for match in marker.finditer(clause):
            tail=clause[match.end():]
            stop=_SCOPE_END.search(tail)
            span=tail[:stop.start()] if stop else tail
            separated=span.replace('和','，').replace('与','，').replace('及','，')
            if _mentions(separated,aliases) or meat and '肉' in span:
                positions.append((n,match.start()))
    return positions


def _scene_mentioned(clauses, trigger):
    for clause in clauses:
        for hit in re.finditer(re.escape(trigger),clause):
            previous=list(_NEGATIVE.finditer(clause,0,hit.start()))+list(_OWNED.finditer(clause,0,hit.start()))
            if not previous or _POSITIVE.search(clause,max(m.end() for m in previous),hit.start()):
                return True
    return False


def matching_scenarios(clauses, scenarios):
    """Prefer specific overlapping triggers; independent dishes stay ambiguous."""
    hits=[]
    for scene in scenarios:
        for n, clause in enumerate(clauses):
            for trigger in scene['triggers']:
                if not _scene_mentioned([clause],trigger):
                    continue
                for hit in re.finditer(re.escape(trigger),clause):
                    hits.append((scene,n,hit.start(),hit.end()))
    kept=[]
    for scene,n,start,end in hits:
        if any(other['id']!=scene['id'] and m==n and a<=start and end<=b and b-a>end-start
               for other,m,a,b in hits):
            continue
        if scene not in kept:
            kept.append(scene)
    return kept


def explicitly_purchased(clauses, aliases):
    # Buying a named ingredient is separate from mentioning a recipe. A later
    # explicit supplement overrides "owned", but never a hard exclusion.
    positions=[]
    for n,clause in enumerate(clauses):
        for match in _PURCHASE.finditer(clause):
            prefix=clause[:match.start()]
            negative=list(_NEGATIVE.finditer(prefix))
            if negative and not re.search(r'但|不过|却|而|还',prefix[negative[-1].end():]):
                continue
            tail=clause[match.end():]
            stop=_SCOPE_END.search(tail)
            span=tail[:stop.start()] if stop else tail
            if _mentions(span.replace('和','，').replace('与','，').replace('及','，'),aliases):
                positions.append((n,match.start()))
    owned=scoped_positions(clauses,_OWNED,aliases)
    return bool(positions) and (not owned or max(positions)>max(owned))


def compile_purchase_intent(purpose, products, rules, documents, scenarios, overrides=None):
    overrides=overrides or {}
    clauses=re.split(r'[，,。；;！!？?]',purpose)
    active=[s for s in scenarios if s.get('active',True)]
    matches=matching_scenarios(clauses,active)
    selected=next((s for s in active if s['id']==overrides.get('scenario_id')),None) if overrides.get('scenario_id') else (matches[0] if len(matches)==1 else None)
    summary=lambda s: {k:s[k] for k in ('id','title','document_ids')}
    budget=re.search(r'(?:预算|不超过|最多)\s*(\d+(?:\.\d{1,2})?)\s*(?:元|块)',purpose)
    people=re.search(r'([一二两三四五六七八九十\d]+)\s*(?:个)?人',purpose)
    ingredients=[]
    for item in (selected['ingredients'] if selected else []):
        aliases=item.get('aliases',[])+[item['title']]
        owned=item['key'] in overrides.get('owned_ingredient_keys',[]) or _scoped_mentions(clauses,_OWNED,aliases)
        excluded=item['key'] in overrides.get('excluded_ingredient_keys',[]) or _scoped_mentions(clauses,_NEGATIVE,aliases,'meat' in item.get('groups',[]))
        wanted=explicitly_purchased(clauses,aliases) and item['key'] not in overrides.get('owned_ingredient_keys',[])
        if wanted: owned=False
        state='omitted_excluded' if excluded else ('omitted_owned' if owned else ('needed' if wanted else ('optional' if item['role']=='optional' else 'needed')))
        if selected['id'] not in {'portable','salad','fruit_platter','fruit_salad','cucumber_salad'} and re.search(r'没有锅|没有炉灶|不开火',purpose) and state not in {'omitted_owned','omitted_excluded'}:
            state='blocked_equipment'
        candidates=[p['id'] for p in products if p.get('active',True) and _mentions(p['name'],[a for a in aliases if len(a)>1] or aliases)]
        groups={}
        for rule in rules:
            if not rule.get('verified') or rule.get('product_id') not in candidates: continue
            if not (rule.get('requirement_key')==item['key'] or _mentions(rule.get('title',''),aliases)): continue
            pair=rule['requirement_key'],rule['unit_code']
            b=groups.setdefault(pair,dict(key=pair[0],title=rule.get('title',item['title']),unit_code=pair[1],product_ids=[],rule_ids=[]))
            b['product_ids'].append(rule['product_id']); b['rule_ids'].append(rule['id'])
        reasons={'omitted_owned':'用户已有，无需重复购买','omitted_excluded':'用户明确排除','blocked_equipment':'缺少烹饪设备，请确认做法','needed':'需要用户确认单位与数量','optional':'可按个人需要主动选择'}
        ingredients.append({**item,'state':state,'reason':reasons[state],'candidate_product_ids':candidates,'bindings':list(groups.values()),'evidence_refs':selected['document_ids'],'quantity':None})
    evidence=[dict(id=d['id'],title=d['title'],source=d.get('source',''),text=d.get('content',d.get('text','')),content_hash=hashlib.sha256(d.get('content',d.get('text','')).encode()).hexdigest()) for d in documents if selected and d['id'] in selected['document_ids']]
    warnings=[]
    if not selected: warnings.append('请明确选择采购场景' if matches else '暂无匹配场景，请明确采购目标或查看商品目录')
    if ('预算' in purpose or '不超过' in purpose or '最多' in purpose) and budget is None: warnings.append('预算金额未识别，请手动确认预算')
    if selected and not evidence: warnings.append('场景缺少关联知识资料，模板不是实物核实')
    if any(i['state']=='needed' and not i['bindings'] for i in ingredients): warnings.append('必需食材缺少核实供给单位，暂不能确认任务')
    return dict(purpose=purpose,budget_cents=int(Decimal(budget[1])*100) if budget else None,people_context=people[0] if people else None,scenario=summary(selected) if selected else None,scenario_candidates=[summary(s) for s in matches],ingredients=ingredients,warnings=warnings,evidence=evidence)
