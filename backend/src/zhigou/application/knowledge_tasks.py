"""Owned persistent proposals and atomic confirmation using the original task rules."""
import hashlib
import json
from zhigou.domain.purchase_intent import default_scenarios, compile_purchase_intent
from zhigou.domain.task_inputs import TaskError, canonical, integer, text, boolean, task_input
from zhigou.application.shopping_tasks import now

BRIDGE_VERSION='1.1.0'


class KnowledgeTaskService:
    def __init__(self, tasks):
        self.tasks=tasks
        self.db=tasks.db

    @staticmethod
    def documents(c):
        return [dict(r) for r in c.execute('SELECT * FROM knowledge_documents ORDER BY id')]

    def configuration(self,c):
        row=c.execute('SELECT * FROM knowledge_scenario_configuration WHERE id=1').fetchone()
        if not row:
            c.execute('INSERT INTO knowledge_scenario_configuration VALUES(1,0,?)',(canonical(default_scenarios(self.documents(c))),))
            row=c.execute('SELECT * FROM knowledge_scenario_configuration WHERE id=1').fetchone()
            c.execute('INSERT OR IGNORE INTO knowledge_scenario_seed_versions VALUES(2)')
        elif not c.execute('SELECT 1 FROM knowledge_scenario_seed_versions WHERE version=2').fetchone():
            docs=self.documents(c)
            legacy={s['id']:s for s in default_scenarios(docs,legacy=True)}
            latest={s['id']:s for s in default_scenarios(docs)}
            existing=json.loads(row['payload'])
            updated=[latest.get(s['id'],s) if s==legacy.get(s['id']) else s for s in existing]
            ids={s['id'] for s in existing}
            updated.extend(s for sid,s in latest.items() if sid not in ids and sid not in legacy)
            if updated!=existing:
                c.execute('UPDATE knowledge_scenario_configuration SET revision=revision+1,payload=? WHERE id=1',(canonical(updated),))
            c.execute('INSERT INTO knowledge_scenario_seed_versions VALUES(2)')
            row=c.execute('SELECT * FROM knowledge_scenario_configuration WHERE id=1').fetchone()
        return dict(configuration_revision=row['revision'],scenarios=json.loads(row['payload']))

    @staticmethod
    def validate_scenarios(value,documents):
        if not isinstance(value,list) or len(value)>100: raise TaskError('scenarios 必须为至多100项数组')
        result=[]; seen=set(); docids={d['id'] for d in documents}
        for s in value:
            if not isinstance(s,dict): raise TaskError('场景必须为对象')
            sid=text(s.get('id'),'id',64)
            if sid in seen: raise TaskError('场景ID重复')
            seen.add(sid)
            def strings(v,name,maximum=24):
                if not isinstance(v,list) or len(v)>maximum: raise TaskError(name+' 必须为数组')
                return [text(x,name,100) for x in v]
            docs=s.get('document_ids',[])
            if not isinstance(docs,list) or len(docs)>24 or any(type(x) is not int or x not in docids for x in docs): raise TaskError('关联资料不存在')
            items=s.get('ingredients')
            if not isinstance(items,list) or len(items)>24: raise TaskError('ingredients 必须为至多24项数组')
            keys=set(); clean=[]
            for i in items:
                if not isinstance(i,dict): raise TaskError('食材必须为对象')
                key=text(i.get('key'),'key',64)
                if key in keys: raise TaskError('食材key重复')
                keys.add(key)
                if i.get('role') not in {'required','optional','if_missing'}: raise TaskError('食材role无效')
                clean.append(dict(key=key,title=text(i.get('title'),'title',100),aliases=strings(i.get('aliases',[]),'aliases'),groups=strings(i.get('groups',[]),'groups'),role=i['role']))
            result.append(dict(id=sid,title=text(s.get('title'),'title',100),triggers=strings(s.get('triggers',[]),'triggers'),document_ids=sorted(set(docs)),ingredients=clean,active=boolean(s.get('active'),'active')))
        return result

    def scenarios(self,data=None):
        with self.db._connect() as c:
            c.execute('BEGIN IMMEDIATE')
            config=self.configuration(c)
            if data is not None:
                if integer(data.get('expected_configuration_revision'),'expected_configuration_revision',0,2**53-1)!=config['configuration_revision']:
                    raise TaskError('场景配置已变化，请刷新','STALE_CONFIGURATION',409)
                values=self.validate_scenarios(data.get('scenarios'),self.documents(c))
                c.execute('UPDATE knowledge_scenario_configuration SET revision=revision+1,payload=? WHERE id=1',(canonical(values),))
                config=self.configuration(c)
            return dict(bridge_version=BRIDGE_VERSION,**config)

    def context(self,c):
        docs=self.documents(c); config=self.configuration(c)
        products,rules,_,catalog=self.tasks.catalog(c)
        fingerprint=hashlib.sha256(canonical([docs,config]).encode()).hexdigest()
        return products,rules,docs,config['scenarios'],catalog,fingerprint

    @staticmethod
    def stamp(documents,scenarios,summary):
        scene=next((s for s in scenarios if summary and s['id']==summary['id']),None)
        linked=[{k:d[k] for k in ('id','title','content','source')} for d in documents if scene and d['id'] in scene['document_ids']]
        data=['semantic-v2',scene,linked] if summary else ['semantic-v2',scenarios,documents]
        return hashlib.sha256(canonical(data).encode()).hexdigest()

    @staticmethod
    def row(c,uid,did):
        row=c.execute('SELECT * FROM knowledge_task_drafts WHERE id=? AND user_id=?',(did,uid)).fetchone()
        if row is None: raise TaskError('草稿不存在','DRAFT_NOT_FOUND',404)
        return row

    @staticmethod
    def proposal(row):
        return {**json.loads(row['payload']),'id':row['id'],'revision':row['revision'],'status':row['status'],'task_id':row['task_id'],
                'input':json.loads(row['input_payload']) or None,'created_at':row['created_at'],'updated_at':row['updated_at']}

    def read_proposal(self,c,row):
        p=self.proposal(row)
        *_,docs,scenes,catalog,_fingerprint=self.context(c)
        reasons=[]
        if row['status']=='draft':
            if catalog!=p['catalog_fingerprint']:reasons.append('商品或供给资料已更新')
            if self.stamp(docs,scenes,p['scenario'])!=p['knowledge_fingerprint']:reasons.append('相关知识或场景已更新')
        return {**p,'stale':bool(reasons),'stale_reasons':reasons}

    def create(self,uid,data):
        purpose=text(data.get('purpose'),'purpose',500)
        overrides={}
        for name in ('owned_ingredient_keys','excluded_ingredient_keys'):
            value=data.get(name,[])
            if not isinstance(value,list) or len(value)>24: raise TaskError(name+' 必须为数组')
            overrides[name]=[text(v,name,64) for v in value]
        if data.get('scenario_id') is not None: overrides['scenario_id']=text(data['scenario_id'],'scenario_id',64)
        with self.db._connect() as c:
            c.execute('BEGIN IMMEDIATE')
            products,rules,docs,scenes,catalog,knowledge=self.context(c)
            if overrides.get('scenario_id') and not any(s['id']==overrides['scenario_id'] and s['active'] for s in scenes): raise TaskError('场景不存在','SCENARIO_NOT_FOUND',404)
            p=compile_purchase_intent(purpose,products,rules,docs,scenes,overrides)
            p.update(catalog_fingerprint=catalog,knowledge_fingerprint=self.stamp(docs,scenes,p['scenario']),overrides={k:overrides.get(k,[]) for k in ('owned_ingredient_keys','excluded_ingredient_keys')})
            timestamp=now()
            did=c.execute('INSERT INTO knowledge_task_drafts(user_id,payload,created_at,updated_at) VALUES(?,?,?,?)',(uid,canonical(p),timestamp,timestamp)).lastrowid
            return dict(bridge_version=BRIDGE_VERSION,proposal=self.read_proposal(c,self.row(c,uid,did))),201

    def get(self,uid,did):
        with self.db._connect() as c:
            return dict(bridge_version=BRIDGE_VERSION,proposal=self.read_proposal(c,self.row(c,uid,did)))

    def current(self,uid):
        with self.db._connect() as c:
            row=c.execute("SELECT * FROM knowledge_task_drafts WHERE user_id=? AND status='draft' ORDER BY id DESC LIMIT 1",(uid,)).fetchone()
            return dict(bridge_version=BRIDGE_VERSION,proposal=self.read_proposal(c,row) if row else None)

    def history(self,uid,cursor,limit,status='draft'):
        if status not in {'draft','confirmed','archived','all'}:raise TaskError('草稿筛选状态无效')
        with self.db._connect() as c:
            rows=c.execute('SELECT * FROM knowledge_task_drafts WHERE user_id=? AND (?=0 OR id<?) AND (?=\'all\' OR status=?) ORDER BY id DESC LIMIT ?',
                           (uid,cursor,cursor,status,status,limit+1)).fetchall()
            summaries=[]
            for row in rows[:limit]:
                p=self.proposal(row)
                summaries.append({k:p[k] for k in ('id','revision','status','task_id','purpose','scenario','budget_cents','created_at','updated_at')})
                summaries[-1]['has_saved_input']=p['input'] is not None
                if p['input'] is not None:summaries[-1]['budget_cents']=p['input']['budget_cents']
            return dict(bridge_version=BRIDGE_VERSION,proposals=summaries,next_cursor=rows[limit-1]['id'] if len(rows)>limit else None)

    def save_input(self,uid,did,data):
        with self.db._connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=self.row(c,uid,did);p=self.proposal(row)
            if p['status']!='draft':raise TaskError('只有未确认草稿可以保存输入','INVALID_STATE',409)
            if integer(data.get('expected_revision'),'expected_revision',1,2**53-1)!=p['revision']:raise TaskError('另一端已更新草稿，请重新读取','STALE_DRAFT',409)
            value=data.get('input')
            if not isinstance(value,dict):raise TaskError('input 必须为对象')
            budget=value.get('budget_cents')
            if budget is not None:budget=integer(budget,'budget_cents',0,10**9)
            rows=value.get('rows')
            if not isinstance(rows,list) or len(rows)>24:raise TaskError('rows 必须为至多24行数组')
            clean=[];seen=set()
            for r in rows:
                if not isinstance(r,dict):raise TaskError('输入行必须为对象')
                key=text(r.get('ingredient_key'),'ingredient_key',64)
                ingredient=next((i for i in p['ingredients'] if i['key']==key and i['state'] in {'needed','optional'}),None)
                if key in seen or ingredient is None:raise TaskError('输入食材不属于该草稿')
                seen.add(key);included=boolean(r.get('included'),'included')
                if ingredient['state']=='needed' and not included:raise TaskError('必需需求不能在保存时移除')
                binding_key=r.get('key');unit_code=r.get('unit_code')
                if binding_key is not None or unit_code is not None:
                    if not any(b['key']==binding_key and b['unit_code']==unit_code for b in ingredient['bindings']):raise TaskError('保存单位不属于草稿核实绑定','INVALID_BINDING')
                quantity=r.get('quantity')
                if quantity is not None:quantity=integer(quantity,'quantity',1,10000)
                clean.append(dict(ingredient_key=key,included=included,key=binding_key,unit_code=unit_code,quantity=quantity))
            c.execute('UPDATE knowledge_task_drafts SET input_payload=?,revision=revision+1,updated_at=? WHERE id=?',(canonical(dict(budget_cents=budget,rows=clean)),now(),did))
            return dict(bridge_version=BRIDGE_VERSION,proposal=self.read_proposal(c,self.row(c,uid,did)))

    def archive(self,uid,did,data):
        with self.db._connect() as c:
            c.execute('BEGIN IMMEDIATE');row=self.row(c,uid,did)
            if row['status']=='archived':return dict(bridge_version=BRIDGE_VERSION,proposal=self.read_proposal(c,row))
            if integer(data.get('expected_revision'),'expected_revision',1,2**53-1)!=row['revision']:raise TaskError('草稿已更新，请重新读取','STALE_DRAFT',409)
            c.execute("UPDATE knowledge_task_drafts SET status='archived',revision=revision+1,updated_at=? WHERE id=?",(now(),did))
            return dict(bridge_version=BRIDGE_VERSION,proposal=self.read_proposal(c,self.row(c,uid,did)))

    def remove(self,uid,did):
        with self.db._connect() as c:
            c.execute('BEGIN IMMEDIATE');row=self.row(c,uid,did)
            if row['status']!='archived' or row['task_id'] is not None:raise TaskError('仅可清理已归档且未确认的草稿','INVALID_STATE',409)
            c.execute('DELETE FROM knowledge_task_drafts WHERE id=? AND user_id=?',(did,uid))
            return dict(bridge_version=BRIDGE_VERSION,ok=True)

    def confirm(self,uid,did,data):
        with self.tasks.runtime.lock,self.db._connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=self.row(c,uid,did); p=self.proposal(row)
            replay=self.tasks._replayed(c,uid,f'draft:{did}',data.get('idempotency_key'),data)
            if replay:
                return dict(bridge_version=BRIDGE_VERSION,proposal=p,task=self.tasks.get_task(c,replay['id'],uid)),200
            if row['status']!='draft': raise TaskError('草稿已确认或归档','DRAFT_CONFIRMED' if row['status']=='confirmed' else 'INVALID_STATE',409)
            if integer(data.get('expected_revision'),'expected_revision',1,2**53-1)!=p['revision']: raise TaskError('草稿已变化','STALE_DRAFT',409)
            if data.get('acknowledged') is not True: raise TaskError('必须明确确认采购需求','ACKNOWLEDGEMENT_REQUIRED')
            _,_,docs,scenes,catalog,_=self.context(c)
            knowledge=self.stamp(docs,scenes,p['scenario'])
            if catalog!=p['catalog_fingerprint']: raise TaskError('商品目录已变化，请重新生成草稿','STALE_CATALOG',409)
            if knowledge!=p['knowledge_fingerprint']: raise TaskError('知识资料或场景已变化，请重新生成草稿','STALE_KNOWLEDGE',409)
            if p['scenario'] is None: raise TaskError('请明确选择采购场景','SCENARIO_REQUIRED',409)
            values=task_input(dict(purpose=p['purpose'],budget_cents=data.get('budget_cents'),requirements=data.get('requirements'),excluded_product_ids=[]))
            assigned=set()
            for req in values['requirements']:
                matches=[]
                for ingredient in p['ingredients']:
                    if ingredient['state'] not in {'needed','optional'}: continue
                    for b in ingredient['bindings']:
                        if req['key']==b['key'] and req['unit_code']==b['unit_code'] and req['accepted_product_ids'] and set(req['accepted_product_ids'])<=set(b['product_ids']):
                            matches.append(ingredient)
                if len(matches)!=1: raise TaskError('需求不属于草稿核实供给关系','INVALID_BINDING')
                ingredient=matches[0]
                if ingredient['key'] in assigned: raise TaskError('食材不可重复选择','INVALID_BINDING')
                assigned.add(ingredient['key'])
                if ingredient['state']=='needed' and not req['mandatory']: raise TaskError('必需食材必须保留为必需需求','REQUIRED_INGREDIENT_MISSING')
                if not set(req['preferred_product_ids'])<=set(req['accepted_product_ids']) or (req['locked_product_id'] is not None and req['locked_product_id'] not in req['accepted_product_ids']): raise TaskError('偏好商品必须来自核实候选','INVALID_BINDING')
            if any(i['state']=='needed' and i['key'] not in assigned for i in p['ingredients']): raise TaskError('请确认所有必需食材及核实单位','REQUIRED_INGREDIENT_MISSING')
            if any(i['state']=='blocked_equipment' for i in p['ingredients']): raise TaskError('请先确认烹饪设备','BLOCKED_EQUIPMENT')
            values['excluded_product_ids']=sorted({pid for i in p['ingredients'] if i['state']=='omitted_excluded' for pid in i['candidate_product_ids']})
            if any(set(req['accepted_product_ids']) & set(values['excluded_product_ids']) for req in values['requirements']):
                raise TaskError('核实商品与排除食材冲突，请重新选择供给关系','INVALID_BINDING')
            tid=self.tasks.create_in_transaction(c,uid,values)
            snapshot={k:p[k] for k in ('purpose','scenario','ingredients','evidence','catalog_fingerprint','knowledge_fingerprint')}
            snapshot.update(bridge_version=BRIDGE_VERSION,proposal_id=did,omitted=[i for i in p['ingredients'] if i['state'].startswith('omitted_')])
            c.execute('INSERT INTO task_knowledge_snapshots VALUES(?,?)',(tid,canonical(snapshot)))
            c.execute("UPDATE knowledge_task_drafts SET status='confirmed',revision=revision+1,task_id=?,updated_at=? WHERE id=?",(tid,now(),did))
            self.tasks._save_replay(c,uid,f'draft:{did}',data['idempotency_key'],data,{'id':tid})
            return dict(bridge_version=BRIDGE_VERSION,proposal=self.proposal(self.row(c,uid,did)),task=self.tasks.get_task(c,tid,uid)),201
