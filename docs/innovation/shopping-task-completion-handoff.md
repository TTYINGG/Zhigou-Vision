# 智购任务助手剩余功能完成交接

2026-10-10，当前项目 `D:/githubBase/Zhigou-Vision`，统一使用main。接口契约 **1.0.2 / implemented**。本文件替代旧交接中的“404、拒绝1.0.2、I-002至I-007未扩展”结论；旧文档仍保留为历史交付证据。软件完成范围与现场待验范围分别列明。

## 本轮实际实现

1. **需求与资料发现**：顾客GET task-catalog读取核实需求key/title/unit及上架SKU资料，两端直接选择；包装量不隐式生成供给或人数充分性结论。事件候选包含当时品牌/规格/来源、实际规则匹配与身份提示，历史缺失资料保持未知。
2. **可解释动态建议**：方案记录服务器生成/库存时点、库存快照、实际数量变化及来源；需求修改或恢复发现旧方案失效时，双端串行请求建议，失败保留修改并提供重试。保留已接受历史基准与真实车数量下界；建议需用户接受，不自动改车。旧需求同key改单位时不复用旧数值覆盖。
3. **少走路选品与导航协同**：用户主动确认起点后，在预算/库存/排除/锁定/共享供给约束内比较真实可通行路线，明确最多512数量组合与默认5000ms合作资源期限。保留验证过的可行seed；少走路只返回FEASIBLE而不声称联合全局最优。缺模型/起点明确降级，省钱/偏好与全手动闭环仍可用。
4. **核验历史与状态恢复**：任务轮次按所有权分页；新增/确认/忽略/过期进入持久化变化流，更新游标与事件ID分开，两端按revision替换已有状态，旧页面/轮次响应不覆盖新状态。确认与忽略响应无需增量专用字段；关闭后明确重读增量历史，正确显示expired。
5. **差异与订单结果**：显示实际供给过量、车相对接受方案的金额/SKU差异、可读活动与库存诊断；不把extras或供给过量自动称为浪费。继续复用原核对、同事务订单快照及演示支付，completed/partial取决于支付快照覆盖；取消不复活购物车。
6. **商家并发维护**：单位资料/绑定/供给/替代/导航GET同时返回configuration_revision；PUT事务CAS要求expected_configuration_revision。旧版本409保留草稿并要求重新读取；未核实来源可null，保存草稿不等于完成核实。
7. **技术证据与演示**：两端展示真实方案/规则/版本，独立技术演示页与录制/导出控件已于2026-10-11按用户要求移除，现场直接操作正常业务页面；新增独立价格/共享销售单位枚举工具、实质回归与现场验收协议。原目录、车、订单、支付、积分、设备会话与门店地图回归保留。

成熟CP-SAT、A*和小规模子集DP均诚实使用。自主实现的是约束建模、共享供给分配、版本/事务状态闭环、证据投影及几何业务集成，不将算法库调用称为原创求解器。K230、device代码、模型、USB/WiFi协议及shared/store-model未改。

## 提交与同步

| 提交 | 内容 |
|---|---|
| `9fa9348` | 本轮起点，最初双账号成果已在main |
| `f2a11ae` | 可复跑离线证据、现场验收与实施计划 |
| `a82299c` | 枚举输入别名/缺失商品语义与证据指纹修复 |
| `d4dc663` | 后端1.0.2、迁移/目录/快照/CAS/历史/有界步行选品及测试 |
| `87a05ad` | 小程序/Vue1.0.2、交互、动态建议、历史/CAS/导出及测试 |
| `6fb8469` | 后续优化超时保留实际可行解、精确整数目标、最后组合超时不伪称完整搜索 |
| `d40ef44` | 决策响应、未核实空来源、关闭轮次流兼容；6个真实API回归 |

最终交接/审查归档的文档提交以 `git log -1 -- docs/innovation/shopping-task-completion-handoff.md` 查询，避免文档自引用哈希。统一main，旧分支不再需要cherry-pick。其他电脑先保存自己的未提交文件，再 `git fetch origin`、`git switch main`、`git pull --ff-only origin main`；不能强行覆盖分叉或本地资料。

