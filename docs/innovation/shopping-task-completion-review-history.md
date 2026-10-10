# Shopping task completion review（阶段审查历史）

本文件保留先前独立审查意见及实施者修复说明；末尾“最终后端资源边界修复”为实施者验证记录，不表示该审查者再次独立批准。最终独立审查见 `shopping-task-final-review.md`，全量验证与交接见 `shopping-task-completion-handoff.md`。

Review date: 2026-10-10. Reviewer: completion_review.

Scope currently reviewed: committed `f2a11aed6db8038ffc64f6ff5e75011c73d8fabe`, including experiment runner, eight tests, nine synthetic fixtures, acceptance protocol and completion plan. Backend/client implementation still in progress; final-range review pending. No implementation files, branch, index, business databases, devices, models or protocols changed by this review. This report is the sole reviewer-created artifact.

## Strengths

- Oracle enumerates each product's sales-unit assignment separately from CP-SAT, limits total assignment quantity by stock, and prices the maximum of assigned units and confirmed units. The single-package/two-goal fixture is infeasible in both implementations.
- Exact unit-code matching, verified rules, exclusions, accepted/locked products, stock and budgets are included. Unknown and feasible-only solver statuses do not receive an optimal agreement claim.
- Combination counts are checked before each distribution list is materialized. Input limits bound requirements, stock, products, rules, repetitions and case counts.
- Acceptance protocol separates software correctness, physical-device validation and actual user benefits. Synthetic inputs, mature solver attribution, unknown conversions, category/SKU identity boundaries, actual versus predicted walking distances, failures and unexecuted field checks are described honestly.

## Issues

### Critical

None found in the reviewed range.

### Important

1. **Canonicalized fixed-product IDs can silently overwrite confirmed quantities.** `scripts/shopping_task_experiment.py:56-59` accepts decimal strings and assigns into an integer-keyed map without a duplicate check. Reproduced with a three-stock shared fixture and `fixed_quantities={"1":3,"01":0}`: normalization yields `{1:0}` and the oracle returns 200 cents rather than the intended confirmed minimum of 300 cents. This makes evidence silently test different constraints from the supplied input. Reject noncanonical keys or duplicate normalized IDs and add a regression.

2. **The committed report does not identify the actual input and executed source.** `scripts/shopping_task_experiment.py:158-165` records HEAD only, while execution can use modified runner/planner/input files; neither raw/normalized input nor its digest is retained. Reports from different inputs or local modifications can share the same source_commit. Record input/source fingerprints, dirty state and enough input data or an immutable input reference to reproduce the experiment. Root is already implementing additional provenance; resolution will be checked against the final range.

### Minor

1. **Absent product with a zero fixed quantity has different semantics.** `scripts/shopping_task_experiment.py:67` ignores absent fixed IDs when quantity is zero, whereas baseline `backend/src/zhigou/domain/task_planner.py:66-69` unconditionally makes any absent fixed ID infeasible. Reproduced on price-1 with `fixed_quantities={"999":0}`: oracle OPTIMAL/37, solver INFEASIBLE, agreement false. The runner honestly preserves the disagreement, but the allowed input has no consistent meaning. Either reject absent fixed IDs uniformly or remove zero quantities before both implementations; add a test. This baseline solver discrepancy does not affect ordinary positive confirmed-cart inputs.

## Verification

- Executed all eight committed experiment tests using Python `-B` and `git show f2a11ae` source loaded entirely in memory, including pinned task_inputs and task_planner modules: **8 passed**. No complete suite or business database was accessed.
- Independently executed nine synthetic fixtures once: **9/9 oracle agreements true**.
- Verified both input edge cases above using the same pinned modules.
- An earlier attempt to invoke pytest used the test helper's file loader while root was already editing the runner; three provenance AttributeErrors resulted from synthetic module objects lacking __file__. Those are review-harness isolation failures, not product failures. The complete in-memory rerun resolved the harness problem.
- Source-commit provenance was inspected in the pinned implementation. No physical, WeChat, K230, throughput, walking-benefit or user-effect validation was performed or claimed.

