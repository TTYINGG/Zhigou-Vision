# 知识库到采购任务 Implementation Plan

> **For agentic workers:** 使用 subagent-driven-development 按独立文件分工执行，依次审查与验证。

**Goal:** 将已确认的“结构化场景模板＋知识检索＋用户确认”方案落实为可维护、可恢复、带来源的采购任务草稿，不自动加购。

**Architecture:** 增加本地结构化需求编译器、商家场景配置和持久化草稿。确认时在单一 SQLite 事务复用现有任务创建规则，并保存来源快照。双端通过独立需求确认页面接入现有任务助手。

**Tech Stack:** 现有 Python/FastAPI/SQLite、Vue 3、原生微信小程序；不新增外部 AI 或向量服务依赖。

## Global Constraints

- 延续用户的 main 单分支偏好，在当前 checkout 分文件工作，保留原有三个未跟踪文档。
- 不操作硬件，不改 device、模型、USB、WiFi 和 shared/store-model。
- 保持现有 API 1.0.2；新增草稿功能标识 bridge_version=1.0.0。
- 数量为空直到用户确认；人数只是背景；价格整数分、需求数量整数已核实单位。
- 演示模板不是实物核实。不得从商品名称、1份或食谱自动创建 verified 供给关系。
- 保留原任务、导购、目录、购物车、订单；缺资料可以停留草稿并转目录。

## 接口与文件边界

新增 `/api/shopping/task-drafts` POST，body `{purpose:string,scenario_id?:string,owned_ingredient_keys?:string[],excluded_ingredient_keys?:string[]}`；GET `/api/shopping/task-drafts/{id}`；POST `/{id}/confirm`，body `{expected_revision:integer,idempotency_key:string,acknowledged:true,budget_cents:integer|null,requirements:Requirement[]}`。确认成功复用 `{api_version,task}`，并返回 proposal；状态 draft/confirmed。草稿由当前用户拥有；不存在或不归属返回404。确认幂等，过期目录/知识配置409，无有效单位/未确认数量400/409，活动任务409。完整 JSON 契约先于客户端固化在交接文档。

`proposal` 最小字段：`id,revision,status,task_id,purpose,budget_cents,people_context,scenario,scenario_candidates,ingredients,warnings,catalog_fingerprint,knowledge_fingerprint`。每个 ingredient：`key,title,role,state,reason,candidate_product_ids,bindings,evidence_refs`。role=required/optional/if_missing；state=needed/optional/omitted_owned/omitted_excluded/blocked_equipment。每个 binding 为完整已核实需求目录项：`key,title,unit_code,product_ids,rule_ids`。草稿不预填实际采购数量。用户在确认页面为 needed 条目选择 binding、填写 quantity；optional 主动选择后同样确认。

商家 GET/PUT `/api/admin/knowledge/scenarios`，GET `{configuration_revision,scenarios}`；PUT `{expected_configuration_revision,scenarios}`。每个场景 `{id,title,triggers,document_ids,ingredients,active}`；ingredient `{key,title,aliases,role,groups}`；本地初始模板由现有知识标题绑定文档，维护来源可追溯，未知规则不创建。全量保存CAS，不覆盖并发修改。

## Task 1: 需求编译、场景配置、草稿和确认事务

**Files:** 创建 domain/purchase_intent.py、application/knowledge_tasks.py 和后端测试；扩展 task_schema.py、shopping_tasks.py、tasks.py、access_control.py。后端 worker 负责这些文件和完整草稿 API 契约。

**Interfaces:** `default_scenarios(documents)`；`compile_purchase_intent(purpose, products, rules, documents, scenarios, overrides=None) -> dict` 返回上述 proposal 内容（不含数据库ID）；`KnowledgeTaskService` 负责场景CAS、草稿所有权、指纹与确认。shopping_tasks.create 的事务内核心可供确认复用。get_task 增加 `knowledge_context` 快照，旧任务为null。

- [x] 测试先行：预算30元→3000分、已有油盐省略、不吃肉排除、排除在句首不截断目的、单字蛋别名、多场景歧义、无资料降级、人数不变数量、同销售单位不制造换算。
- [x] 持久化 migration、场景维护CAS、持久化草稿；测试重启保留商家编辑，不碰真实库。
- [x] 确认只接受 proposal 非排除条目的已核实 bindings；数量必须用户提供，needed条目不可默默漏掉；可选条目主动加入。复用原单活跃任务和幂等，在同事务保存快照与消费草稿。
- [x] 测试跨用户404、旧指纹409、重复确认同任务、不同请求键冲突、失败无残留任务、原任务创建仍可用。

## Task 2: 双端确认入口、需求确认和商家维护

**Files:** 前端 worker 负责 Vue/小程序及客户端测试；新建独立需求确认页面，导购提供“转为采购需求”，现有任务页显示知识来源快照。复用现有商家知识入口或新增同入口内场景编辑器。

- [x] 新页面通过草稿ID恢复；展示省略/排除原因、来源、单位未知与多场景提示；绑定和数量默认空，不自动创建任务。
- [x] 明确确认动作调用 confirm，跳转原任务助手 taskId；保存失败保留输入，重试复用幂等键。既有活动任务不被覆盖。
- [x] 商家可编辑 triggers、ingredient aliases/role/groups 和关联 document_ids；CAS冲突保留草稿；提示供给规则仍需原商家采购资料入口维护。
- [x] 编写实质客户端/浏览器测试：带预算与已有食材、未知单位阻止确认、明确确认到任务页、后端失败与旧版本、来源恢复。

## Task 3: 原导购质量与证据评测

**Files:** root 负责 shopping_guide.py、knowledge_base.py、独立质量测试、验收文档及整体验证，避免 worker 文件冲突。

- [x] 将排除、已有、场景限定复用编译器；本地与AI结果都不能越过已确认场景约束。资料否定提及不当成购买依据。
- [x] 修复句首排除截断、单字别名、弱匹配误推荐、相邻食谱污染；保持原未知场景有正向资料时的推荐能力。
- [x] 资料引用保留内容指纹；评测同时检查必要商品命中、无关商品、排除违例、未知单位与引用一致，使用临时数据库。
- [x] 运行相关Python、Node、Vue、真实API浏览器、构建与地图一致性；结合变更运行原回归。硬件/手机/用户收益不编造。

## Task 4: 审查、交接与提交

- [x] 对照契约检查后端与两端实现；审查版本、事务、未核实单位、已有活动任务和离线降级。
- [x] 记录实际通过项和限制；只提交本轮文件，main提交。同步前核对远端，不强制覆盖。

验收示例：两个人做番茄炒蛋，预算30元，家里有油和盐 → 番茄/鸡蛋待确认，油盐已省略，人数仅背景；无核实供给时停留草稿，有核实规则且用户填写数量后创建可求解任务；后续核验和订单仍走原流程。

实施与真实验证记录见 knowledge-task-bridge-handoff.md。提交/同步项在最后核对远端并完成 main 提交后验收；原三个未跟踪文档保留。