本机原有三个未跟踪设计/Prompt文件保持原样，未纳入本轮提交。生成JSON/截图位于被忽略的work，跨电脑需自行复跑，不依赖这些文件启动系统。

代码和本交接首版已在ba45780推送origin/main，核对本地/远端差异0/0且分支只有main；此发布记录再以独立文档提交同步。最终HEAD以git log为准。

## 启动、依赖与迁移

沿用单进程FastAPI、同一SQLite文件及原业务语义；OR-Tools固定9.15.6755，本机Python3.12.10。安装与新建演示环境示例（在项目根；开发验证没有执行真实营业库初始化）：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e 'backend[dev]'
.venv/Scripts/python.exe -m zhigou.cli.accounts --database task_assistant_demo.db --bootstrap
.venv/Scripts/python.exe -m zhigou.cli.server --database task_assistant_demo.db --demo --host 0.0.0.0
```

本机bootstrap凭据留本机，不提交或作为交接内容。硬件演示沿用原启动器/CLI hardware模式及连接参数，只运行一个拥有设备的后端。Vue在frontend安装依赖，API_PROXY_TARGET指向后端，`npm run dev`；顾客 `/shop/task`，商家 `/manage/task-data`，演示直接使用正常任务页，不再提供独立演示模块。微信导入当前wxapp，连接设置使用手机可达地址，沿用原认证/域名配置。

启动时initialize_task_schema在同一文件执行幂等增量迁移，保留原user_version=5。本轮新增全局配置版本和事件变化记录/触发器及旧事件回填。旧库存时点/规格/方案输入缺失不会补成“当时真值”；不自动写入已核实供给或导航。已有营业库按原备份流程维护，商家需要核对真实包装和通道资料后才启用相应规则。

## 客户端/第三方调用注意事项

- **配置写入必须升级**：每个GET读内容及真实revision，PUT附expected_configuration_revision；全局CAS可能因另一配置修改返回409，不能自动覆盖重试。原维护写调用缺字段返回400。
- **金额/数量**：人民币整数分；销售单位整数；覆盖量为经核实需求单位。planned、自报picked、当前车confirmed allocation、ordered、paid分别展示，confirmed不是视觉确认全部实物。
- **事件两种流**：不带update_cursor保留旧新增ID流；带update_cursor才必填next_update_cursor/event_revision。decision返回当前事件、任务和车，不含变化序号；恢复/关闭历史使用update_cursor=0并分页。
- **核实来源**：verified=false允许null，true必须非空来源；未知单位不默认一。候选业务匹配不能确证实物品牌/规格；唯一候选仍主动选择。
- **起点与证明**：不得从历史路线、摄像头或画面猜当前位置。路线使用floor_id/x/z米，导航/布局或取货关联变化使旧方案失效；缺跨层连接不画跨层直线。少走路FEASIBLE与截断/启发式边界始终可见。
- **订单**：核对绑定任务/车/资料版本；缺项需明确认可后继续交易。原规则下单不预留库存，支付再次核验/扣减，失败可以取消并重新购物；取消不恢复车。

字段、请求/响应JSON与错误详见 [接口契约](shopping-task-api-contract.md)。其中1.0.2末尾明确本轮类型澄清及客户端影响。

## 实际验证记录

全部业务测试使用临时SQLite，不连接真实设备、不调用外部AI、不读凭据或修改真实门店数据。

| root执行检查 | 实际结果 |
|---|---|
| 完整Python `.venv/Scripts/python.exe -m pytest -q --tb=short` | **494 passed，130.72s，2个已有Starlette/httpx与anyio弃用警告** |
| 根Node `node --test --test-concurrency=1 tests/*.cjs` | **51 passed，0 failed** |
| frontend `npm test` | **24 passed，0 failed** |
| frontend完整 `npx playwright test` | **52 passed，1.4m** |
| frontend `npm run build` | Vite7.3.6生产构建成功 |
| `node scripts/sync_store_model.mjs --check` | 门店模型副本一致 |
| `.venv/Scripts/python.exe -m pip check` | No broken requirements found |
| CRLF-aware diff检查 | 通过，保持原客户端文件行尾约定 |
| 离线实验CLI，9场景各repeat3 | **9/9与独立价格/共享分配枚举一致**，保留实际状态与每次记录 |

独立审查另执行83项Python、36项Node、7项真实临时API浏览器以及9场景repeat1；无新增Critical/Important，3个后端及3个客户端审查问题已复核。详见 [最终独立审查](shopping-task-final-review.md)，不把实施者结果算成审查者执行。

52项浏览器中，14项任务真实API测试不拦截任务接口，其中3项串口输入明确来自合成fixture；另有7项标注CONTRACT MOCK、1项真实可用性及原有回归（部分使用拦截）。不能把52项全部称为无Mock真机端到端。运行期间Vite拒绝越界读取README是既有安全回归的预期行为；NO_COLOR/FORCE_COLOR提示不影响结果。

最终代码变更包含实质失败后修复的回归：后续CP UNKNOWN丢解、大整数目标误固定、末尾路线期限、决策成功但响应被拒收、闭轮旧流字段误判、未核实配置保存成功但客户端误报。原全入口购物车版本、事务回滚、跨会话事件、迁移、支付/取消及独立路线几何验证均在Python回归中。

复跑完整浏览器请在frontend执行，测试自启动临时后端18000及Vite15173，不能复用真实硬件服务：

```powershell
$env:PYTHON_BIN='D:/githubBase/Zhigou-Vision/.venv/Scripts/python.exe'
$env:PYTHONPATH='D:/githubBase/Zhigou-Vision/backend/src'
npx playwright test
```

离线证据在根目录执行：

```powershell
.venv/Scripts/python.exe scripts/shopping_task_experiment.py --input tests/fixtures/shopping-task-experiment.json --output work/shopping-task-algorithm-evidence.json --repeat 3
```

本次输出source_commit=d40ef44、working_tree_dirty=true（保留用户文件和待提交交接文档），同时记录实际runner/planner/input源SHA256和输入指纹；Python3.12.10、OR-Tools9.15.6755。仅证明提供的合成约束场景最低价格/共享单位正确，不证明路线全局最优、部署性能、视觉准确率或购物收益。报告未将FEASIBLE/UNKNOWN算作已证明最优。`docs/innovation/shopping-task-real-api-evidence.json`为最初1.0.1历史快照；新的可用性观察在work，本轮真实闭环依据是测试而非该单个GET。

## 现场待验与交付边界

软件范围已提供完整真实手动闭环与新增双端功能，仍需以下外部验收才能声称竞赛作品整体验收完成：

1. 微信开发者工具实际编译/基础库、手机wx.request/canvas/弱网/后台恢复；浏览器令牌控制器测试不等同于wx.request或真机运行。
2. 固定K230真实类别队列、同件重新入镜、人工SKU确认/忽略、断线/重启/换顾客与最近JPEG。新增浏览器串口fixture仅管理员保护的临时服务器合成输入，走真实runtime与任务API，**不是硬件测试**，生产服务没有该入口。
3. 实物包装核实、门店净距/阻挡/取货点/跨层连接和实际步行；合成地图路线不能声称实际改善。
4. 真实用户B0/B1/B2/B3/F对照和收益/性能测试，按 [现场验收与效果协议](shopping-task-acceptance.md) 记录，未执行结果留空。

K230仍只提供类别/事件ID，没有实物身份、逐次置信度或店内定位；JPEG只作最近参考。不同事件不自动判同件，移出不减购；无设备确认/重传机制，不能保证事件永不丢失。无图像、无AI、无导航均可按手动流程继续；未核实资料不生成默认假换算。演示支付不扣真实款。

30秒/90秒/3分钟展示及严格答辩证据准备见 [演示流程](shopping-task-demo.md) 与现场验收文档。后端实现详细记录归档于 `shopping-task-completion-backend-report.md`，阶段审查历史归档于 `shopping-task-completion-review-history.md`。
