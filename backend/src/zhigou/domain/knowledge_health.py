"""Read-only consistency inspection. Issues never synthesize verification rules."""
from zhigou.domain.purchase_intent import compile_purchase_intent


def inspect_knowledge(service):
    with service.db._connect() as c:
        c.execute('BEGIN IMMEDIATE')
        products,rules,docs,scenes,_,_=service.context(c)
        revision=service.configuration(c)['configuration_revision']
    docids={d['id'] for d in docs};linked=set();issues=[];triggers={}
    def issue(code,severity,message,**refs):issues.append(dict(code=code,severity=severity,message=message,**refs))
    for scene in scenes:
        linked.update(scene['document_ids'])
        missing=set(scene['document_ids'])-docids
        if missing:issue('MISSING_DOCUMENT','error','关联知识文档不存在，请重新关联实际资料',scenario_id=scene['id'])
        if not scene['active']:continue
        if not scene['document_ids']:issue('NO_EVIDENCE','warning','场景没有知识依据；模板不等于实物核实',scenario_id=scene['id'])
        if not scene['triggers']:issue('NO_TRIGGER','warning','启用场景没有触发词',scenario_id=scene['id'])
        for trigger in scene['triggers']:triggers.setdefault(trigger,[]).append(scene['id'])
        proposal=compile_purchase_intent(scene['title'],products,rules,docs,[scene],{'scenario_id':scene['id']})
        evidence=' '.join(d['title']+' '+d['content'] for d in docs if d['id'] in scene['document_ids'])
        for ingredient in proposal['ingredients']:
            definition=next(i for i in scene['ingredients'] if i['key']==ingredient['key'])
            if evidence and not any(name in evidence for name in [definition['title'],*definition['aliases']] if len(name)>1):
                issue('INGREDIENT_EVIDENCE_GAP','warning',ingredient['title']+'：关联资料未明确提及，请核对模板依据',scenario_id=scene['id'],ingredient_key=ingredient['key'])
            if not ingredient['candidate_product_ids']:
                issue('NO_CANDIDATE','warning',ingredient['title']+'：没有对应的在售商品，请维护目录或别名',scenario_id=scene['id'],ingredient_key=ingredient['key'])
            elif not ingredient['bindings']:
                issue('UNVERIFIED_SUPPLY','warning',ingredient['title']+'：缺少经核实的供给单位，请维护资料和来源',scenario_id=scene['id'],ingredient_key=ingredient['key'])
            if len(ingredient['bindings'])>1:
                issue('MULTIPLE_UNITS','info',ingredient['title']+'：有多个核实单位，顾客必须主动选择',scenario_id=scene['id'],ingredient_key=ingredient['key'])
    for trigger,ids in triggers.items():
        if len(set(ids))>1:issue('AMBIGUOUS_TRIGGER','warning','多个场景共用触发词“'+trigger+'”，会要求顾客选择')
    for doc in docs:
        if doc['id'] not in linked:issue('RETRIEVAL_ONLY','info','资料目前仅用于检索，未关联采购任务场景',document_id=doc['id'])
    return dict(configuration_revision=revision,counts=dict(documents=len(docs),scenarios=len(scenes),
                active_scenarios=sum(s['active'] for s in scenes),linked_documents=len(linked&docids),verified_supply_rules=sum(bool(r.get('verified')) for r in rules)),issues=issues)
