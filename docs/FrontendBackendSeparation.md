# Vue 3 + FastAPI 重构说明

更新时间：2026-09-22。维护目录为本仓库 `source`，同级提交压缩包和历史副本没有自动覆盖。

## 启动

已安装依赖的本机直接双击：

| 入口 | 前端 | 后端 | 数据库 |
| --- | --- | --- | --- |
| `start_demo.cmd` | http://127.0.0.1:5173 | http://127.0.0.1:8000 | `supermarket_demo.db`，无硬件演示 |
| `start_competition.cmd` | 同上 | 同上 | `smart_cart.db`，启用串口和视频 |
| `start_fullstack.cmd` | 同上 | 同上 | `smart_cart.db`，不启动硬件 |

保持启动器窗口打开。停止时按 Ctrl+C，或双击 `stop_fullstack.cmd` / `stop_competition.cmd`。停止器向本工作目录的启动器发出退出请求，由启动器停止自己创建的子进程，不按端口结束其他程序。

三个角色使用同一个登录页。已有账号继续使用；数据库没有有效管理员时，启动器调用已有的本地初始化逻辑，将随机管理员凭据写入 `.local-admin-*.txt`。已有管理员和密码不会重置。商家由管理员在“账号与角色”中新建或授权，公开注册只能创建普通用户。

首次安装：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
cd frontend
npm ci
cd ..
.\start_demo.cmd
```

需要 Node.js 22.18+ 或 24.12+；前端依赖已经生成 `package-lock.json`。后端不依赖 Flask；顶层 `requirements.txt` 额外保留 Flask，用于历史入口与回归测试。

独立开发与设备参数：

```powershell
# 后端单独运行（API 文档在 /docs）
.venv\Scripts\python.exe -m backend.main --database supermarket_demo.db --demo

# 另一终端启动前端
cd frontend
npm run dev

# 一键启动真实设备；指定实际串口
.\start_competition.cmd --serial-port COM5

# 演示数据库接真机
.\start_demo.cmd --hardware --serial-port COM5

