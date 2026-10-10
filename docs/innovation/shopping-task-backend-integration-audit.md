# 两账号后端整合与首次真实联调记录

此文为首次审计快照。用户随后授权客户端修复，已解决版本拒绝与加载时序问题并完成1.0.2扩展；最新验收结果见 [剩余功能完成交接](shopping-task-completion-handoff.md)。下文分支与阻塞描述仅为历史记录。

日期：2026-10-10。独立 worktree：`D:/githubBase/Zhigou-Vision-integration`，分支：`codex/task-assistant-integration`。原目录及 `main` 未变更。

## 已整合提交

- 后端：契约 `02e4d52`、实现 `d62a686`、交接 `d2e3e3a`。
- 远端客户端：`origin/codex/task-assistant-clients` 的 `f12f7d3`，在本联调分支 cherry-pick 后为 `3f3aa63`。无合并冲突。
- 接口实际版本：1.0.1。客户端交付版本：1.0.0。

## 验证环境与结果

所有后端和浏览器测试使用临时 SQLite；没有读取凭据或变更真实门店数据库。复用后端 worktree 的 Python 环境，明确设置 `PYTHONPATH` 为本联调 worktree 的 `backend/src`，避免误测另一份源码。

```powershell
$env:PYTHONPATH='D:/githubBase/Zhigou-Vision-integration/backend/src'
& D:/githubBase/Zhigou-Vision-backend/.venv/Scripts/python.exe -m pytest -q --tb=short
node --test --test-concurrency=1 tests/*.cjs
node scripts/sync_store_model.mjs --check
cd frontend
npm ci
npm test
npm run build
$env:PYTHON_BIN='D:/githubBase/Zhigou-Vision-backend/.venv/Scripts/python.exe'
npx playwright test
```

- Python：461 passed，1条原有 Starlette TestClient 弃用警告，94.30秒。
- Node 客户端：29 passed。
- Vue 单元测试：24 passed。
- 生产构建成功；共享地图模型副本一致。
- Playwright：34 passed / 4 failed，运行1.3分钟。7项任务 Mock 测试通过，但真实任务闭环尚未通过，不能将 Mock 通过当成联调完成。

## 已复现阻塞：严格版本检查拒绝兼容补充版本

真实操作：顾客登录，打开 `/shop/task`；商家/管理员打开 `/manage/task-data`。

真实请求 `GET /api/shopping/tasks/current` 返回 HTTP 200：

```json
{"api_version":"1.0.1","task":null}
```

`wxapp/utils/shopping-task-core.js` 的 `createClient.call()` 使用 `data.api_version !== '1.0.0'`，抛出 `API_CONTRACT_MISMATCH`。页面显示“任务接口版本与 v1.0.0 不一致，请联系维护人员”。不是404、认证失败或接口缺失。

4项失败均为该原因：`roles.spec.js` 中 user/merchant/admin 页面遍历，以及 `shopping-task-availability.spec.js` 的版本断言。该可用性测试另会覆盖写入 `shopping-task-real-api-evidence.json`，但其中固定的 `backend_base` 仍为旧基线，不应被当成当前后端提交证据。

建议由客户端责任方明确支持已审核的1.0.0和1.0.1响应（继续拒绝未知/破坏版本及不合法字段），更新可用性证据与测试，再补真实临时后端的创建→规划→接受→手动核验→核对→下单→支付→完整/部分结果测试。不能修改后端返回版本伪装为旧版本，不能用任务 Mock 替代真实验证。

截至本记录提交，尚未修改客户端源码或客户端测试。原用户分工禁止本账号修改客户端；范围确认已提交，收到授权后再推进修复。真机 K230、微信编译/手机及双端真实操作依旧待验收。
