# 智购任务助手客户端交接

2026-10-14：本文件保留历史交付记录。当前3.0纯软件版已退役硬件能力，现行接口与部署见 [纯软件契约](software-edition-api-contract.md) 和 [最新交接](software-edition-handoff.md)。

2026-10-11：独立“任务竞赛演示”模块已按用户要求删除，旧地址仅跳转正常任务页。以下涉及该模块的条目属于历史交付记录。

本文件保留客户端账号原始交付记录；后续已整合到main并扩展至契约1.0.2，最新接口、交互与验证见 [剩余功能完成交接](shopping-task-completion-handoff.md)。以下“后端未交付/404/尚未联调”为原交付时状态；旧分支无需再次整合。

日期：2026-10-10。状态：**客户端按契约实现与 Mock 验证；任务真实后端联调待交付。** 用户已确认后端后续提供后再整合。本交接不宣称旗舰功能已完成真实双端/真机验收。

## 仓库与契约

- 独立分支：`codex/task-assistant-clients`。
- 独立 worktree：`C:/Users/ASUS/Desktop/智购视界/task-assistant-clients`。
- 基线：`09f001a8fb2a9b816d91158e9b4eab46e4042d3e`。
- 原工作目录 `source` 的后端修改、删除文件和未跟踪 launcher 文件均未搬入或暂存。
- 使用用户在 `C:/Users/ASUS/Desktop/智购视界/md文档` 提供的设计第六至第十部分与 API 契约 v1.0.0。
- 契约 SHA-256：`CA80A17199F912DA2636FDEF212A3227D3B65C5E00134082D759E235CD8A8FFE`。
- 后端契约原文未由客户端账号复制或修改；后端实现与 `shopping-task-backend-handoff.md` 尚未交付。
- **已整合任务后端提交：无。** 不自动合并 main，不改 backend/device/后端测试。

## 页面与流程

| 页面 | 客户端实现 | 验证边界 |
|---|---|---|
| 微信首页 → 智购任务助手 | 创建/恢复、历史、条件编辑、取消/归档、方案接受、用户已取、人工绝对数量、核验轮次、差异、任务结算、订单结果 | Node 契约 Mock；微信编译及真机待验 |
| Web `/shop/task` | 六个步骤视图，恢复服务器当前任务；分页历史及方案；结构化草稿与人数建议；同账号共享车接口 | Mock 浏览器交互通过；真实任务接口当前 404 |
| Web `/manage/task-data` | 规格/单位/来源、类别多 SKU、需求供给与替代、通行规则/取货点/跨层连接 | 全部使用真实 GET/PUT 适配；Mock 验证保存、重读、未持久化失败及保留草稿 |
| Web `/shop/task-demo` | 顾客同一流程、展开技术数据、F/B2/B3 观察记录导出 | 无固定结果；正式演示依赖后端与数据核实 |
| 2D 路线与原 3D 地图 | 服务器坐标逐点绘制、分层/断点分段、旋转缩放、点击拖动区分；3D 货架与层数辅助 | 共享几何与坐标测试；真实寻路/碰撞及门店地图待验 |
| 原购物车/目录/订单/支付 | 任务导航，异步生命周期保护；原订单支付复用；微信支付成功页携带 taskId 获取任务结果 | 现有真实临时后端回归通过；新任务快照结果仅 Mock |

Web 与小程序共用 `wxapp/utils/shopping-task-core.js` 的 v1.0.0 API 与任务 UI 控制器。它不求解、分配需求、判断库存或替代。Web 适配把核心完整路径去掉 `/api` 交给原 `api()`；微信保留完整前缀，复用会话和错误封装。

所有价格由服务器整数分格式化，未知金额显示待核实；任务五种覆盖量分别展示。唯一候选也需用户选择和确认。最近设备图片复用现有认证读取，不作为事件确证帧，没有默认视觉置信度。

接受方案不入车；人工数量使用任务 cart-items 的绝对销售数量并携带原因、版本与幂等键。每次结算重新 reconcile，再明确确认；未决事件、预算/库存/排除冲突不自动绕过。缺项需明确允许部分下单，支付后 result 的部分状态与具体缺项保留。

## 失败与恢复

- 页面退出/账号切换后不应用旧 UI 回调、旧确认框或导航；再次进入重新读取服务器。
- 重复点击不发第二个在途写请求。具有契约幂等能力的操作在本地保存原请求与键；网络结果未知时由用户明确重试原内容，不自动生成新键或重放不同 payload。
- 已确认写入使更早的读响应失效，防止版本回退。
- 进入差异步骤自动取得服务器新核对；下单前再次核对。STALE_TASK/CART/LAYOUT/PLAN、RECONCILE_REQUIRED、ROUND_CLOSED、EVENT_DECIDED 重新读取，不自动重复写。
- 核验轮询每秒请求，停止无效轮次；关闭后从服务器读取事件状态，不在客户端假定已经确认。
- 没有外部 AI 可直接填结构化需求；无设备可全手动；地图失败可看货架清单。未交付任务 API 显示未联调，原购物功能继续可用。

