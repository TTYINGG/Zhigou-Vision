from tests.test_shopping_tasks import env, headers, config_put
from fastapi.testclient import TestClient
from zhigou.api.app import create_app


def test_draft_api_persistence_owner_and_config_cas(env):
    app,c,users=env
    r=c.post('/api/shopping/task-drafts',headers=headers(users),json={'purpose':'番茄炒蛋，已有油盐'})
    assert r.status_code==201, r.text
    p=r.json()['proposal']
    assert c.get('/api/shopping/task-drafts/'+str(p['id']),headers=headers(users,'merchant')).status_code==404
    assert c.get('/api/shopping/task-drafts/'+str(p['id']),headers=headers(users)).json()['proposal']==p
    s=c.get('/api/admin/knowledge/scenarios',headers=headers(users,'merchant')).json()
    assert len(s['scenarios'])>=8
    payload={'expected_configuration_revision':s['configuration_revision'],'scenarios':s['scenarios']}
    assert c.put('/api/admin/knowledge/scenarios',headers=headers(users,'merchant'),json=payload).status_code==200
    assert c.put('/api/admin/knowledge/scenarios',headers=headers(users,'merchant'),json=payload).status_code==409


def prepare(env):
    app,c,users=env
    products=app.extensions['database'].list_products()
    p=products[0]
    config_put(c,'/api/admin/shopping/supply-rules',headers=headers(users,'merchant'),json={'rules':[{'product_id':p['id'],'requirement_key':'fruit','title':p['name'],'unit_code':'piece','units_supplied':1,'verified':True,'verification_source':'测试人工核实'}]})
    s=c.get('/api/admin/knowledge/scenarios',headers=headers(users,'merchant')).json()
    scenes=[{'id':'test','title':'测试水果','triggers':['测试水果'],'document_ids':[],'active':True,'ingredients':[{'key':'fruit','title':p['name'],'aliases':[p['name']],'groups':['fruit'],'role':'required'}]}]
    assert c.put('/api/admin/knowledge/scenarios',headers=headers(users,'merchant'),json={'expected_configuration_revision':s['configuration_revision'],'scenarios':scenes}).status_code==200
    draft=c.post('/api/shopping/task-drafts',headers=headers(users),json={'purpose':'测试水果'}).json()['proposal']
    data={'expected_revision':draft['revision'],'idempotency_key':'confirm-test','acknowledged':True,'budget_cents':3000,'requirements':[{'key':'fruit','title':p['name'],'unit_code':'piece','required_quantity':2,'accepted_product_ids':[p['id']]}]}
    return draft,data


def test_confirm_atomic_snapshot_replay_and_required_guard(env):
    app,c,users=env
    p,data=prepare(env)
    path=f"/api/shopping/task-drafts/{p['id']}/confirm"
    assert c.post(path,headers=headers(users),json={**data,'requirements':[]}).status_code==400
    assert c.get('/api/shopping/tasks/current',headers=headers(users)).json()['task'] is None
    r=c.post(path,headers=headers(users),json=data)
    assert r.status_code==201,r.text
    task=r.json()['task']
    assert task['knowledge_context']['proposal_id']==p['id']
    assert c.post(path,headers=headers(users),json=data).json()['task']['id']==task['id']
    assert c.post(path,headers=headers(users),json={**data,'idempotency_key':'other'}).status_code==409


def test_saved_verified_input_confirm_and_archive_keep_snapshot_and_replay(env):
    _,c,users=env
    p,data=prepare(env)
    base=f"/api/shopping/task-drafts/{p['id']}"
    req=data['requirements'][0]
    saved=c.patch(base+'/input',headers=headers(users),json={'expected_revision':p['revision'],'input':{
        'budget_cents':3700,'rows':[{'ingredient_key':'fruit','included':True,'key':req['key'],'unit_code':req['unit_code'],'quantity':4}]}})
    assert saved.status_code==200,saved.text
    data={**data,'expected_revision':saved.json()['proposal']['revision'],'budget_cents':3700,
          'requirements':[{**req,'required_quantity':4}]}
    confirmed=c.post(base+'/confirm',headers=headers(users),json=data)
    assert confirmed.status_code==201,confirmed.text
    task=confirmed.json()['task'];assert task['budget_cents']==3700
    assert task['requirements'][0]['required_quantity']==4
    archived=c.post(base+'/archive',headers=headers(users),json={'expected_revision':confirmed.json()['proposal']['revision']})
    assert archived.status_code==200
    assert c.delete(base,headers=headers(users)).status_code==409
    replay=c.post(base+'/confirm',headers=headers(users),json=data)
    assert replay.status_code==200 and replay.json()['task']['id']==task['id']
    assert replay.json()['task']['knowledge_context']==task['knowledge_context']


