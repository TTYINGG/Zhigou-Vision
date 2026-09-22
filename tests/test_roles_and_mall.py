import pytest
from app import create_app
from database import Database

@pytest.fixture
def store(tmp_path):
    path = tmp_path / 'roles.db'
    app = create_app(path)
    db = Database(path)
    accounts = {}
    for role in ('user', 'merchant', 'admin'):
        result = db.register_user('test_'+role, role, 'Test-only-49382')
        db.set_user_role(result['user']['id'], role)
        result = db.authenticate_user('test_'+role, 'Test-only-49382')
        accounts[role] = result
    return app, db, accounts

def headers(accounts, role): return {'X-User-Token': accounts[role]['token']}

@pytest.mark.parametrize('path', ['/api/admin/products','/api/admin/gifts','/api/admin/knowledge','/api/admin/users','/api/member/summary','/api/state','/api/video/config'])
def test_anonymous_private_endpoints_rejected(store, path):
    app, _, _ = store
    assert app.test_client().get(path).status_code == 401

@pytest.mark.parametrize('path', ['/api/admin/products','/api/admin/gifts','/api/admin/knowledge','/api/admin/overview'])
def test_staff_boundary(store, path):
    app, _, accounts = store
    client = app.test_client()
    assert client.get(path, headers=headers(accounts,'user')).status_code == 403
    assert client.get(path, headers=headers(accounts,'merchant')).status_code == 200
    assert client.get(path, headers=headers(accounts,'admin')).status_code == 200

def test_web_login_cookie_csrf_logout(store):
    app, _, accounts = store
    client = app.test_client()
    assert client.get('/admin').status_code == 302
    response = client.post('/api/auth/login', json={'identifier':'test_merchant','password':'Test-only-49382','browser_session':True})
    assert 'HttpOnly' in response.headers['Set-Cookie'] and 'SameSite=Strict' in response.headers['Set-Cookie']
    assert client.get('/admin').status_code == 200
    assert client.post('/api/admin/gifts', json={}, headers={'Origin':'https://evil.example'}).status_code == 403
    token = response.json['token']
    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/admin/gifts', headers={'X-User-Token':token}).status_code == 401

def test_admin_only_role_assignment_and_revocation(store):
    app, db, accounts = store
    client = app.test_client(); user = accounts['user']['user']['id']
    url = f'/api/admin/users/{user}/role'
    assert client.put(url, json={'role':'admin'}, headers=headers(accounts,'merchant')).status_code == 403
    assert client.put(url, json={'role':'merchant'}, headers=headers(accounts,'admin')).status_code == 200
    assert client.get('/api/auth/me', headers=headers(accounts,'user')).json['user'] is None
    assert db.get_user(user)['role'] == 'merchant'
    assert client.get('/api/admin/users', headers=headers(accounts,'merchant')).status_code == 403
    assert client.get('/api/admin/members/overview', headers=headers(accounts,'merchant')).json['users'] == []


def test_user_management_create_grant_and_private_detail(store):
    app, db, accounts = store
    client = app.test_client()
    payload = {'username': 'managed_customer', 'nickname': '管理测试用户',
               'password': 'Test-only-49382', 'role': 'user', 'phone': '13800138000'}
    for role in ('user', 'merchant'):
        assert client.post('/api/admin/users', json=payload, headers=headers(accounts, role)).status_code == 403
    created = client.post('/api/admin/users', json=payload, headers=headers(accounts, 'admin'))
    assert created.status_code == 201
    user_id = created.json['user']['id']
    session = db.authenticate_user(payload['username'], payload['password'])
    customer_headers = {'X-User-Token': session['token']}
    client.post('/api/snapshot', json={'items': {'apple': 2}}, headers=customer_headers)
    order = db.checkout('managed-order', user_id=user_id)
    detail_url = f'/api/admin/users/{user_id}'
    for role in ('user', 'merchant'):
        assert client.get(detail_url, headers=headers(accounts, role)).status_code == 403
    detail = client.get(detail_url, headers=headers(accounts, 'admin')).json
    assert detail['user']['phone'] == payload['phone']
    assert [item['order_number'] for item in detail['orders']] == [order['order_number']]
    assert 'password_hash' not in detail['user']
    grant = client.put(detail_url + '/role', json={'role': 'merchant'}, headers=headers(accounts, 'admin'))
    assert grant.status_code == 200
    assert client.get('/api/auth/me', headers=customer_headers).json['user'] is None
    renewed = db.authenticate_user(payload['username'], payload['password'])
    assert renewed['user']['role'] == 'merchant'
    assert client.get('/api/admin/products', headers={'X-User-Token': renewed['token']}).status_code == 200

