"""Authenticated clients for existing business regression tests.

Uses real database sessions and production guards. Tests that verify anonymous or
role boundaries import app.create_app directly (test_roles_and_mall.py).
Explicit request credentials always take precedence. Legacy business tests that
do not request require_user_auth=True run customer operations as the demo user.
"""
from flask.testing import FlaskClient
from werkzeug.datastructures import Headers
from app import create_app as production_create_app
from access_control import allowed_roles, staff_page
import threading

def create_app(*args, **kwargs):
    customer_session = not kwargs.get('require_user_auth', False)
    app = production_create_app(*args, **kwargs)
    db = app.extensions['cart_runtime'].database
    tokens = {}
    token_lock = threading.Lock()
    def token(role):
        with token_lock:
            return issue_token(role)
    def issue_token(role):
        if role not in tokens:
            if role == 'user':
                with db._connect() as connection: tokens[role] = db._issue_session(connection, 1)['token']
            else:
                found = next((u for u in db.list_users(500) if u['username']=='regression_admin'),None)
                if not found:
                    found = db.register_user('regression_admin','回归测试管理员','Regression-test-47231')['user']
                    db.set_user_role(found['id'],'admin')
                with db._connect() as connection: tokens[role] = db._issue_session(connection, found['id'])['token']
        return tokens[role]
    class BusinessClient(FlaskClient):
        def open(self, *args, **kwargs):
            path = args[0] if args and isinstance(args[0],str) else kwargs.get('path','')
            path = path.split('?')[0]
            supplied = Headers(kwargs.get('headers', {}))
            if not supplied.get('X-User-Token') and not supplied.get('Authorization'):
                role = None
                if staff_page(path) or path.startswith(('/api/admin/','/api/video/','/api/camera/')): role='admin'
                elif path == '/' and customer_session: role='user'
                elif customer_session and allowed_roles(path,kwargs.get('method','GET')) is not None and path.startswith('/api/'): role='user'
                if role: supplied['X-User-Token'] = token(role)
            kwargs['headers']=supplied
            return super().open(*args,**kwargs)
    app.test_client_class=BusinessClient
    return app
