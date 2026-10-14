# 智购任务助手后端交接

2026-10-14：本文件保留历史交付记录。当前3.0纯软件版已退役硬件能力，现行接口与部署见 [纯软件契约](software-edition-api-contract.md) 和 [最新交接](software-edition-handoff.md)。

历史交付快照（契约1.0.1）。当前代码已整合到 `main` 并扩展至1.0.2；现用启动、配置条件写入、事件增量和最新验证见 [剩余功能完成交接](shopping-task-completion-handoff.md)。下文独立分支、cherry-pick和待双端联调描述仅记录当时状态。

契约 **1.0.1 / implemented**，以 `shopping-task-api-contract.md` 为字段依据。工作区 `D:/githubBase/Zhigou-Vision-backend`，分支 `codex/task-assistant-backend`，基线 `09f001a8fb2a9b816d91158e9b4eab46e4042d3e`。

独立冻结契约提交：`02e4d52`（1.0.0）。实现提交及最终回归证据见文末交付记录。另一账号在自己的 checkout 按契约→实现→交接文档顺序 cherry-pick；若已整合契约，只接后两项。没有自动合并主分支，没有更改 device/frontend/wxapp/shared/store-model，也没有修改真实业务数据库。

## 启动、依赖和迁移

从项目根执行（建议使用全新演示数据库验收）：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e 'backend[dev]'
.venv/Scripts/python.exe -m zhigou.cli.accounts --database task_assistant_demo.db --bootstrap
.venv/Scripts/python.exe -m zhigou.cli.server --database task_assistant_demo.db --demo --host 0.0.0.0
```

管理员初始化是本机工具，只在没有管理员时生成随机账号；凭据文件留在本机，不要提交/共享。以上为交接命令，开发过程没有执行真实数据库初始化。真机沿用原 launcher 或 CLI `--hardware` 及现有串口配置，保持**单进程、一个硬件后端**，不要同时运行两账号硬件进程。

新增依赖为 `ortools==9.15.6755`，支持项目要求的 Python 3.12。不依赖外部大模型。原 requirements 安装方式仍为 editable backend，启动器无需改动。原地图、旧目录、积分、库存、演示订单/支付服务保留。

`create_app` 在同一 SQLite 文件执行 additive `initialize_task_schema`。原 `PRAGMA user_version=5` 不改，功能迁移独立记录于 `shopping_task_schema`，重复初始化幂等。新增表覆盖 tasks/plans/profiles/supply/substitution/bindings/rounds/events/activity/order links/reconciliation/idempotency/cart revisions/navigation/设备消费 receipts。首次仅复制旧合法视觉类别关系；以后商家删除的绑定不会在重启时被重新填充。**不自动填“已核实”的规格/供给/替代/通行资料**。

SQLite cart_items INSERT/UPDATE/DELETE triggers 覆盖目录、语音、快照、识别、减量、二维码与清空的旧入口；价格/active 变化也使涉及的车版本变化。库存、供给、替代及规格资料变化通过目录指纹使方案和核对失效。金额仍为分，原业务销售数量仍为整数销售单位。

## 可用范围及实现模块

| 能力 | 可用入口 / 行为 |
|---|---|
| 创建、草稿、恢复与历史 | preview/create/current/detail/list/PATCH/cancel/archive；每用户一个活动或待支付任务 |
| 采购规划 | plans/replan/list/accept；CP-SAT整数供给与共享分配；真实四种状态、预算反事实、明确偏好及改动最小化 |
| 数量区分 | planned / self-reported picked / 当前车 confirmed allocation / 订单 ordered / 支付 paid；各为需求单位覆盖，绝不以“支付成功”代替完整性 |
| 无硬件闭环 | picked 标记和 cart-items 按 product_id 人工绝对数量修正；reconcile→checkout→旧演示支付→result |
| 多 SKU 核验 | device check-round→既有 serial scan_event 候选队列→confirm/ignore→人工修正；包括唯一候选也人工确认 |
| 会话与纠错 | 事件决策/入车/活动/版本同事务；幂等重放；关闭、释放、退出、带原会话登录切换、会话失效、断线、uptime回退、服务重启使旧轮次失效 |
| 订单闭环 | 核对版本/目录校验、缺项明确认可、预算/排除/库存校验；旧 checkout 阻止绕过；任务需求与分配快照和旧订单同事务 |
| 商家资料 | GET/PUT purchase-profile、recognition-bindings、supply-rules、substitution-rules、store-navigation，全量维护路径已可用 |
| 导航 | 真实 x/z米、旋转障碍、清距、外侧取货点、4邻接A*及整段碰撞检查；明确跨层连接；小规模取货顺序子集DP、>8点明确启发式 |
| 降级 | 无图片仍可文字候选确认；无AI仍可本地草稿/结构化任务；未知位置要求用户起点；未核实导航/缺地图返回不可用，核心购物继续 |

核心文件：`application/shopping_tasks.py` 管事务/状态，`application/task_configuration.py` 管商家证据及路由，`domain/task_inputs.py` 管校验，`domain/task_planner.py` 管成熟求解器模型，`domain/task_navigation.py` 管几何和路径，`infrastructure/task_schema.py` 管迁移，`api/routes/tasks.py` 管接口。原 database 的 checkout/add_vision_item 增加可选内部 connection，保证新逻辑和原数据库方法在同一事务提交；原调用方保持兼容。

## 客户端接入注意事项

1. 先 GET current，恢复已有任务；创建用用户确认的结构化需求。preview 永远是待确认草稿，存在单位歧义时返回 warnings 和空/部分需求，不自行补单位。
2. 商家应先维护经核实的供给关系：一个 `product_id + requirement_key + unit_code` 对应正整数 `units_supplied`。profile 的包装量不会隐式自动生成供给。展示资料来源和 verified 状态，别把演示录入称为模型识别属性。
3. 接受方案不入车。picked 只为用户自报销售数量。人工改量用 cart-items 的绝对数量，并展示活动原因。新 SKU 使用原商品创建接口的唯一兼容 recognition_label，再在 bindings 配真实固件类别；任务模式只按 product_id 写车。
4. 每次写入取最新 task_revision/cart_revision；revision 只要求相等，不能假设 cart_revision 每次恰好+1。遇到 STALE_* 刷新任务与车；有 plan_stale 时重新规划。方案解释提供整数供给、实际库存/价格、规则来源与目录指纹。
5. 替代规则只在用户将 target 显式加入 accepted_product_ids 后生效，不自动放宽硬约束。直接供给优先，替代规则负 rule_id 指向正数维护记录 id，rule_type 可区分证据来源。偏好目标先减少非偏好分配数量再比价；省钱下可选项仅在主目标同分时覆盖。成熟 CP-SAT 不包装为团队原创算法。
6. 真机先在**当前 token 会话**绑定固定设备，再开始 device round。提示顾客移出商品、逐件再放入；设备不提供清空证明。轮次开启后 serial事件不会先加车；事件仅类别证据。manual round 不生成模拟视觉事件，可直接人工数量操作完成购物。
7. events 用内部数字 id 作 decision URL；device_event_id 只是原协议事件字符串。每秒轮询增量游标（id>cursor）；关闭后要刷新 round、清掉过期待确认界面，可 cursor=0 重读历史。确认返回决策和最新task/cart；重复同请求返回当前状态，不二次加购。两条不同 event_id 不能自动认定重复实物。
8. 切账号前明确 release/logout，再新 token 绑定；带旧会话的成功登录会关闭其轮次。另一独立浏览器登录不会抢走现有会话。绑定释放、断线/重启后旧事件 expired，不可确认，新轮次不继承旧队列。
9. 图片只沿用原 camera/video 接口作“最近画面参考”，标接收时刻；本接口 confidence=null / image_alignment=unavailable。不能显示伪造逐次置信度、SKU确证、精确图像对齐或店内定位。
10. 核对后持 token 调任务 checkout。pending事件需确认/忽略/关闭；缺项必须 allow_partial=true。超预算、排除或库存冲突须修改任务/车并重新核对。支付走原 `wechat_demo/alipay_demo`；订单公开 order_number，不含内部整数ID。
11. 支付后 GET result/current/detail 刷新 completed/partial；取消待支付订单后恢复 active，车为空，订单数量不复活。不要自动从取消订单重建购物车。
12. 路线使用原地图坐标，不是画布坐标；用户起点与 floor_id 必填。先读取原 /api/store-map 的 revision，维护同版 navigation。地图缺失 layout_revision=null；无模型时只能显示货架信息/降级原因。用户起点受阻、无取货点、无跨层连接须展示不可达项。演示地图响应明确 warnings。

契约 1.0.1 相比独立提交的 1.0.0 仅补充 `catalog_fingerprint/plan_stale`、方案差异/目标值/解释字段，澄清替代供给与空地图版本，修正旧支付枚举示例；原 URL 与已有必需请求未改变。客户端勿猜字段，直接使用更新后的契约。

## 验证方法和证据

```powershell
.venv/Scripts/python.exe -m pytest tests/test_shopping_tasks.py tests/test_task_planner.py tests/test_task_navigation.py -q
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m pip check
git diff --check
```

所有新增测试使用 pytest tmp_path SQLite；没有读凭据、写真实门店数据或调用外部模型。算法对照不是业务输出固定值：枚举独立组合得到最低价，再比 CP-SAT 多个输入；共享供给测试检查销售单位总消费，预算反事实再求解，UNKNOWN 状态不冒充不可行。几何测试独立旋转回局部坐标，逐段采样验证膨胀障碍；封闭墙/跨层连接与真实商家导航API同时覆盖。

状态回归覆盖：创建/归属/恢复/重启迁移、多SKU候选、原/任务事件跨路径、防重复确认、旧round close重放、新旧会话、释放/退出/断线/设备重启/后端离线时uptime回退；人工修正和事件活动失败回滚、订单链接失败整体回滚、支付快照不随规则变化改写、缺项认可、订单取消不恢复车、支付/取消并发读只推进一次、所有旧购物车入口失效、价格/上下架/规则变更失效、缺地图依然下单。

只读审查复现并修复：旧 round close 误关新轮次、原加购事件再次进入队列、并发 GET 重复生命周期 bump。替代规则和一次性映射迁移也已增加对应回归。

## 待验收项目和实际限制

- **真机与双端联调待验收**：真实串口连续事件、换顾客移出再放入、断线/重连、设备重启和原近期JPEG展示；另一账号需整合提交后验证小程序/Vue。没有宣称已测视觉准确率、端到端延迟或节约时间。
- 软件能拒绝已持久化的旧事件/旧轮次决策，并以观察到的 uptime 回退区分设备 epoch；无法从现有协议证明实物身份、未见过的迟到数据究竟属于谁，也没有设备 ACK/重传保证。不要承诺事件永不丢失。会话切换应先释放并移出商品；异常后以人工数量核对为准。
- 人工维护资料需真实包装/门店核实；未知换算不默认1，未知营养/品牌属性不作推断。演示数据库资料只标演示来源。
- 沿用现有订单库存规则：下单不预留库存，演示支付时再次检查并扣减；支付前库存变化可能失败，允许取消后重新购物。未改这项原业务语义。
- 求解每阶段限3秒，状态如实返回；导航每层最多100000网格点、>8点取货顺序用启发式，不宣称连续空间全局最短或SKU/路线联合最优。当前是正确性验证，更大目录/布局的资源、吞吐及锁等待需实测；核对/响应投影在事务内作一致分配，串口线程本身只入队/旧加购而不跑求解。
- 不依赖当前源码已有客户端页面；后端提供能力与契约，界面和真实双端体验由另一账号交付。

## 交付记录

交付日期：2026-10-10。整合顺序：

1. `02e4d52`：独立接口契约冻结（1.0.0）。
2. `d62a6862d3f297ce6f7dfcafc5c51ae75ebd7504`：完整后端实现、契约1.0.1及后端测试。
3. 本交接文档的提交：通过 `git log --oneline -3` 查询；文档独立提交，便于另一账号取用。

最终执行 `.venv/Scripts/python.exe -m pytest -q --tb=short`，退出码0，**461 passed, 1 warning in 84.67s**。原基线411项，加本功能50项；唯一警告来自Starlette TestClient的httpx弃用提示。新增测试均在临时数据库执行。

`.venv/Scripts/python.exe -m compileall -q backend/src/zhigou`、`.venv/Scripts/python.exe -m pip check`（No broken requirements found）及 `git diff --cached --check` 均退出码0。没有在提交后改动实现代码。保留独立分支及worktree，没有自动合并/推送，也没有进行真机或客户端联调。