def test_stale_catalog_and_acknowledgement_reject_without_task(env):
    app,c,users=env
    p,data=prepare(env)
    path=f"/api/shopping/task-drafts/{p['id']}/confirm"
    assert c.post(path,headers=headers(users),json={**data,'acknowledged':False}).status_code==400
    with app.extensions['database']._connect() as conn:
        conn.execute('UPDATE products SET price_cents=price_cents+1')
    r=c.post(path,headers=headers(users),json=data)
    assert r.status_code==409 and r.json()['error_code']=='STALE_CATALOG'
    assert c.get('/api/shopping/tasks/current',headers=headers(users)).json()['task'] is None


def test_restart_retains_scenario_edits_and_owned_draft(env):
    app,c,users=env
    saved=c.get('/api/admin/knowledge/scenarios',headers=headers(users,'merchant')).json()
    updated=[{**scene,'title':'持久场景'} if scene['id']=='tomato_eggs' else scene for scene in saved['scenarios']]
    response=c.put('/api/admin/knowledge/scenarios',headers=headers(users,'merchant'),json={
        'expected_configuration_revision':saved['configuration_revision'],'scenarios':updated})
    assert response.status_code==200,response.text
    draft=c.post('/api/shopping/task-drafts',headers=headers(users),json={'purpose':'番茄炒蛋'}).json()['proposal']
    with TestClient(create_app(app.extensions['database'].path)) as restarted:
        scenario=restarted.get('/api/admin/knowledge/scenarios',headers=headers(users,'merchant')).json()
        assert next(s for s in scenario['scenarios'] if s['id']=='tomato_eggs')['title']=='持久场景'
        assert scenario['configuration_revision']==saved['configuration_revision']+1
        assert restarted.get(f"/api/shopping/task-drafts/{draft['id']}",headers=headers(users)).json()['proposal']==draft
        assert restarted.get(f"/api/shopping/task-drafts/{draft['id']}",headers=headers(users,'merchant')).status_code==404


def test_knowledge_staleness_wrong_owner_and_explicit_verified_units(env):
    app,c,users=env
    draft,data=prepare(env)
    path=f"/api/shopping/task-drafts/{draft['id']}/confirm"
    assert c.post(path,headers=headers(users,'merchant'),json=data).status_code==404
    unknown={**data,'requirements':[{**data['requirements'][0],'unit_code':'imaginary'}]}
    assert c.post(path,headers=headers(users),json=unknown).status_code==400
    assert c.post(path,headers=headers(users),json={**data,'requirements':[{**data['requirements'][0],'required_quantity':None}]}).status_code==400
    assert c.get('/api/shopping/tasks/current',headers=headers(users)).json()['task'] is None
    saved=c.get('/api/admin/knowledge/scenarios',headers=headers(users,'merchant')).json()
    changed=[{**s,'title':s['title']+'修订'} for s in saved['scenarios']]
    assert c.put('/api/admin/knowledge/scenarios',headers=headers(users,'merchant'),json={
        'expected_configuration_revision':saved['configuration_revision'],'scenarios':changed}).status_code==200
    response=c.post(path,headers=headers(users),json=data)
    assert response.status_code==409 and response.json()['error_code']=='STALE_KNOWLEDGE'
    assert c.get('/api/shopping/tasks/current',headers=headers(users)).json()['task'] is None


