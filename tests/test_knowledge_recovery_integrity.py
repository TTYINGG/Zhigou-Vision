import json
import pytest
from fastapi.testclient import TestClient
from zhigou.api.app import create_app
from zhigou.domain.knowledge_base import list_documents
from zhigou.domain.purchase_intent import default_scenarios


@pytest.fixture
def env(tmp_path):
    app=create_app(tmp_path/'recovery.db');db=app.extensions['database']
    user=db.register_user('draft_owner','顾客','recovery-pass-123')
    other=db.register_user('draft_other','另一顾客','recovery-pass-123')
    merchant=db.register_user('draft_staff','商家','recovery-pass-123');db.set_user_role(merchant['user']['id'],'merchant')
    merchant=db.authenticate_user('draft_staff','recovery-pass-123')
    with TestClient(app) as client:
        yield app,client,{'user':{'X-User-Token':user['token']},'other':{'X-User-Token':other['token']},'staff':{'X-User-Token':merchant['token']}}


def create(client,headers,purpose='做番茄炒蛋，已有油盐'):
    response=client.post('/api/shopping/task-drafts',headers=headers,json={'purpose':purpose})
    assert response.status_code==201,response.text
    return response.json()['proposal']


def test_current_history_and_saved_incomplete_input_are_owned_and_persist(env):
    app,c,h=env;p=create(c,h['user'])
    assert c.get('/api/shopping/task-drafts/current',headers=h['user']).json()['proposal']['id']==p['id']
    assert c.get('/api/shopping/task-drafts/current',headers=h['other']).json()['proposal'] is None
    response=c.patch(f"/api/shopping/task-drafts/{p['id']}/input",headers=h['user'],json={'expected_revision':p['revision'],'input':{
        'budget_cents':2500,'rows':[{'ingredient_key':'tomato','included':True,'key':None,'unit_code':None,'quantity':None}]}})
    assert response.status_code==200,response.text
    saved=response.json()['proposal'];assert saved['revision']==2 and saved['input']['rows'][0]['quantity'] is None
    with TestClient(create_app(app.extensions['database'].path)) as restarted:
        restored=restarted.get(f"/api/shopping/task-drafts/{p['id']}",headers=h['user']).json()['proposal']
        assert restored['input']==saved['input']
        assert restarted.get(f"/api/shopping/task-drafts/{p['id']}",headers=h['other']).status_code==404
    assert c.get('/api/shopping/task-drafts?status=draft',headers=h['user']).json()['proposals'][0]['has_saved_input']
    assert c.get('/api/shopping/task-drafts?status=draft',headers=h['user']).json()['proposals'][0]['budget_cents']==2500
    assert c.patch(f"/api/shopping/task-drafts/{p['id']}/input",headers=h['user'],json={'expected_revision':1,'input':{'budget_cents':None,'rows':[]}}).json()['error_code']=='STALE_DRAFT'
    assert c.get('/api/shopping/tasks/current',headers=h['user']).json()['task'] is None


def test_archive_cleanup_and_pagination_do_not_touch_cart(env):
    _,c,h=env
    drafts=[create(c,h['user'],f'第{i}次番茄炒蛋') for i in range(4)]
    first=c.get('/api/shopping/task-drafts?limit=2',headers=h['user']).json()
    second=c.get('/api/shopping/task-drafts?limit=2&cursor='+str(first['next_cursor']),headers=h['user']).json()
    assert len(first['proposals'])==len(second['proposals'])==2
    assert not {p['id'] for p in first['proposals']} & {p['id'] for p in second['proposals']}
    p=drafts[-1];path=f"/api/shopping/task-drafts/{p['id']}"
    assert c.delete(path,headers=h['user']).status_code==409
    archived=c.post(path+'/archive',headers=h['user'],json={'expected_revision':1})
    assert archived.status_code==200 and archived.json()['proposal']['status']=='archived'
    assert c.post(path+'/archive',headers=h['user'],json={'expected_revision':1}).status_code==200
    assert c.get('/api/shopping/task-drafts/current',headers=h['user']).json()['proposal']['id']==drafts[-2]['id']
    assert c.delete(path,headers=h['other']).status_code==404
    assert c.delete(path,headers=h['user']).status_code==200
    assert c.get(path,headers=h['user']).status_code==404
    assert c.get('/api/state',headers=h['user']).json()['cart']['item_count']==0


