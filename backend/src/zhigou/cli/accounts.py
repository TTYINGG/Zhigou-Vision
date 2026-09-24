"""Local-only initial administrator creation. No web bootstrap or fixed password."""
import argparse
import getpass
import secrets
from pathlib import Path
from zhigou.infrastructure.database import Database

def bootstrap(database_path):
    db = Database(database_path)
    db.initialize()
    with db._connect() as connection:
        if connection.execute("SELECT 1 FROM users WHERE role='admin' AND active=1").fetchone():
            return None
    username = 'store_admin_' + secrets.token_hex(3)
    password = secrets.token_urlsafe(18)
    result = db.register_user(username, '门店管理员', password)
    db.set_user_role(result['user']['id'], 'admin')
    credential_path = Path(database_path).with_name('.local-admin-' + Path(database_path).stem + '-' + username + '.txt')
    with credential_path.open('x', encoding='utf-8') as output:
        output.write(f'智购视界本机初始化管理员\n数据库：{Path(database_path).resolve()}\n登录页面：http://127.0.0.1:5173/login\n账号：{username}\n密码：{password}\n请妥善保存，不要上传或分享此文件。\n')
    return credential_path

def main():
    parser = argparse.ArgumentParser(description="本机初始化管理员；商户由管理员在网页授权")
    parser.add_argument('--database', default=str(Path.cwd() / 'supermarket_demo.db'))
    parser.add_argument('--username', default='store_admin')
    parser.add_argument('--bootstrap', action='store_true', help='生成随机管理员与本机凭据文件；有管理员时不重复创建')
    args = parser.parse_args()
    if args.bootstrap:
        path = bootstrap(args.database)
        print(f'管理员凭据已写入：{path}' if path else '已有管理员，未修改任何账号')
        return
    db = Database(args.database)
    db.initialize()
    password = getpass.getpass('管理员密码（至少8位）: ')
    if password != getpass.getpass('再次输入密码: '): raise SystemExit('密码不一致')
    result = db.register_user(args.username, '门店管理员', password)
    db.set_user_role(result['user']['id'], 'admin')
    print('管理员已创建，请在 /login 使用账号密码登录。')

if __name__ == '__main__': main()
