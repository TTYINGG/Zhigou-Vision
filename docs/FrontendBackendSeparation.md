# 前后端架构

## 运行关系

```text
浏览器 ── Vue 3 / Vite (5173) ── /api 代理 ── FastAPI (8000) ── SQLite
微信小程序 ────────────────────────────────┘            │
K230 ── USB 串口识别事件 / 可选 WiFi 视频 ────────────────┘
```

Vue 网页使用同站点会话 Cookie，小程序使用 `X-User-Token` 或 Bearer Token。FastAPI 按请求校验身份与角色，网页的导航守卫只是交互层。三个角色为 `user`、`merchant`、`admin`；商家可管理商品、库存和门店，管理员另外管理账号。前端导航定义在 `frontend/src/app/navigation.js`，后端权限矩阵在 `backend/src/zhigou/core/access_control.py`。

FastAPI 入口是 `zhigou.cli.server`，应用工厂是 `zhigou.api.app`，业务路由在 `backend/src/zhigou/api/routes/`。`zhigou.application.runtime` 管理识别事件、串口、视频和购物状态；SQLite 表结构、账号、订单、库存及积分事务在 `zhigou.infrastructure.database`。启动与停止分别由 `scripts/run_fullstack.py` 和 `scripts/stop_fullstack.py` 协调，Windows 入口集中在 `launcher/`。商品图片存放在 `frontend/public/images/`，由网页站点提供；API 不提供旧版 HTML 页面。

网页开发服务器通过 Vite 代理 `/api` 到 8000 端口。生产构建运行 `cd frontend; npm run build`，使用 `frontend/nginx.conf.example` 作为静态站点和 API 反向代理参考。跨域部署时，设置后端进程环境变量 `FRONTEND_ORIGINS` 为允许的前端来源。`backend/.env.example` 仅为配置示例，应用不会自动加载它。配置由 `zhigou.core.settings` 解析；完整目录职责和数据迁移原则见 [工程化设计](architecture/modular-monolith.md)。

## 数据与设备

Demo 使用 `supermarket_demo.db`；真机和普通开发默认使用 `smart_cart.db`。数据库及本地管理员凭据均被 `.gitignore` 忽略。升级现有数据库前先备份，再让新版应用执行初始化迁移。

K230 稳定识别后发送 `scan_event`；后端按事件 ID 去重并写入当前绑定账号的购物车。用户须先在购物车页绑定设备，进程重启后须重新绑定。串口与 WiFi 视频由同一个后端进程管理，运行时不要启动多个硬件后端进程。设备脚本仍部署为开发板 `/sdcard/main.py`，验证步骤见 [K230 视频部署](k230-wifi-video-deployment.md)。

## 测试

根目录 `tests/` 覆盖 FastAPI、数据库、共享服务、协议和小程序；`frontend/tests/` 验证导航，`frontend/e2e/` 验证浏览器业务。运行方式见根目录 [README](../README.md)。