def test_document_versions_and_links_prevent_overwrite_and_orphans(env):
    _,c,h=env
    c.get('/api/admin/knowledge/scenarios',headers=h['staff'])
    docs=c.get('/api/admin/knowledge',headers=h['staff']).json()['documents']
    linked=next(d for d in docs if d['title']=='番茄炒蛋食材清单')
    assert linked['linked_scenarios']
    response=c.request('DELETE',f"/api/admin/knowledge/{linked['id']}",headers=h['staff'],json={'expected_revision':linked['revision']})
    assert response.status_code==409 and response.json()['error_code']=='DOCUMENT_IN_USE'
    created=c.post('/api/admin/knowledge',headers=h['staff'],json={'title':'独立说明','content':'说明文本','source':'测试来源'}).json()
    doc=next(d for d in created['documents'] if d['id']==created['id'])
    path=f"/api/admin/knowledge/{doc['id']}"
    assert c.put(path,headers=h['staff'],json={'title':'修改','content':'内容','source':'来源'}).json()['error_code']=='REVISION_REQUIRED'
    data={'title':'修改','content':'内容','source':'来源','expected_revision':doc['revision']}
    assert c.put(path,headers=h['staff'],json=data).status_code==200
    assert c.put(path,headers=h['staff'],json=data).json()['error_code']=='STALE_DOCUMENT'
    assert c.request('DELETE',path,headers=h['staff'],json={'expected_revision':doc['revision']}).status_code==409


def test_first_document_access_protects_defaults_without_opening_scenarios(env):
    _,c,h=env
    docs=c.get('/api/admin/knowledge',headers=h['staff']).json()['documents']
    doc=next(d for d in docs if d['title']=='番茄炒蛋食材清单')
    assert doc['linked_scenarios']
    response=c.request('DELETE',f"/api/admin/knowledge/{doc['id']}",headers=h['staff'],json={'expected_revision':doc['revision']})
    assert response.status_code==409 and response.json()['error_code']=='DOCUMENT_IN_USE'


def test_health_explains_ingredient_without_supporting_document(env):
    _,c,h=env
    cfg=c.get('/api/admin/knowledge/scenarios',headers=h['staff']).json()
    scene=next(s for s in cfg['scenarios'] if s['id']=='chicken_rice')
    assert any(i['key']=='broccoli' for i in scene['ingredients'])
    assert not any(i['key']=='spinach' for i in scene['ingredients'])
    scene['ingredients'].append({'key':'unknown','title':'不在资料中的测试食材','aliases':[],'groups':[],'role':'optional'})
    assert c.put('/api/admin/knowledge/scenarios',headers=h['staff'],json={'expected_configuration_revision':cfg['configuration_revision'],'scenarios':cfg['scenarios']}).status_code==200
    report=c.get('/api/admin/knowledge/health',headers=h['staff']).json()
    assert any(i['code']=='INGREDIENT_EVIDENCE_GAP' and i['ingredient_key']=='unknown' for i in report['issues'])


def test_unrelated_document_change_does_not_stale_a_selected_recipe(env):
    _,c,h=env;p=create(c,h['user'])
    c.post('/api/admin/knowledge',headers=h['staff'],json={'title':'独立桌面说明','content':'桌面整理资料','source':'测试来源'})
    assert not c.get(f"/api/shopping/task-drafts/{p['id']}",headers=h['user']).json()['proposal']['stale']
    doc=next(d for d in c.get('/api/admin/knowledge',headers=h['staff']).json()['documents'] if d['title']=='番茄炒蛋食材清单')
    updated=c.put(f"/api/admin/knowledge/{doc['id']}",headers=h['staff'],json={**doc,'content':doc['content']+' 新增说明','expected_revision':doc['revision']})
    assert updated.status_code==200
    assert c.get(f"/api/shopping/task-drafts/{p['id']}",headers=h['user']).json()['proposal']['stale']


def test_health_reports_real_missing_verification_and_is_staff_only(env):
    _,c,h=env
    assert c.get('/api/admin/knowledge/health',headers=h['user']).status_code==403
    report=c.get('/api/admin/knowledge/health',headers=h['staff']).json()
    assert report['counts']['documents']==52 and report['counts']['scenarios']==18
    assert report['counts']['verified_supply_rules']==0
    assert any(i['code']=='UNVERIFIED_SUPPLY' for i in report['issues'])
    assert not any(i['code']=='MISSING_DOCUMENT' for i in report['issues'])


def test_default_upgrade_preserves_customizations_and_deleted_legacy_scene(env):
    app,c,h=env;db=app.extensions['database'];docs=list_documents(db)
    legacy=default_scenarios(docs,legacy=True)
    legacy=[s for s in legacy if s['id']!='breakfast']
    next(s for s in legacy if s['id']=='hotpot')['title']='商家自定义火锅'
    with db._connect() as connection:
        connection.execute('INSERT OR REPLACE INTO knowledge_scenario_configuration VALUES(1,7,?)',(json.dumps(legacy,ensure_ascii=False),))
        connection.execute('DELETE FROM knowledge_scenario_seed_versions')
    upgraded=c.get('/api/admin/knowledge/scenarios',headers=h['staff']).json()
    assert upgraded['configuration_revision']==8
    assert next(s for s in upgraded['scenarios'] if s['id']=='hotpot')['title']=='商家自定义火锅'
    assert not any(s['id']=='breakfast' for s in upgraded['scenarios'])
    assert any(s['id']=='fruit_salad' for s in upgraded['scenarios'])
    assert '虾仁炒饭' not in next(s for s in upgraded['scenarios'] if s['id']=='fried_rice')['triggers']
    assert c.get('/api/admin/knowledge/scenarios',headers=h['staff']).json()['configuration_revision']==8
