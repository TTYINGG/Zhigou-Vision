# 智购任务助手 Backend Implementation Plan

> For agentic workers: use executing-plans for inline execution; implement and verify each deliverable in this isolated checkout.

Goal: 实现已冻结契约的后端采购任务闭环，不更改任何设备与客户端代码。
Architecture: 单进程 FastAPI/SQLite；任务服务持有现有 runtime 锁；事务包裹共享购物车、任务和订单快照。纯领域规划/导航在请求线程执行，设备线程只入队。
Tech Stack: Python 3.12、FastAPI、SQLite、OR-Tools CP-SAT。

## Global constraints

保持硬件、固件、模型、通信协议不变；独立 worktree；仅后端、后端测试及交接资料。价格整数分，数量整数销售单位；无单位资料拒绝猜测。所有测试临时数据库，保留旧业务。

## Deliverables and red/green checkpoints

- [x] 读取设计及源码，建立独立分支；执行原后端测试（411 passed）。
- [x] 单独提交完整接口契约 1.0.0；固定例子与跨账号边界。
- [x] `tests/test_shopping_tasks.py`：真实 HTTP 创建/恢复/人工修改/核对/事务下单/支付与取消/幂等；先运行见路由不存在，然后实现 `infrastructure/task_schema.py`、`application/shopping_tasks.py`、`api/routes/tasks.py`。接口 `ShoppingTaskService(database,runtime)`、`get_task(connection,task_id,user_id)`；数据库 checkout 接收可选 connection，通过同一事务创建 order/link。
- [x] `tests/test_task_planner.py`：独立穷举最低价对照、共享供给不能重用、未知单位、偏好与变化目标；实现 `domain/task_planner.py` 的 `solve(requirements,products,rules,budget,excluded,fixed,objective,previous)` 与 `allocate(requirements,products,rules,quantities)`。CP-SAT 状态原样输出，多阶段只有全部最优才 OPTIMAL。
- [x] `tests/test_shopping_tasks.py`：核验不开自动入车、同事件幂等确认、决策失败回滚、关闭/重启/旧会话隔离；实现持久化 round/event/activity，runtime 扫描路径在 legacy 加购前分流，释放/登出/设备断线及 uptime 回退关闭轮次。
- [x] `tests/test_task_navigation.py`：独立采样验证旋转障碍清距、闭墙不可达、无跨层连接、无模型降级；实现 `domain/task_navigation.py` 的 `NavigationModel(layout,config)` 和 `route(start,pickups)`，维护接口校验真实取货点，4邻接 A* 与连接图。
- [x] 扩展购物车所有入口版本失效测试（SQLite triggers），现有订单和支付不绕过快照；运行 focused tests + 完整 pytest，新增失败先补 regression。
- [x] 更新契约实施说明、后端交接（实际命令/测试数量/提交/真机项目）；仅提交自己文件，不合并主分支。

执行命令均在 `D:/githubBase/Zhigou-Vision-backend`：`.venv/Scripts/python.exe -m pytest tests/test_shopping_tasks.py tests/test_task_planner.py tests/test_task_navigation.py -q`，完成后 `.venv/Scripts/python.exe -m pytest -q`。任何 UNKNOWN/不可达/资料缺失返回真实降级，而非固定结果。