def test_active_task_rolls_back_draft_and_replay_survives_catalog_change(env):
    app,c,users=env
    draft,data=prepare(env)
    path=f"/api/shopping/task-drafts/{draft['id']}/confirm"
    original=c.post('/api/shopping/tasks',headers=headers(users),json={
        'purpose':'原任务','requirements':data['requirements'],'idempotency_key':'original-task'})
    assert original.status_code==201,original.text
    rejected=c.post(path,headers=headers(users),json=data)
    assert rejected.status_code==409 and rejected.json()['error_code']=='ACTIVE_TASK_EXISTS'
    assert c.get(f"/api/shopping/task-drafts/{draft['id']}",headers=headers(users)).json()['proposal']['status']=='draft'
    assert c.post(f"/api/shopping/tasks/{original.json()['task']['id']}/cancel",headers=headers(users),json={
        'expected_task_revision':original.json()['task']['task_revision']}).status_code==200
    confirmed=c.post(path,headers=headers(users),json=data)
    assert confirmed.status_code==201,confirmed.text
    task_id=confirmed.json()['task']['id']
    with app.extensions['database']._connect() as conn:
        conn.execute('UPDATE products SET price_cents=price_cents+1')
    replay=c.post(path,headers=headers(users),json=data)
    assert replay.status_code==200 and replay.json()['task']['id']==task_id
    assert c.post(path,headers=headers(users),json={**data,'budget_cents':1}).json()['error_code']=='IDEMPOTENCY_CONFLICT'


def test_shared_sku_owned_vs_explicit_exclusion(env):
    app,c,users=env
    product=app.extensions['database'].list_products()[0]
    with app.extensions['database']._connect() as conn:
        conn.execute('UPDATE products SET name=? WHERE id=?',('Alpha Beta',product['id']))
    rules=[{'product_id':product['id'],'requirement_key':key,'title':title,'unit_code':'piece',
            'units_supplied':1,'verified':True,'verification_source':'人工核实'}
           for key,title in [('alpha','Alpha'),('beta','Beta')]]
    assert config_put(c,'/api/admin/shopping/supply-rules',headers=headers(users,'merchant'),json={'rules':rules}).status_code==200
    config=c.get('/api/admin/knowledge/scenarios',headers=headers(users,'merchant')).json()
    scene={'id':'shared','title':'共享商品','triggers':['共享商品'],'document_ids':[],'active':True,
           'ingredients':[{'key':key,'title':title,'aliases':[title],'groups':[],'role':'required'}
                          for key,title in [('alpha','Alpha'),('beta','Beta')]]}
    assert c.put('/api/admin/knowledge/scenarios',headers=headers(users,'merchant'),json={
        'expected_configuration_revision':config['configuration_revision'],'scenarios':[scene]}).status_code==200
    request={'purpose':'共享商品','owned_ingredient_keys':['beta']}
    draft=c.post('/api/shopping/task-drafts',headers=headers(users),json=request).json()['proposal']
    payload={'expected_revision':draft['revision'],'idempotency_key':'shared-owned','acknowledged':True,
             'budget_cents':None,'requirements':[{'key':'alpha','title':'Alpha','unit_code':'piece',
             'required_quantity':1,'accepted_product_ids':[product['id']]}]}
    path=f"/api/shopping/task-drafts/{draft['id']}/confirm"
    response=c.post(path,headers=headers(users),json=payload)
    assert response.status_code==201,response.text
    assert response.json()['task']['excluded_product_ids']==[]
    # A second user can make the same choice only if beta was owned, not explicitly excluded.
    other=app.extensions['database'].register_user('another-shared-user','user','password-12345')
    other_token=app.extensions['database'].authenticate_user('another-shared-user','password-12345')['token']
    second=c.post('/api/shopping/task-drafts',headers={'X-User-Token':other_token},json={
        'purpose':'共享商品','excluded_ingredient_keys':['beta']}).json()['proposal']
    blocked=c.post(f"/api/shopping/task-drafts/{second['id']}/confirm",headers={'X-User-Token':other_token},json={
        **payload,'expected_revision':second['revision'],'idempotency_key':'shared-excluded'})
    assert blocked.status_code==400 and blocked.json()['error_code']=='INVALID_BINDING'
    assert c.get('/api/shopping/tasks/current',headers={'X-User-Token':other_token}).json()['task'] is None
