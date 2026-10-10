# 智购任务助手联调修复实施计划

用户2026-10-10授权本账号修复客户端适配并完成真实闭环联调。使用 writing-plans 和 test-driven-development；沿用已批准旗舰设计，执行时使用 executing-plans。

目标：在独立 `codex/task-assistant-integration` 分支解决真实接口兼容问题并交付可复跑的验证。主分支、真实数据库及设备程序保持不变。

架构：共享客户端核心明确允许已审核的1.0.0和1.0.1，未知版本与非法字段仍拒绝。Vue Cookie会话与小程序令牌均使用原认证封装，不复制后端分配逻辑。不更改后端版本伪装旧协议。

- [x] `tests/test_shopping_task_client.cjs` 增加1.0.1成功及未知补丁/次版本拒绝用例，先失败，再修改 `wxapp/utils/shopping-task-core.js`。
- [x] `frontend/e2e/shopping-task-availability.spec.js` 使用实际Git提交记录后端证据，确认HTTP200、1.0.1与页面可用，不把Mock通过计入真实闭环。
- [x] 新增 `frontend/e2e/shopping-task-real.spec.js`：临时库通过商家接口维护有明确测试来源的供给；真实界面创建/规划/接受不入车/人工确认/核对/完整与部分支付/订单取消/版本冲突。发现实现错误先留下失败回归，最小修复并复测。另增真实路线显示和未核实配置降级验证。
- [x] 使用同一真实临时后端及共享核心核验令牌客户端与Web共享任务/购物车；Node控制器验证不能替代微信编译和手机验收。
- [x] 跑原Node/Vue/Python回归、生产构建和全量Playwright，更新实际联调记录，提交本分支，不自动合并或推送。

真机K230、微信开发者工具/手机、真实门店资料与性能实验依旧为现场验收项，不编造结果。