def test_no_registration_profile_or_demo_flag_escalation(store, tmp_path):
    app, _, accounts = store; client=app.test_client()
    assert client.post('/api/auth/register',json={'username':'hacker','nickname':'x','password':'Test-only-49382','role':'admin'}).status_code == 403
    assert client.put('/api/auth/profile',json={'role':'admin','points':999999},headers=headers(accounts,'user')).status_code == 400
    assert client.post('/api/auth/login',json={'nickname':'test_admin'}).status_code == 400
    other=create_app(tmp_path/'no-bypass.db',require_user_auth=False).test_client()
    assert other.get('/api/admin/gifts').status_code == 401
    assert other.get('/api/member/summary').status_code == 401


def test_hardware_binding_routes_serial_to_owner_without_polling_takeover(store):
    from types import SimpleNamespace
    app, db, accounts = store
    app.extensions['serial_reader'] = SimpleNamespace(status=lambda: {'enabled': True})
    runtime = app.extensions['cart_runtime']
    client = app.test_client()
    user_headers = headers(accounts, 'user')
    merchant_headers = headers(accounts, 'merchant')
    event = {'event_id': 'hardware-first', 'label': 'apple'}
    assert runtime.process_scan_event(event)['ignored'] is True
    assert db.get_cart(1)['item_count'] == 0
    assert client.post('/api/cart/device/bind').status_code == 401
    claim = client.post('/api/cart/device/bind', json={}, headers=user_headers)
    assert claim.status_code == 200
    assert claim.json['device']['cart_binding'] == 'mine'
    client.get('/api/state', headers=merchant_headers)
    assert client.post('/api/cart/device/bind', json={}, headers=merchant_headers).status_code == 409
    assert client.post('/api/cart/device/release', json={}, headers=merchant_headers).status_code == 409
    runtime.process_scan_event(event)
    runtime.process_scan_event(event)  # repeated device event must not double-add
    assert db.get_cart(accounts['user']['user']['id'])['item_count'] == 1
    assert db.get_cart(accounts['merchant']['user']['id'])['item_count'] == 0
    assert db.get_cart(1)['item_count'] == 0
    assert client.post('/api/cart/device/release', json={}, headers=user_headers).status_code == 200
    assert runtime.process_scan_event({'event_id': 'released', 'label': 'apple'})['ignored'] is True
    assert client.post('/api/cart/device/bind', json={}, headers=merchant_headers).status_code == 200
    runtime.process_scan_event({'event_id': 'second-shopper', 'label': 'banana'})
    assert db.get_cart(accounts['merchant']['user']['id'])['item_count'] == 1


def test_demo_scan_does_not_require_hardware_or_write_other_cart(store):
    app, db, accounts = store
    client = app.test_client()
    for role in ('user', 'merchant'):
        auth = headers(accounts, role)
        assert client.post('/api/cart/device/bind', json={}, headers=auth).json['error_code'] == 'HARDWARE_DISABLED'
        response = client.post('/api/scan-event', json={'event_id': 'demo-' + role, 'label': 'apple'}, headers=auth)
        assert response.status_code == 200
        assert response.json['cart']['item_count'] == 1
    assert db.get_cart(1)['item_count'] == 0

def test_last_administrator_and_expired_session(store):
    app, db, accounts=store; admin=accounts['admin']['user']['id']
    with pytest.raises(ValueError,match='最后'): db.set_user_role(admin,'user')
    with pytest.raises(ValueError,match='最后'): db.deactivate_user(admin)
    with db._connect() as conn: conn.execute("UPDATE user_sessions SET created_at=datetime('now','-8 days') WHERE token=?",(accounts['user']['token'],))
    assert app.test_client().get('/api/member/summary',headers=headers(accounts,'user')).status_code == 401

