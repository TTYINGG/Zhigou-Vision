# 智购任务助手最终独立审查

2026-10-10。审查基线 `9fa9348`；审查提交 `f2a11ae`、`a82299c`、`d4dc663`、`87a05ad`、最终后端资源修复 `6fb8469` 与最终客户端契约修复 `d40ef44`。本报告由独立只读审查者记录自己的代码审查与执行证据；不以实施者报告代替验证。

## 当前结论

在本轮后端、离线证据及最终双端客户端改动中，**未发现新增 Critical / Important 缺陷**。已知三个后端资源问题与三个客户端契约问题均已独立复核；允许继续本轮软件整合。此结论不代表微信/手机/K230现场竞赛验收完成。

## 审查范围与依据

阅读 `shopping-task-completion-plan.md` 与契约 v1.0.2，并核对实际任务服务、CP-SAT 供给模型、步行选品、导航、配置服务、迁移/事件触发器、路由与权限、离线实验脚本及相关测试。

- CP-SAT 明确来自 OR-Tools。各目标逐阶段证明，FEASIBLE / UNKNOWN 不伪装 OPTIMAL / INFEASIBLE；共享销售单位通过每 SKU 的总分配约束只消耗一次。
- 购物车确认量作为下界，重规划保留历史基准；接受建议不自动改车。预算反事实来自去预算实际求解。
- 方案库存、类别候选与订单分配使用各自历史快照；旧数据缺失时保持未知。同 key 不同单位的历史计划覆盖不发生隐式换算。
- 配置内容与 revision 同读事务；维护写入使用 BEGIN IMMEDIATE 和全局 CAS，异常回滚。历史轮次/事件按任务所有权读取，事件状态变化进入持久化增量。
- 少走路比较经维护障碍/清距/取货点模型的可通行路线，保留可行 seed；数量搜索有组合及整体时间边界，结果仅称 FEASIBLE，不声称联合全局最优。导航变化使已生成方案不可接受。
- 离线 oracle 独立枚举销售单位分配，预先限制组合量；明确只证明最低金额/共享供给，合成资料不被称为现场用户收益。
- 共享客户端明确枚举已适配版本；目录单位来自服务器，候选必须人工选择。恢复与轮询通过身份/页面/读序号丢弃旧响应；状态更新按服务器事件 ID 和变化序号合并。需求修改与失效恢复仅生成建议，失败保留用户修改，接受与改车仍需明确操作。
- 商家维护携带真实 configuration_revision，旧写 409 保留草稿。测试专用串口 fixture 定义仅位于 `tests/serve_fastapi_e2e.py` 的 `__main__` 临时服务器中，使用 TemporaryDirectory 数据库、监听 127.0.0.1；生产 app 不安装此入口。既有权限中间件对该非公开路径默认要求 admin，另校验目标测试顾客 token。

## 已知修复复核

已核对最终三个后端资源修复，并独立运行对应回归：

1. 后续词典序阶段 UNKNOWN 时保留先前真实 CP-SAT 可行解，返回 FEASIBLE。
2. 锁定已证明目标使用整数 `solver.value(objective)`，避免大整数分金额经浮点 objective_value 失真。
3. 最后一个数量组合的导航计算达到整体资源上限时，不再声称 search_complete；保留已验证 seed，并记录 time_limit。

已核对客户端三个最终修复，并独立运行其真实临时 API 回归：

1. decision 响应允许不带 event_revision；若带仍必须整数。确认/忽略成功移除重试意图，购物车不重复写入。
2. 未核实 supply / substitution / navigation 的 verification_source 可 null；verified=true 仍要求非空字符串来源。
3. 旧 ID 新增事件流允许缺 next_update_cursor / event_revision；请求 update_cursor 时继续强制整数类型。关闭轮次后显式用 update_cursor=0 读取过期事件，恢复其真实 source 与状态。

## 独立执行证据

执行环境为仓库 `.venv/Scripts/python.exe`；ASGI 测试 fixture 使用 pytest 临时 SQLite，设备事件仅测试内存模拟，未连接真实硬件。

```powershell
.venv/Scripts/python.exe -m pytest tests/test_task_planner.py tests/test_task_navigation.py tests/test_shopping_tasks.py tests/test_shopping_task_completion.py tests/test_task_completion_limits.py tests/test_shopping_task_experiment.py -q -p no:cacheprovider
```

实测 **83 passed，65.93s**。仅两条测试依赖弃用警告（Starlette/httpx、anyio BlockingPortal），未发现测试失败。

另独立运行 `scripts/shopping_task_experiment.py --input tests/fixtures/shopping-task-experiment.json --output <系统临时目录唯一JSON> --repeat 1`。退出码 0，9 个合成案例全部 oracle_agreement=true；预算冲突、未知换算、共享一包不能供给两个消耗需求为 INFEASIBLE，其余最低金额一致。输出留在系统 Temp，不提交运行产物。

```powershell
node --test tests/test_shopping_task_client.cjs tests/test_miniapp_task_assistant.cjs tests/test_task_route_rendering.cjs
# cwd: frontend
npx playwright test e2e/shopping-task-real.spec.js --grep 'REAL API \+ SYNTHETIC SERIAL|unverified'
```

独立 Node 实测 **36 passed**。独立 Playwright 实测 **7 passed，12.0s**，包含六个新增真实 API 回归（confirm+ignore、close、legacy 流、三种未核实配置）及有效导航/未核实降级一项。真实任务 API 未 Mock；串口输入由临时服务合成，不能称为硬件验证。Playwright 结束后测试服务自动关闭。

另外通过 runpy 在 TemporaryDirectory 内捕获测试服务器 app，以真实 TestClient 独立核验 fixture 权限：匿名 401、user 403、merchant 403、admin 缺顾客 fixture token 401、admin+有效顾客 token 200，响应明确说明 synthetic serial fixture。首次检查各断言已通过，但 Windows 清理临时 SQLite 时遇到未回收句柄，退出非零；仅在审查运行包装中加入 `gc.collect()` 后重跑同一权限核验，退出码 0。此包装未修改实现或测试服务器源码。

本报告未独立执行全量 pytest、全量 Playwright 或生产构建；这些整合验证由主实施者另行记录，不能归为本审查者执行证据。

## 边界

本审查不启动真机、不读取凭据、不修改真实业务库、实现代码、Git index 或提交。只写本独占审查文档。微信编译/手机/K230现场及真实用户效果实验依旧需要按验收协议执行；软件测试不能代替这些证据。
