"""Pure software regression uses real ASGI and temporary SQLite; no device fixtures."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest
from tests.test_shopping_tasks import env,headers,setup_task,post
from zhigou.api.app import create_app
from fastapi.testclient import TestClient


def test_fresh_process_starts_without_serial_or_camera_modules(tmp_path):
    code='''import sys,importlib.abc
class NoHardware(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname=='serial' or fullname.startswith('serial.') or fullname.endswith(('wifi_video','camera_frames')):raise AssertionError(fullname)
sys.meta_path.insert(0,NoHardware())
from zhigou.api.app import create_app
from fastapi.testclient import TestClient
with TestClient(create_app(sys.argv[1])) as c:
 assert c.get('/api/health').json()['edition']=='software'
'''
    r=subprocess.run([sys.executable,'-c',code,str(tmp_path/'fresh.db')],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,r.stderr


@pytest.mark.parametrize('path,method',[
    ('/api/snapshot','POST'),('/api/scan-event','POST'),('/api/cart/device/bind','POST'),
    ('/api/video/stream','GET'),('/api/camera/frame','GET'),('/api/admin/device','GET'),
    ('/api/admin/products/1/recognition-bindings','PUT')])
def test_retired_inputs_cannot_write_or_expose_device_state(env,path,method):
    _,c,u=env
    before=c.get('/api/state',headers=headers(u)).json()['cart']
    r=c.request(method,path,headers=headers(u),json={'items':{'apple':9},'label':'apple','event_id':'retired'})
    assert r.status_code==410 and r.json()['error_code']=='FEATURE_RETIRED'
    state=c.get('/api/state',headers=headers(u)).json()
    assert state['cart']==before
    assert not {'device','camera','video','qr'} & state.keys()


def test_catalog_creation_needs_no_recognition_fields_and_add_uses_exact_sku(env):
    app,c,u=env
    r=c.post('/api/admin/products',headers=headers(u,'merchant'),json={'sku':'PURE-001','name':'纯软件商品','price_cents':789,'stock_quantity':3,'unit':'包'})
    assert r.status_code==201,r.text
    p=r.json()['product']
    assert c.post(f"/api/cart/items/{p['id']}/add",headers=headers(u),json={}).status_code==200
    cart=c.get('/api/state',headers=headers(u)).json()['cart']
    assert cart['items'][0]['product_id']==p['id'] and cart['total_cents']==789
    other=next(p for p in app.extensions['database'].list_products() if p['recognition_mode']=='qr')
    assert c.post(f"/api/cart/items/{other['id']}/add",headers=headers(u),json={}).status_code==200
    assert {i['product_id'] for i in c.get('/api/state',headers=headers(u)).json()['cart']['items']}=={p['id'],other['id']}


def test_manual_round_is_shared_by_same_account_and_old_mode_rejected(env):
    task,_=setup_task(env);app,c,u=env
    r=post(env,f"tasks/{task['id']}/check-rounds",{'expected_task_revision':1,'mode':'device'})
    assert r.status_code==410
    r=post(env,f"tasks/{task['id']}/check-rounds",{'expected_task_revision':1,'mode':'manual'})
    assert r.status_code==200,r.text
    rid=r.json()['round']['id']
    second=app.extensions['database'].authenticate_user('tasks_user','password-12345')
    h={'X-User-Token':second['token']}
    assert c.post(f"/api/shopping/tasks/{task['id']}/check-rounds",headers=h,json={'expected_task_revision':1,'mode':'manual'}).json()['round']['id']==rid
    assert c.post(f'/api/shopping/check-rounds/{rid}/close',headers=headers(u,'merchant'),json={}).status_code==404
    assert c.post(f'/api/shopping/check-rounds/{rid}/close',headers=h,json={}).json()['round']['status']=='closed'


def test_old_rounds_expire_pending_input_preserve_confirmed_evidence_and_cart(env):
    task,p=setup_task(env);app,c,u=env;db=app.extensions['database']
    db.add_catalog_item(p['id'],2,user_id=u['user']['user']['id'])
    with db._connect() as connection:
        rid=connection.execute("INSERT INTO task_check_rounds(task_id,owner_session,mode,started_at) VALUES(?,?,'device','2026-10-01')",(task['id'],hashlib.sha256(u['user']['token'].encode()).hexdigest())).lastrowid
        for status in ['pending','confirmed']:
            connection.execute("INSERT INTO task_check_events(round_id,device_event_id,class_label,source,received_at,status,candidates_json,decision_json) VALUES(?,?,'apple','serial','2026-10-01',?,'[]',?)",(rid,status,status,json.dumps({'action':'confirm','product_id':p['id'],'quantity':2}) if status=='confirmed' else None))
    with TestClient(create_app(db.path)) as restarted:
        events=restarted.get(f'/api/shopping/check-rounds/{rid}/events',headers=headers(u)).json()
        assert events['round']['status']=='closed'
        assert {e['status'] for e in events['events']}=={'expired','confirmed'}
        assert restarted.get('/api/state',headers=headers(u)).json()['cart']['item_count']==2
        latest=restarted.get(f"/api/shopping/tasks/{task['id']}",headers=headers(u)).json()['task']
        assert latest['active_round'] is None
        assert latest['task_revision']==task['task_revision']
