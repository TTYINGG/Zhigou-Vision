"""Independent expected outcomes for bounded software regression, not user accuracy."""
import hashlib
import json
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import gc

from zhigou.domain.purchase_intent import compile_purchase_intent,default_scenarios
from zhigou.domain.shopping_guide import build_shopping_plan

DEFAULT_CASES=Path(__file__).parents[1]/'resources'/'knowledge_quality_cases.json'


def evaluate(cases,products,documents,scenarios):
    results=[];categories=defaultdict(lambda:{'total':0,'passed':0})
    for case in cases:
        catalog=[{**p,'stock_quantity':0 if p['name'] in case.get('out_of_stock',[]) else p['stock_quantity'],
                   'active':False if p['name'] in case.get('inactive',[]) else p['active'],
                   'price_cents':case.get('price_overrides',{}).get(p['name'],p['price_cents'])} for p in products]
        p=compile_purchase_intent(case['query'],catalog,[],documents,scenarios,
                                  {'scenario_id':case['override_scene']} if case.get('override_scene') else None)
        plan=build_shopping_plan(case['query'],catalog,documents=documents,scenarios=scenarios)
        failures=[]
        actual_scene=p['scenario']['id'] if p['scenario'] else None
        if actual_scene!=case['scene']:failures.append({'field':'scene','expected':case['scene'],'actual':actual_scene})
        states={i['key']:i['state'] for i in p['ingredients']};names={i['name'] for i in plan['items']}
        for label,state in [('needed','needed'),('owned','omitted_owned'),('excluded','omitted_excluded'),('blocked','blocked_equipment')]:
            for key in case.get(label,[]):
                if states.get(key)!=state:failures.append({'field':label,'ingredient':key,'expected':state,'actual':states.get(key)})
        if 'candidates' in case and {s['id'] for s in p['scenario_candidates']}!=set(case['candidates']):
            failures.append({'field':'candidates','expected':case['candidates'],'actual':[s['id'] for s in p['scenario_candidates']]})
        for name in case.get('guide_has',[]):
            if name not in names:failures.append({'field':'guide_has','expected':name,'actual':sorted(names)})
        for name in case.get('guide_not',[]):
            if name in names:failures.append({'field':'guide_not','unexpected':name})
        if case.get('guide_empty') and names:failures.append({'field':'guide_empty','actual':sorted(names)})
        if 'budget_cents' in case and p['budget_cents']!=case['budget_cents']:
            failures.append({'field':'budget_cents','expected':case['budget_cents'],'actual':p['budget_cents']})
        if 'evidence' in case and bool(plan['rag']['evidence'])!=case['evidence']:
            failures.append({'field':'evidence','expected':case['evidence'],'actual':bool(plan['rag']['evidence'])})
        if any(i['quantity'] is not None for i in p['ingredients']):failures.append({'field':'inferred_quantity'})
        if plan['total_cents']!=sum(i['price_cents'] for i in plan['items']):failures.append({'field':'server_money'})
        if any(i['id'] not in {p['id'] for p in catalog if p['active'] and p['stock_quantity']>0} for i in plan['items']):failures.append({'field':'availability'})
        categories[case['category']]['total']+=1;categories[case['category']]['passed']+=not failures
        results.append({'id':case['id'],'category':case['category'],'query':case['query'],'passed':not failures,'failures':failures})
    return {'total':len(results),'passed':sum(r['passed'] for r in results),'categories':dict(categories),'results':results}


def run(dataset_path=DEFAULT_CASES):
    from zhigou.infrastructure.database import Database
    from zhigou.domain.store_map import initialize_layout_store
    from zhigou.domain.food_catalog import initialize_demo_foods
    from zhigou.domain.knowledge_base import initialize_knowledge,list_documents
    raw=Path(dataset_path).read_bytes();dataset=json.loads(raw)
    with TemporaryDirectory(prefix='zhigou-quality-',ignore_cleanup_errors=True) as folder:
        db=Database(Path(folder)/'quality.db');db.initialize();initialize_layout_store(db);initialize_demo_foods(db);initialize_knowledge(db)
        docs=list_documents(db);products=db.list_admin_products(False)
        result=evaluate(dataset['cases'],products,docs,default_scenarios(docs))
        del db;gc.collect()
    sources=[Path(__file__).with_name(name).read_bytes() for name in ('purchase_intent.py','shopping_guide.py','knowledge_base.py')]
    return {'captured_at':datetime.now(timezone.utc).isoformat(),'dataset_version':dataset['version'],'dataset_source':dataset['source'],
            'dataset_hash':hashlib.sha256(raw).hexdigest(),'source_hash':hashlib.sha256(b''.join(sources)).hexdigest(),
            'scope':'固定软件回归问题集；未采集真实顾客或硬件样本；不代表用户准确率或体验收益',**result}
