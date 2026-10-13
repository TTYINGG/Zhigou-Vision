# 知识一致性与草稿恢复契约 1.1.0

2026-10-13。沿用 `api_version=1.0.2`，知识桥接增加 `bridge_version=1.1.0`。原 1.0.0 字段含义保持，增加字段与恢复接口；本轮两端一起升级并兼容读取旧 1.0.0 响应。所有顾客接口复用当前身份并按用户隔离，商家接口沿用 merchant/admin 权限。

## 草稿保存和恢复

- GET `/api/shopping/task-drafts/current` → `{proposal:null|Proposal}`，取得最新未归档、未确认草稿。
- GET `/api/shopping/task-drafts?cursor=0&limit=20&status=draft` → `{proposals:DraftSummary[],next_cursor:null|integer}`。status 可 draft/confirmed/archived/all；ID 降序，后续 id<cursor。limit 1..100。
- PATCH `/api/shopping/task-drafts/{id}/input` → 请求 `{expected_revision:integer,input:{budget_cents:integer|null,rows:[{ingredient_key:string,included:boolean,key:string|null,unit_code:string|null,quantity:integer|null}]}}`。只保存用户输入，不推断数量、不创建任务。只允许 draft，版本冲突409 STALE_DRAFT。允许留空数量/单位以便跨端恢复；已选择单位必须属于原草稿的核实绑定。必需行不可设 included=false。成功返回 `{proposal}`，revision 增加一次。
- POST `/api/shopping/task-drafts/{id}/archive` → `{expected_revision:integer}`，归档 draft 或 confirmed，已归档幂等读取；不修改购物车/任务/订单。归档后不能首次确认。
- DELETE `/api/shopping/task-drafts/{id}` → 只永久移除用户自己已归档且未确认的草稿，成功 `{ok:true}`。已关联任务的草稿不能删除，避免破坏来源和幂等回放。

Proposal 增加 `input:null|Input`、`created_at`、`updated_at`、`stale:boolean`、`stale_reasons:string[]`、`overrides:{owned_ingredient_keys:[],excluded_ingredient_keys:[]}`；status 增加 archived。Input 保存用户填写的数量而非知识建议；恢复时 acknowledged 必须为 false，用户重新核对后才能确认。旧草稿不自动生成数量。

DraftSummary：`{id,revision,status,task_id,purpose,scenario:null|ScenarioSummary,budget_cents,created_at,updated_at,has_saved_input:boolean}`。列表不返回全文知识或其他用户身份。当前/历史发现不依赖浏览器本地 ID；未保存的本地表单仅在原端恢复，保存到服务器的输入才可跨端读取。

Summary 的 budget_cents 使用已保存 input 的预算（含明确留空的 null），无保存时使用原目的中的预算。所有金额为整数分，数量为用户输入的正整数；时间为服务器 ISO 字符串。

GET 和归档不重试业务写入。确认仍使用原键与原请求，所有权、校验和事务语义不变。资料/场景内容变化按相关场景及文档指纹拒绝旧确认，新增不相关资料不使该草稿失效。编译器升级导致旧草稿一次性要求重编译。

## 知识维护与一致性

- GET `/api/admin/knowledge` 的 Document 增加 `revision`（title/content/source 的 SHA-256、不等于审核认证）、`linked_scenarios:[{id,title,active}]`。
- PUT `/api/admin/knowledge/{id}` 必须携带 `expected_revision`；旧版本409 STALE_DOCUMENT，缺版本400 REVISION_REQUIRED。POST 新建不要求版本。
- DELETE 同路径 JSON `{expected_revision}`；仍有关联场景时409 DOCUMENT_IN_USE，必须先显式解除关联。历史任务中复制的知识快照不受删除影响。
- GET `/api/admin/knowledge/health` → `{bridge_version,configuration_revision,counts:{documents,scenarios,active_scenarios,linked_documents,verified_supply_rules},issues:[{code,severity,message,scenario_id?,ingredient_key?,document_id?}]}`。只读诊断缺文档、缺商品、未核实供给、重复触发词、未关联资料；不自动设 verified、填换算或生成库存。

场景 PUT 仍使用 expected_configuration_revision CAS，文档关联必须真实存在。默认模板升级只更新未被商家改动的旧默认项，并补入新场景；商家自定义和删除保持。场景、关联资料与供给检查均来自后端，同一套规则用于导购与任务。

## 质量评测

固定回归问题集独立存放，覆盖场景/必需/已有/排除/设备/歧义/无解资料。CLI 在临时库计算各类通过数和失败详情，退出码用于 CI。报告属于固定软件问题集，不能称为真实顾客准确率、硬件效果或节省时间。