## Assessment

**Ready to merge: With fixes, pending final backend/client range review.** Core offline shared-supply and price evidence is sound for the packaged cases. Fixed-ID normalization and reproducible provenance should be corrected before final completion claims; the zero-quantity discrepancy should receive explicit semantics.

## Follow-up: stable backend and tool fixes

Reviewed range `9fa9348..d4dc663`, backend contract v1.0.2 and root experiment fix `a82299c`. Client changes remain excluded until their stable commit is supplied.

### Resolved original findings

- `a82299c` rejects noncanonical fixed-product keys rather than silently overwriting integer IDs.
- Absent fixed IDs, including zero quantities, now match the solver's explicit INFEASIBLE semantics.
- Experiment reports include working-tree dirty state, runner/planner/input source fingerprints and an input fingerprint. This identifies modified execution sources rather than presenting HEAD alone as full provenance. The external input must still be retained alongside its fingerprint.
- Executed the ten committed experiment-test functions from in-memory git snapshots: **10 passed**. No complete suite was run.

### Backend strengths

- Configuration PUT obtains a SQLite immediate transaction before comparing the global revision; each successful write increments once and failures roll back. GET returns collection contents and revision in one read transaction.
- Ownership checks cover history and event reads. Durable insert/update change records include confirmed, ignored and expired events; historical candidate profiles remain snapshots rather than receiving current data.
- Accepted plans remain a replan baseline without implicit acceptance or cart mutation. Current cart quantities remain purchase lower bounds. Plan and order coverage are checked against recorded units; changing the same requirement key from piece to kg cannot reuse old numeric coverage.
- Walking choices validate shared supply and actual passable NavigationModel paths. Search range, combination budget, resource limit, stop-order method and non-global proof boundary are reported; no physical walking benefit or visual SKU identity is claimed. Layout/navigation revisions and product-shelf fingerprints are rechecked on publication/acceptance/recovery.
- Schema changes are additive/idempotent; legacy events are backfilled into the update stream, while legacy plan time/stock fields remain unknown.

### Important follow-up findings

1. **Final-combination navigation timeout can be reported as a complete search.** `backend/src/zhigou/application/task_walking.py:81-83` sets search_complete true in the loop's normal-exhaustion branch without checking whether the final consider() call exceeded the deadline or returned an unfinished route. Pure in-memory reproduction used real CP-SAT and NavigationModel, with a controlled clock: the valid seed was retained; the final route began at 101 ms on a 100 ms budget and returned unavailable, yet walking_search contained search_complete=true and termination_reason=completed. This overstates search evidence despite FEASIBLE/non-global status remaining conservative. Track navigation interruptions and recheck the deadline in the exhaustion branch; keep a verified seed FEASIBLE with time_limit/incomplete metadata.

2. **A secondary optimization timeout discards an existing feasible CP incumbent.** `backend/src/zhigou/domain/task_planner.py:34-52` reuses one CpSolver across lexicographic objectives. A later UNKNOWN response replaces the previous OPTIMAL response; solve()/allocate() then return empty allocations/items despite an earlier verified feasible solution. Reproduction used a one-product, one-requirement actual CP model and a monotonic sequence [0, 0, 2.999999999] for a three-second budget: objective one solved OPTIMAL, objective two received roughly one nanosecond and the returned public status became UNKNOWN. This can lose the walking seed or actual-cart coverage when the 150 ms allocation budget is nearly exhausted. Preserve the latest successful response/solver, return FEASIBLE when a later stage cannot complete, and retain its actual assignments without claiming completion of the remaining objectives.

Both findings were delivered to root before this report update. No new Critical findings. Backend review is **With fixes** until these resource-boundary cases are resolved; client/final integration review remains pending. Existing reported 70-test backend results were read as implementer evidence, not rerun or independently represented as reviewer execution.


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
