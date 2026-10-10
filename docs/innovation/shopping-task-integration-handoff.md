# 智购任务助手整合交接

本文件保留最初main整合与1.0.1验收快照。后续1.0.2已补齐目录、资料解释、历史轮次、配置CAS和有界少走路选品；最新完成范围、修复、测试与现场限制见 [剩余功能完成交接](shopping-task-completion-handoff.md)。以下“拒绝1.0.2”和I-002至I-007未扩展是历史结论，不能用于判断当前源码。

2026-10-10。用户先授权本账号修复客户端，随后要求仅保留main。完整实现已快进合并到 **main**，当前项目目录为 `D:/githubBase/Zhigou-Vision`。此前独立联调工作区及codex分支仅为开发过程记录，不再作为启动或整合入口。

## 提交与整合方式

本分支包含后端契约 `02e4d52`、实现 `d62a686`、后端交接 `d2e3e3a`，以及客户端提交 `f12f7d3` 的等价 cherry-pick `3f3aa63`。首次阻塞审计 `e0c9975` 保留为历史记录。最终修复提交见文末。

后续统一使用main，无需再cherry-pick上述提交。其他电脑保留自己的未提交文件后执行 `git fetch origin`、`git switch main` 和 `git pull --ff-only origin main`。原客户端分支的改动已包含于main，不要再次整合3f3aa63。

## 实际修复

- 共享客户端明确接受已审核的1.0.0和1.0.1，保留字段校验，继续拒绝1.0.2/1.1.0/2.0.0及格式错误版本；没有将后端伪装成旧版本。
- 首次恢复未完成时阻止提前写请求；Vue和小程序任务主要操作/步骤在恢复或写入期间禁用，避免解析丢弃在途商品资料、切到核对页错过自动核对。已有任务的控制器版本保护仍保留，旧读响应不会回滚已确认写入。
- 真实API可用性证据记录实际后端提交，使用 `:(top)backend` 防止相对路径导致空哈希，自动断言40位十六进制。旧客户端404交付记录已标历史状态。
- 新增5项真实后端浏览器测试，不拦截任务API、不使用任务Mock、不调用外部AI。后端实现、设备程序和通信本轮未再修改。

## 最终验证证据

| 检查 | 实际结果 |
|---|---|
| 当前main完整Python pytest | **461 passed, 2 warnings in 97.65s**，警告来自Starlette TestClient httpx与anyio BlockingPortal弃用提示 |
| 根目录Node客户端 | **31 passed**（增加版本与首次恢复2项回归） |
| Vue单元测试 | **24 passed** |
| 当前main完整Playwright | **43 passed (1.3m)**（原38项加真实流程5项） |
| Vue生产构建 | 成功 |
| 共享地图同步检查 | 副本一致 |
| Diff检查 | `git -c core.whitespace=cr-at-eol diff --check` 通过；保留客户端原有CRLF格式 |

新增真实测试覆盖：Web Cookie创建/恢复/采购规划与接受不入车；同用户令牌入口使用小程序共享控制器改车，Web读取变化，旧核对提交返回STALE_TASK且未建单；完整演示支付后completed、缺项认可支付后partial且刷新不丢缺项；manual轮次关闭、订单取消恢复active且购物车不复活；商家资料/供给通过界面保存重读；真实导航配置经过后端几何校验，x/z米路径在平面图旋转缩放后可用，未核实配置明确降级。

43项浏览器中仍有7项明确标注的任务Mock测试，其余旧场景也有少量拦截；不能将43项全部称为无Mock端到端。新增5项为真实任务闭环/资料/路线测试。可用性JSON的 `taskEndToEndVerified=false` 仅说明该单个可用性检查不验证闭环，闭环证据是新测试及以上运行结果。

只读审查未发现新的业务回归；指出空Git哈希证据后，先加失败断言再修复，重跑通过。修复版本拒绝、初始恢复资料丢弃也均先建立失败回归。

## 复跑与启动

从当前项目根目录执行，使用已更新依赖的本机Python环境（其他电脑的环境安装方法见后端交接文档）：

```powershell
$env:PYTHONPATH='D:/githubBase/Zhigou-Vision/backend/src'
& .venv/Scripts/python.exe -m pytest -q --tb=short
node --test --test-concurrency=1 tests/*.cjs
node scripts/sync_store_model.mjs --check
cd frontend
npm ci
npm test
npm run build
$env:PYTHON_BIN='D:/githubBase/Zhigou-Vision/.venv/Scripts/python.exe'
npx playwright test
```

Playwright自启动临时SQLite后端18000及Vite15173，结束会关闭服务。不能让真实硬件服务器占用这两个测试端口。测试账号和验证资料均为临时数据；测试中 `verified=true` 为明确测试来源的模型输入，不意味着验证过真实包装或门店。

日常启动按照 `shopping-task-backend-handoff.md` 用全新演示数据库、bootstrap本机管理员并运行后端；Vue的 `API_PROXY_TARGET` 指向实际后端，`npm run dev` 后进入 `/shop/task` 或商家 `/manage/task-data`。微信导入本worktree的wxapp并配置手机可达地址。现有门店数据库仍需先由商家维护真实核实供给与导航配置；没有这些资料，求解/导航真实返回无解或不可用，不生成默认假数据。

## 仍需现场验收与已知边界

1. **微信开发者工具编译/手机与K230真机尚未验收**。这里的令牌客户端使用共享小程序控制器与真实HTTP，但不等于wx.request、手机canvas或基础库已验收。Node页面回归和Python静态页面检查也不能代替这些项目。
2. 真机需要验证类别队列、人工SKU确认、重新入镜不同事件、断线/重启/换顾客及JPEG最近画面。没有实物身份、精确事件图像或逐次置信度，不保证协议未提供的无丢失重传。
3. 客户端旧交接I-002至I-007的展示/目录/历史轮次发现及商家集合并发版本缺口没有在本轮扩展为新功能。规格、活动详细说明仍有“资料未提供”提示；商家集合保存后的重读检测不能阻止两个商家覆盖。完整类型扩展需另行更新契约和测试。
4. 所有验证均为临时资料与演示支付，没有真实视觉准确率、门店路径改善、购物时间或吞吐性能结论。

## 最终修复提交

核心修复提交为 `b6dd56c`，整合到main后保留全部历史；同步状态记录在main后续文档提交。提交不包含真实数据库、令牌、测试截图或依赖目录；路线截图可本地重跑生成于 `work/shopping-task-real-route.png`。
