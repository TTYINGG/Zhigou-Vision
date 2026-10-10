# v1.0.2 后端实施报告

原报告曾位于work；现归档于docs，便于跨电脑交接。后端功能提交d4dc663，资源边界修复提交6fb8469；最新全量整合见 `shopping-task-completion-handoff.md`。

2026-10-10；沿用 main、原单进程 FastAPI/SQLite。未读取凭据或改动真实业务数据库；所有 API 测试使用 tmp_path 数据库。未改设备、协议、模型或 shared/store-model。

## 已实现

- 顾客 task-catalog：仅核实需求/单位供给和上架SKU的顾客资料。未知包装单位保持null；profile不会隐式生成供给。候选接收时冻结profile与业务匹配解释、核实来源、身份边界。旧候选不补当前资料。
- 方案真实输入库存/金额与时间快照、可读差异原因、稳定诊断与活动摘要。旧方案历史无记录时间保持null/库存[]，明确snapshot_notice。
- 核对显示实际分配供给过量（surplus_quantity）、实际购物车较accepted历史方案金额差、SKU购买数量差；extras仅未分配销售数量，不判定浪费/物理替代。
- 轮次所有权历史分页；持久task_event_changes+INSERT/UPDATE触发器，update_cursor增量包括确认/忽略/关闭过期。保留旧事件id新增流。
- 全局配置configuration_revision及BEGIN IMMEDIATE CAS，覆盖profile/recognition/supply/substitution/navigation。缺版本400、旧版本409；失败事务不改配置或revision。GET内容和revision同SQLite读快照。旧维护测试已改为先GET revision再PUT。
- PATCH保留已接受方案作为replan最小变更基准；当前真实购物车为购买下界。needs_replan/plan_stale用于客户端请求建议，后端不自动接受/改车。失败建议不回滚目标或已确认数量。同key单位改变时，历史计划覆盖仅在unit可比时计入，否则0+失效；订单覆盖按冻结订单key+unit读取。
- less_walking在预算/库存/排除/锁定/共享供给约束内有界比较实际NavigationModel可通行距离。先核实CP方案路线seed，最多512数量组合，默认整体5000ms、各分配最多150ms/剩余时间，A*/层图/顺序算法协作检查期限；保留已验证best为FEASIBLE，未找到UNKNOWN，仅CP采购不可行才INFEASIBLE。navigation/layout/货架关联变更在发布、接受、恢复失效检查中受保护。

## 验证证据

先红：新增目录404、CAS缺revision、候选缺profile/解释、方案缺快照、less_walking400共5个实质失败。之后追加并观察到真实导航变更仍接受旧方案、旧历史缺字段、核对缺surplus、截断丢seed、9站导航期限触发None异常、非法replan reason异常、同key piece改kg被误算规划覆盖等失败，再实现并回归。

最终命令：

```powershell
.venv/Scripts/python -m pytest tests/test_shopping_task_completion.py tests/test_shopping_tasks.py tests/test_task_planner.py tests/test_task_navigation.py -q
```

结果：**70 passed，43.62s，2个已有依赖弃用警告**（Starlette/httpx与anyio别名）。新增completion测试20项：临时ASGI/SQLite、顾客资料隔离、未知单位、快照、CAS跨集合与事务回滚、事件更新/历史分页/重启恢复、需求失败建议保留确认、墙体绕行选品和独立小枚举对照、缺导航、真实导航revision、截断/期限seed、9站期限边界、核对过量与实际差异、历史unit不可隐式换算。

仅负责文件执行git diff --check无错误；Git提示LF/CRLF转换属于当前Windows配置，不是测试失败。其它人的工作区文件未回滚、未暂存。

## 明确限制

- 路线依赖人工核实当前地图/通行/商品取货点和用户起点；演示布局不代表实测门店。未在微信真机/K230/真实陈列上完成物理验收。
- 步行选品有界范围而非全局联合最优：≤8点访问顺序子集DP，>8点最近邻；导航网格模型和合作deadline不保证OS实时硬截止，构模/序列化可能有固定开销。维护端继续可用，缺配置可用省钱/偏好和人工购物。
- 候选和业务匹配不是SKU/品牌/规格视觉身份；历史未记录资料不能恢复为当时真值。真实收益实验未执行，无收益数字。
- 客户端负责自动串行请求replan和用户确认；后端只持久建议，不直接改变车或接受方案。完整Python/Node/Vue/Playwright/地图同步由root最终整合执行。

## 提交

后端提交标题：`feat: complete shopping task backend contract v1.0.2`；保持main。范围为backend任务模块、两份Python任务测试、shopping-task-api-contract及本报告。提交hash由本轮提交结果及 `git log -1 -- work/backend-completion-report.md` 可复核；不push，交给root统一整合推送。


## 2026-10-10 最终后端资源边界修复

基线后端提交 d4dc663；完成两项最终审查要求，并修复整数目标固定的精度问题。仅修改task_walking.py、task_planner.py和专用新回归测试，不改变API字段或真实数据库。

先执行 `tests/test_task_completion_limits.py`，观察三个真实失败：

1. 最后一个枚举组合路线达到101ms/100ms且未完成时，for自然耗尽却标search_complete=true/termination_reason=completed。现在记录路线期限中断，枚举else也检查整体deadline；已有验证seed仍为FEASIBLE，但完整搜索必须false/time_limit。
2. 真实CP第一个目标OPTIMAL、第二目标仅剩约1ns时返回UNKNOWN，原复用solver覆盖已验证响应。现在每目标使用独立solver并保留最近可行响应；后续UNKNOWN或开始下一阶段前期限耗尽时，保留原解并返回FEASIBLE。
3. 整数目标2**53+1被objective_value浮点round成2**53，追加的错误等式使可行模型INFEASIBLE。现在只用solver.value(objective)准确整数固定已证明的最优值，继续后续目标。

最终命令：

```powershell
.venv/Scripts/python -m pytest tests/test_task_completion_limits.py tests/test_shopping_task_completion.py tests/test_shopping_tasks.py tests/test_task_planner.py tests/test_task_navigation.py -q
```

结果：**73 passed，43.02s，2个已有依赖弃用警告**。三项新测试先红后绿，CP求解器真实运行；期限仅采用可控资源时钟来稳定复现阶段边界，未mock solver结论。git diff --check负责文件无错误。

修复提交标题：`fix: preserve verified shopping solutions at resource limits`，保持main、未push；准确hash见本次提交结果及 `git log -1 -- tests/test_task_completion_limits.py`。完整双端/全仓库回归与发布仍由root整合；物理门店/K230/微信真机及用户收益未补做或声称完成。