# 改端口
.\start_demo.cmd --port 8001 --frontend-port 5174
```

使用硬件时，只运行一个后端进程，避免串口、视频端口与设备绑定被多进程争用。微信小程序依然使用原有 `/api/*`、`X-User-Token` 接口，后端地址改为电脑的 8000 端口。局域网访问加 `--host 0.0.0.0`，前端与后端端口需按本机网络配置开放。

## 页面与角色

| 角色 | 登录后的首页 | 功能范围 |
| --- | --- | --- |
| 普通用户 `user` | `/shop/home` 购物首页 | 商品目录、智能导购、门店地图、购物车、购物助手、个人订单与支付、积分兑换、个人设置 |
| 商家 `merchant` | `/manage/home` 经营概览 | 商品、礼品、库存与流水、销售订单、销售分析、会员汇总、经营助手、知识库、RAG 演示、地图与布局模板、设备监控、个人设置 |
| 管理员 `admin` | `/system/home` 管理首页 | 账号统计、账号创建、角色授权、启用/停用和账号详情；同时具有商家经营功能 |

侧栏按“购物服务 / 我的账户”和“门店经营 / 商品与库存 / 门店配置 / 系统管理”分组。每个页面都可从侧栏、首页全部功能或顶部功能搜索进入；订单列表与订单详情具有面包屑和明确的返回链接。手机端通过左上角展开导航，选择功能后自动收起。

商品目录与智能导购可以跳转地图并携带搜索词；购物车结算进入订单详情；支付成功可以进入积分商城；库存与库存流水、知识库与检索演示、地图与商品位置配置提供相互跳转入口。

导航信息统一定义在 `frontend/src/navigation.js`，同时驱动路由、侧栏、首页入口、功能搜索和面包屑。新增页面需要在此登记，避免出现没有入口的页面。

旧网页地址 `/guide`、`/map`、`/map/edit`、`/knowledge`、`/demo/rag`、`/admin`、`/demo` 在 Vue 内提供跳转。越权地址返回当前角色首页；不存在的地址显示可返回首页的 404 页面。未登录访问详情时会先登录，再返回有权限的原页面。

## 代码结构

```text
source/
├── frontend/                   Vue 3 独立应用
│   ├── src/api.js              API 客户端、会话和错误提示
│   ├── src/navigation.js       页面、导航和角色配置
│   ├── src/router.js           History 路由、登录与角色守卫
│   ├── src/components/         布局、表格、三维地图、购物助手
│   ├── src/views/              各功能页面
│   ├── src/management.js       商品、礼品、知识库和账号表单配置
│   ├── e2e/                   浏览器业务验收
│   └── nginx.conf.example      生产环境静态前端及 API 代理示例
├── backend/
│   ├── main.py                 独立 Uvicorn 启动入口
│   ├── api.py                  应用工厂、认证、资源生命周期、依赖组装
│   ├── http.py                 ASGI 请求上下文与 JSON/流式响应
│   ├── openapi.py              接口文档、请求示例、Token 认证说明
│   ├── runtime.py             串口、摄像头、购物状态与智能查询服务
│   ├── routers/auth.py         登录、注册、会话和个人资料
│   ├── routers/accounts.py     账号与角色、会员概览
│   ├── routers/shopping.py     购物车、识别事件、个人订单及支付
│   ├── routers/membership.py   积分与礼品兑换
│   ├── routers/inventory.py    商品、礼品、库存与流水
│   ├── routers/operations.py   经营概览、分析、销售订单、设备管理
│   ├── routers/store.py        导购、地图和知识库
│   ├── routers/devices.py      相机、视频控制和流式画面
│   └── routers/assistant.py    购物助手及语音接口兼容
├── database.py                 复用 SQLite 事务业务及密码哈希
├── access_control.py           后端权限矩阵
├── store_map.py                地图校验、版本冲突、商品位置关联
├── knowledge_base.py           知识库与检索服务
├── device/                     保留 K230/CanMV 固件和识别协议
├── wxapp/                      保留原生微信小程序
├── run_fullstack.py            两个进程的启动与停止协调
└── app.py / templates/          历史 Flask 入口，供旧测试和回退使用
```

新后端直接注册 FastAPI/APIRouter 路由，没有挂载 Flask/WSGI 或服务端 HTML 模板。同步数据库和硬件业务在线程池执行；`ContextVar` 为每次请求隔离当前用户，硬件线程继续使用显式绑定的账号。硬件启动与停止由 FastAPI lifespan 管理。

前端和后端是两个进程，开发时由 Vite 代理 `/api` 和商品图片请求。网页使用 HttpOnly 会话 Cookie，真实角色来自后端；后端每次请求再次校验角色。前端隐藏菜单不能替代接口授权。小程序仍可使用 `X-User-Token` 或 Bearer Token。

保留 SQLite 数据格式、账号哈希、订单和积分事务、识别去重、设备绑定、视频流协议、地图并发版本检查。新增 `/api/cart/items/{product_id}/add` 支持目录手动加购，不模拟硬件在线状态。

## 部署

```powershell
cd frontend
npm run build
```

将 `frontend/dist` 作为独立静态站点部署，并参考 `frontend/nginx.conf.example` 配置 History 回退和 API 反向代理。开发服务器不是生产部署入口。反代访问仍使用同一站点的 `/api`；独立跨域部署时通过进程环境变量 `FRONTEND_ORIGINS` 明确配置来源，不能使用通配符替代带凭据的来源白名单。`backend/.env.example` 只是变量示例，不会自动加载。

## 验证与回退

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest tests -q
cd frontend
npm test
npm run build
npx playwright install chromium
npx playwright test
```

浏览器测试使用临时 SQLite 数据库和测试专用账号，不修改现有门店数据。已验证用户隔离、并发加购、前后端角色边界、支付幂等、资料编辑、地图版本冲突、三角色导航、商品编辑、知识库保存、管理员创建商家、移动端导航和独立启动停止。真机串口和摄像头连续运行仍需连接实际设备验收。

历史 `app.py`、`run_demo.py`、`start_competition.ps1`、`stop_competition.ps1` 保留用于回退；它们仍属于 Flask 版本，不是新版默认启动入口。不要同时启动新旧硬件后端。