def test_gift_listing_toggle_redeem_and_stock_ledger(store):
    app, db, accounts = store; client=app.test_client()
    payload={'gift_code':'new-gift','name':'商户自选礼品','description':'兑换演示','points_cost':10,'stock_quantity':1}
    assert client.post('/api/admin/gifts',json=payload,headers=headers(accounts,'user')).status_code == 403
    response=client.post('/api/admin/gifts',json=payload,headers=headers(accounts,'merchant'));assert response.status_code == 201
    gift=response.json['gift'];id=gift['id'];url=f'/api/admin/gifts/{id}'
    assert id in [g['id'] for g in client.get('/api/gifts').json['gifts']]
    client.post(url+'/disable',headers=headers(accounts,'merchant'))
    assert id not in [g['id'] for g in client.get('/api/gifts').json['gifts']]
    user=accounts['user']['user']['id']
    with db._connect() as conn: conn.execute('UPDATE users SET points=20 WHERE id=?',(user,))
    assert client.post('/api/member/redeem',json={'gift_id':id},headers=headers(accounts,'user')).status_code == 409
    client.post(url+'/enable',headers=headers(accounts,'merchant'))
    assert client.post('/api/member/redeem',json={'gift_id':id},headers=headers(accounts,'user')).status_code == 200
    assert db.get_user(user)['points'] == 10
    assert next(g for g in db.list_gifts() if g['id']==id)['stock_quantity'] == 0
    assert len(db.list_user_redemptions(user)) == 1
    assert client.post('/api/member/redeem',json={'gift_id':id},headers=headers(accounts,'user')).status_code == 409
    assert db.get_user(user)['points'] == 10

def test_two_users_own_cart_and_orders(store):
    app,db,accounts=store
    user2=db.register_user('other_user','other','Test-only-49382')
    a,b=app.test_client(),app.test_client()
    ha=headers(accounts,'user');hb={'X-User-Token':user2['token']}
    assert a.post('/api/snapshot',json={'items':{'apple':2}},headers=ha).status_code == 200
    assert b.get('/api/state',headers=hb).json['cart']['item_count'] == 0
    assert a.get('/api/state',headers=ha).json['cart']['item_count'] == 2
    assert b.post('/api/cart/clear',headers=hb).status_code == 200
    assert a.get('/api/state',headers=ha).json['cart']['item_count'] == 2

def test_concurrent_requests_and_voice_tokens_are_user_scoped(store):
    from concurrent.futures import ThreadPoolExecutor
    app, db, accounts = store
    other = db.register_user('concurrent_user','并发用户','Test-only-49382')
    ids = [accounts['user']['user']['id'], other['user']['id']]
    tokens = [accounts['user']['token'], other['token']]
    db.sync_cart_snapshot({'apple': 2}, user_id=ids[0])
    db.sync_cart_snapshot({'banana': 3}, user_id=ids[1])
    def read(index):
        with app.test_client() as client:
            data=client.get('/api/state',headers={'X-User-Token':tokens[index%2]}).json
            return data['user']['id'], data['cart']['item_count']
    with ThreadPoolExecutor(max_workers=4) as pool:
        for index, result in enumerate(pool.map(read,range(16))):
            assert result == (ids[index%2], [2,3][index%2])
    runtime=app.extensions['cart_runtime']
    with app.test_request_context():
        runtime.set_active_user(ids[0]); token=runtime.create_voice_confirmation('clear_cart')
        runtime.set_active_user(ids[1]); assert runtime.consume_voice_confirmation(token) is None
        runtime.set_active_user(ids[0]); assert runtime.consume_voice_confirmation(token)['user_id'] == ids[0]

def test_administrator_creates_staff_customer_cannot(store):
    app, _, accounts=store; client=app.test_client()
    payload={'username':'new_staff','nickname':'营业员','password':'Test-only-49382','role':'merchant'}
    assert client.post('/api/admin/users',json=payload,headers=headers(accounts,'user')).status_code == 403
    assert client.post('/api/admin/users',json=payload,headers=headers(accounts,'merchant')).status_code == 403
    response=client.post('/api/admin/users',json=payload,headers=headers(accounts,'admin'))
    assert response.status_code == 201 and response.json['user']['role'] == 'merchant'
