# 智购视界 · Zhigou Vision

面向采购目标的可解释规划与核对平台。**3.0 为纯软件版：原生微信小程序 + Vue Web + FastAPI 后端**，共享任务、商品、购物车、订单与门店数据。

顾客流程：采购目的 → 可恢复需求草稿 → 明确数量与预算 → 比较并接受方案 → 地图辅助取货 → 选择 SKU、确认数量 → 差异核对 → 下单与演示支付 → 完整/部分完成结果。

## 能力与边界

| 顾客小程序与 Web | 商家 Web 与小程序维护入口 |
| --- | --- |
| 商品搜索、分类、图片与手动选购 | 商品、价格、销售单位、库存及图片 |
| 知识导购、需求草稿保存与跨端恢复 | 知识文档、采购场景与一致性检查 |
| 预算/数量规划、可解释方案与替代差异 | 核实规格、供给与替代关系及来源 |
| 用户主动标记已取、人工确认购物车数量 | 地图、货架、取货点与通行规则 |
| 任务核对、订单、演示支付、积分兑换 | 订单、库存流水、销售分析与经营助手 |

服务器是金额、库存、需求分配与求解状态的权威。FEASIBLE 不代表全局最优，UNKNOWN 不代表无解。默认单位或份量不能作为实物核实结果。缺少资料时保留草稿，也可从目录直接购物。

2D 通行路径为取货主视图，3D 地图帮助理解货架与层数。起点、到达和取货由用户主动确认，系统不会自动定位。演示布局及未核实通行资料会明确提示。

## 安装与启动

环境：Python 3.12+，Node.js 22.18+ 或项目支持的更新版本。Windows 首次运行 `launcher/setup.bat` 安装依赖；默认数据库和日志保存在本机，不随 Git 提交。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e "./backend[dev]"
npm --prefix frontend ci
```

启动方式：

- `launcher/start-software.bat`：正常软件服务，默认数据库 `smart_cart.db`，监听局域网供手机连接。
- `launcher/start-demo.bat`：填充标明为演示的目录/布局数据，使用独立 `supermarket_demo.db`，走正常购物流程。
- `launcher/start-dev.bat`：本机开发；`launcher/stop.bat` 只停止本启动器管理的进程。

也可分别启动：

```powershell
.venv/Scripts/python.exe -m zhigou.cli.accounts --help
.venv/Scripts/python.exe -m zhigou.cli.server --database smart_cart.db --host 0.0.0.0 --port 8000
# 另开终端，默认 Vite 代理到 127.0.0.1:8000：
npm --prefix frontend run dev -- --host 0.0.0.0
```

全栈启动器会引导首次管理员初始化，凭据仅保存在其提示的本机文件中。管理员创建商家账号，顾客自行注册；没有公共默认管理员密码。手动部署可使用账户 CLI，见其 `--help`。

小程序导入 `wxapp/`，在“门店服务设置”填入 `http://<电脑局域网IP>:8000`。手机与电脑需网络可达，手机的127.0.0.1指向手机自身。正式发布配置合法域名和 HTTPS，详见 [小程序连接说明](docs/wechat-mini-program-setup.md)。

## 升级纯软件版

拉取代码后重新安装后端包、重启后端、构建 Web，并重新编译/预览小程序。3.0删除设备连接、串口、画面、模拟识别和设备监控；无需外接终端、串口驱动或设备环境变量。

原数据库可继续使用；建议先备份。旧未决输入会失效，已确认历史、商品、任务、购物车和订单保留。旧识别字段和历史表仅用于数据兼容。旧硬件客户端访问退役接口会返回410，不能继续写入。具体行为见 [纯软件接口调整](docs/innovation/software-edition-api-contract.md)。

## 会话、数据与外部服务

Web 每个标签页独立登录，通过 `sessionStorage` 中的随机选择标识选择 HttpOnly Cookie；小程序使用 `X-User-Token`。同账号双端共用实际购物车，不同账号隔离购物数据。公用电脑使用后主动退出。

支持 Web Locks 的 localhost/HTTPS 环境可在刷新后保持标签页会话；无法确认会话归属的环境可能要求重新登录。该机制不隔离同源恶意脚本。

订单支付为演示流程，不发生真实扣款。默认商品、知识和布局为软件示例，不代表真实门店库存或实物核实。知识库本地检索可独立运行；外部模型/语音服务按原配置可选使用，不是购物与结构化任务的启动依赖。商品图片上传仍使用 Pillow 校验与重新编码。

## 验证

```powershell
.venv/Scripts/python.exe -m pytest tests -q
node --test tests/*.cjs
npm --prefix frontend test
npm --prefix frontend run build
node scripts/sync_store_model.mjs --check
.venv/Scripts/python.exe -m zhigou.cli.knowledge_quality --output work/knowledge-quality-report.json
# frontend 目录；首次安装浏览器：npx playwright install chromium
npx playwright test
```

浏览器/后端集成测试使用临时数据库；测试名称区分真实 API 与契约 Mock。小程序页面逻辑的真实 API 测试不等于微信真机渲染验收。固定知识回归分数不代表真实用户准确率或省时收益。

目录：`backend/` 后端，`frontend/` Web，`wxapp/` 小程序，`shared/store-model/` 地图共享模型，`tests/` 回归，`docs/innovation/` 契约与交接。修改共享地图模型后使用同步脚本同步小程序副本。

最新交付与复测步骤见 [纯软件改造交接](docs/innovation/software-edition-handoff.md)。历史硬件设计和旧轮次说明仅作为历史资料，现行部署以本页和纯软件契约为准。