## 启动与检查

本机复用原目录的 Python 虚拟环境，但 `PYTHONPATH` 必须指向本 worktree，避免读到原目录的未提交后端。正式后端启动参数按后端交接文档确认。

```powershell
cd C:/Users/ASUS/Desktop/智购视界/task-assistant-clients
node --test --test-concurrency=1 tests/*.cjs
node scripts/sync_store_model.mjs --check
& 'C:/Users/ASUS/Desktop/智购视界/source/.venv/Scripts/python.exe' -m pytest tests/test_wxapp.py -q
cd frontend
npm ci
npm test
npm run build
$env:PYTHON_BIN='C:/Users/ASUS/Desktop/智购视界/source/.venv/Scripts/python.exe'
$env:PYTHONPATH='C:/Users/ASUS/Desktop/智购视界/task-assistant-clients/backend/src'
npx playwright test
```

Web 日常启动：后端已启动时设置 `API_PROXY_TARGET` 为其真实地址，`npm run dev`。微信导入本 worktree 的 `wxapp`，复用项目配置，在连接设置填写手机可达的门店服务器地址。原 HTTP/HTTPS 域名和会话配置沿用原文档。

修改共享模型后运行 `node scripts/sync_store_model.mjs`，再 `--check`。小程序副本由同步脚本生成，没有独立路线逻辑。

## 实际验证与证据

实际通过：根目录 Node 客户端回归 29 项、小程序 Python 页面检查 37 项、Vue 单元测试 24 项、Playwright 全量 38 项、Vue 生产构建及共享模型同步检查。Playwright 中 7 项为明确标注的新任务契约 Mock，1 项检查真实任务 API 可用性，其余为已有客户端与后端回归（部分场景有拦截）。最后补充进入差异步骤自动核对后，相关 Node 专项 13 项、任务浏览器专项 7 项和生产构建再次通过。

所有 Playwright 使用临时数据库。已有真实后端目录 → 购物车 → 创建订单 → 演示支付 → 积分、账号/订单归属、地图编辑与刷新回归通过。部分旧测试也使用场景拦截，不能把所有浏览器条目一概称为真实端到端。

新任务的创建恢复、修改数量/预算、可行状态、接受不入车、人工确认、事件忽略/关闭、路线展示、过期核对、完整/部分结果、取消订单不恢复购物车及商家持久化反馈，是**明确标记的契约 Mock**。真实任务 API 检查 HTTP 404，真实任务端到端尚未进行。

本地证据：

- `work/shopping-task-contract-mock-partial.png`：带 Mock 横幅的部分完成截图。
- `work/shopping-task-contract-mock-mobile.png`：390px 宽 Web 交互截图，不是微信手机验收。
- `docs/innovation/shopping-task-real-api-evidence.json`：脱敏真实 API 可用性响应。
- Playwright 失败时保留 trace；成功记录和 Mock fixture 可按上述命令复跑。

## 取得后端后必须执行

1. 核对交接指定提交、契约版本和后端测试；在本独立分支整合指定提交，处理自己负责文件的冲突，不覆盖 source 工作区或自动合并 main。
2. 临时库通过商家接口维护真实供给、单位、映射及通行数据，验证 Cookie Web 会话与微信令牌兼容。
3. 两端同账号实际执行：创建 → 数量/预算重规划 → 手动 SKU 或明确标记的后端模拟事件 → 差异修正 → 新核对下单 → 演示支付 → 完整/部分结果；验证另一端同时改车与过期 token。
4. 测试事件唯一确认、重复放入、人工纠错、轮次关闭、断线、后端重启、账号交接及实际路线不可达；不将后端模拟输入称为真实识别。
5. 实际错误按 integration-issues 的请求/响应/顺序/最小测试记录给账号一。取得修复提交后重跑，不在客户端复制后端业务规则。
6. 解决契约缺口后补齐规格、候选原因、库存时点、详细差异、来源回放、顾客需求/单位发现和历史轮次恢复。

## 真机待验收

微信开发者工具编译、基础库兼容、手机触控和画布、合法域名/网络、图片认证和下载、弱网/退出重入、双端共享车；K230 真实类别、多 SKU 实物确认、移出重入、多同类、视频断流、USB/WiFi、设备重启及绑定交接；实测门店旋转障碍、净距、取货点和跨层连接。

未取得微信真机或 K230，本轮不修改设备程序、模型或通信。浏览器和 Node 通过不能替代以上验收。

演示脚本见 `shopping-task-demo.md`；未解决问题见 `shopping-task-integration-issues.md`。准确率、效率和路径改善全部待真实实验，不提供预设百分比。
