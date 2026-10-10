# 智购视界

面向智能超市的前后端分离项目：Vue 3 + Vite 管理网页、FastAPI 服务、SQLite 数据库、原生微信小程序，以及 K230/CanMV 设备程序。**小程序是顾客主要入口，Web 侧重商家管理，并保留购物与导购供演示和测试。** 两端共用 `/api/*` 接口；K230 通过 USB 串口发送心跳、识别事件和 JPEG 画面，WiFi 视频为可选通道。

代码仓库：[TTYINGG/Zhigou-Vision](https://github.com/TTYINGG/Zhigou-Vision)。

## 当前功能

| 场景 | 功能 |
| --- | --- |
| 顾客小程序 | 商品搜索与图片、门店找货、设备连接与释放、识别自动加购、手动加购、购物车、订单、演示支付、积分兑换 |
| Web 购物台 | 左栏实时画面与设备控制，中栏购物车与结算，右栏可搜索并直接加购的商品列表；窄屏自动换行 |
| 商家管理 | 商品与库存、可选图片上传、地图与货架编辑、商品货架关联、订单、知识资料和经营助手 |
| 管理员 | 账号与角色管理，以及商家管理功能 |
| 设备通信 | USB 独立传输画面与识别事件、可选 WiFi 视频、会话级设备独占、连接诊断 |

## 目录

| 路径 | 用途 |
| --- | --- |
| `frontend/` | Vue 3 + Vite 网页；`src/app`、`src/features`、`src/shared` 分层，`public/images/` 放商品图片 |
| `backend/` | 可安装的 `zhigou` 包；API、业务、基础设施、配置和命令行入口 |
| `wxapp/` | 可独立导入的原生微信小程序 |
| `device/` | K230/CanMV 设备脚本与 WiFi 配置示例 |
| `shared/store-model/` | 网页和小程序共用的门店模型源码 |
| `launcher/` | Windows 一键安装、分模式启动和停止入口 |
| `scripts/` | 本地启停与共享源码同步脚本 |
| `tests/`、`frontend/tests/`、`frontend/e2e/` | 后端、共享代码、小程序与网页测试 |
| `docs/architecture/` | 架构边界与迁移设计 |

## 本地启动（Windows）

需要 Python 3.12、Node.js 22.18+ 或 24.12+。首次双击 `launcher/setup.bat` 安装依赖；启动脚本发现缺少 Python 环境时也会自动调用它。手动安装命令如下：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e 'backend[dev]'
cd frontend
npm ci
cd ..
```

按场景双击一个启动器；具体参数和故障排查见 [启动器说明](launcher/README.md)。不要同时启动两个硬件后端：

| 场景 | 命令 | 数据库 |
| --- | --- | --- |
| 无硬件演示 | `.\launcher\start-demo.bat` | `supermarket_demo.db` |
| 无硬件开发 | `.\launcher\start-dev.bat` | `smart_cart.db` |
| K230 真机 | `.\launcher\start-hardware-com5.bat` | `smart_cart.db`，串口固定 COM5 |

网页在 <http://127.0.0.1:5173>，API 和交互文档在 <http://127.0.0.1:8000/docs>。启动器首次为指定数据库生成管理员账号，凭据写在数据库所在目录被 Git 忽略的 `.local-admin-*.txt` 文件。公开注册只创建普通用户，商家账号由管理员授权。关闭启动器窗口时按 Ctrl+C，或双击 `launcher/stop.bat`。

单独开发后端：

```powershell
.\.venv\Scripts\python.exe -m zhigou.cli.server --database supermarket_demo.db --demo
```

另一终端在 `frontend/` 运行 `npm run dev`。演示和硬件启动器已默认允许同一局域网的手机访问；单独开发模式需增加 `--host 0.0.0.0`。小程序的服务器地址设置为 `http://<电脑局域网IP>:8000`。网络和设备步骤见 [小程序设置](docs/wechat-mini-program-setup.md) 与 [K230 视频部署](docs/k230-wifi-video-deployment.md)。

## 验证

以下命令从项目根目录执行。依赖安装完成后再运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
node scripts/sync_store_model.mjs --check
$testFiles = Get-ChildItem tests\*.cjs
foreach ($testFile in $testFiles) {
  node $testFile.FullName
  if ($LASTEXITCODE -ne 0) { throw "测试失败：$($testFile.Name)" }
}
cd frontend
npm test
npm run build
npx playwright test
```

Playwright 默认使用自带 Chromium；缺少时先运行 `npx playwright install chromium`。已有本机 Chrome 时，可在 PowerShell 设置 `$env:PLAYWRIGHT_CHANNEL = "chrome"` 后运行 `npx playwright test`。浏览器测试使用临时数据库，不会改动本地门店数据。真机识别、串口和摄像头需要连接 K230 单独验收。

软件修复后的账号切换、付款中离开、地图慢保存和订单分页等场景见 [Web 与小程序验收清单](docs/software-acceptance.md)。小程序登录现在绑定服务器地址；切换服务器会清除当前身份，升级前保存的旧令牌需重新登录一次。

## 客户端定位

### 同一浏览器多账号演示

可以在同一浏览器打开三个普通标签页，分别访问登录页并登录顾客、商家和管理员。每个标签页独立保持身份，刷新不退出；点击“退出”只注销当前会话。页面顶部显示当前账号和角色。检测到新标签页复制了仍打开页面的会话标识时，新标签页会重新分配标识并要求登录。

网页在 `sessionStorage` 中只保存随机会话选择标识，实际登录凭据仍保存在 HttpOnly Cookie 中。普通请求通过 `X-Browser-Session` 选择当前会话，设备画面 URL 中的 `browser_session` 也只是选择标识，不是登录令牌。未登录的新标签页不会继承旧版的共享 Cookie。更新此功能后需重启后端，已有网页首次刷新需要重新登录。

通过 localhost 或 HTTPS 使用支持 Web Locks 的现代浏览器，可在刷新后保持登录，并通过浏览器锁避免复制标签页继承登录。其他环境仍可多标签页独立登录，但整页刷新会要求重新登录，避免复用无法确认归属的会话标识。它隔离登录会话，不隔离同源恶意脚本，也不复制门店数据：同一账号的多个会话仍共用该账号的购物车，不同账号仍共用门店商品、库存和订单管理数据。一台 K230 继续只允许一个会话绑定。关闭标签页不等同于服务端注销，公用电脑上应主动点击“退出”。

微信小程序是顾客在门店的主要入口，覆盖找货、智能识别与手动选购、结算、订单和积分；Vue 网页主要用于商家管理，保留购物和导购页面用于演示与测试。页面职责、当前问题和分阶段重构方案见 [顾客优先的双客户端设计](docs/architecture/customer-first-clients.md)。

商品图片可在商家商品管理中选择上传，也可使用默认图；门店地图通过货架 ID 关联商品，支持货架、冷柜、收银台等组件。数据库升级与小程序新交互见 [商品、地图与小程序设计](docs/architecture/2026-09-catalog-map-miniapp.md)。

## USB 与 WiFi 使用

1. 将 K230 数据 USB 接到运行后端的电脑，确认设备管理器中串口为 **COM5**，并运行设备端主程序。
2. 启动 `launcher/start-hardware-com5.bat`。无需为硬件配置 WiFi，即可接收 USB 画面和识别事件。
3. 微信开发者工具导入 `wxapp/`；连接设置填写 `http://<电脑局域网IP>:8000`。手机仍需能够通过网络访问这台电脑，USB 并非手机直连硬件。
4. 登录后进入购物车，点击连接设备。Web 的普通用户入口为“我的购物车”（`/shop/cart`）；Web 已占用时先在 Web 释放，再由小程序连接。
5. 小程序实时画面会区分“USB 传输中”“WiFi 传输中”和“USB 画面中断”。健康接口成功只说明服务器可访问，设备详情与画面更新状态需单独检查。

`/api/health` 无需登录，可查看串口和画面元数据；购物车和图像接口需要认证。设备按登录会话独占，即使同一账号同时登录 Web 和小程序，也需要释放后切换。服务重启后需重新连接设备。更新小程序源码后，在开发者工具重新编译，真机重新预览。

若启用 WiFi 视频，按 [K230 部署说明](docs/k230-wifi-video-deployment.md) 配置设备私有 WiFi 文件，目标为电脑 IP、TCP 8765。USB 仍承担识别事件传输；WiFi 不可用时使用 USB 画面，实际帧率受串口带宽与图像大小影响。

## 数据与资源

Web 和小程序连接同一个后端、同一个数据库时，共用账号、商品、购物车和订单；两端的登录会话各自独立。演示模式的 `supermarket_demo.db` 与开发/硬件模式的 `smart_cart.db` 是不同数据文件，切换模式不会自动同步账号或订单。

数据库按业务表组织，保留单个 SQLite 文件以维持跨模块事务。商品、货架（`store_shelves`）、商品货架关系（`product_shelf_assignments`）、待定位记录（`product_location_holds`）和商品图片（`product_images`）分表存储。商品缺少有效货架关系时进入待定位处理，而不是伪造位置。已有数据库升级前应先备份，迁移逻辑随服务初始化执行。

商品图片上传可选，文件上限 3 MB，后端校验并重新编码为 WebP；无图时显示默认图片。仓库自带的商品和积分图片位于 `frontend/public/images/`。数据库、日志、本机管理员凭据和设备私有 WiFi 配置由 Git 忽略，本地上传数据应随数据库备份。

## 工程约定

环境变量示例见 `backend/.env.example`；程序不自动读取该文件。配置由 `zhigou.core.settings` 在启动时解析。修改共享门店模型后运行 `node scripts/sync_store_model.mjs` 更新小程序副本，并提交两处变更。网页与小程序均通过 `/api/*` 访问业务数据。部署边界、模块职责和迁移策略见 [工程化设计](docs/architecture/modular-monolith.md)。

## 功能边界

订单支付是演示流程，不连接真实支付渠道。设备使用 YOLOv8 的通用类别标签映射商品，无法区分同一类别下的不同品牌或规格。知识库使用本地检索；配置 `DEEPSEEK_API_KEY` 后可调用外部模型，未配置时可使用本地规则。架构与角色说明见 [前后端架构](docs/FrontendBackendSeparation.md)。
