# 智购任务助手后端契约

2026-10-14：本文件保留历史交付记录。当前3.0纯软件版已退役硬件能力，现行接口与部署见 [纯软件契约](software-edition-api-contract.md) 和 [最新交接](software-edition-handoff.md)。

版本 **1.0.2**，2026-10-10。接口冻结；当前后端实施状态 implemented；后端任务专项73项通过，最新全量双端回归与现场边界见shopping-task-completion-handoff.md。最初冻结提交 02e4d52 为 1.0.0；1.0.1 补充字段/示例和替代证据。1.0.2 增加顾客目录、历史增量、快照和步行选品，且配置 PUT 必填 revision，旧维护写调用必须升级；既有 URL 不变。所有新接口均需现有 X-User-Token（或既有 bearer token）；商家接口需 merchant/admin。所有任务/轮次/事件按当前用户隔离，错误归属返回 404。成功沿用 JSON 对象、没有额外 code/data 包装。字段没有明确可空标记即不可空。时间为 UTC ISO 字符串。id/product_id/revision/quantity 均为 JSON 整数，金额为整数人民币分，购买量为整数销售单位，需求量为经核实 unit_code 的整数单位。禁止把未知换算当 1。

## 公共类型与错误

所有响应带 api_version="1.0.2"。错误示例 HTTP 409：
```json
{"error":"购物车已变化，请重新核对","error_code":"STALE_CART","api_version":"1.0.2"}
```
错误：400 INVALID_REQUEST/UNKNOWN_UNIT；404 TASK_NOT_FOUND/ROUND_NOT_FOUND/EVENT_NOT_FOUND/PRODUCT_NOT_FOUND；409 ACTIVE_TASK_EXISTS/STALE_TASK/STALE_CART/STALE_LAYOUT/STALE_PLAN/STALE_CONFIGURATION/INVALID_STATE/DEVICE_BUSY/DEVICE_UNAVAILABLE/ROUND_CLOSED/EVENT_DECIDED/IDEMPOTENCY_CONFLICT/RECONCILE_REQUIRED/PENDING_EVENTS/PARTIAL_ACK_REQUIRED/BUDGET_EXCEEDED/STOCK_CONFLICT；503 SOLVER_UNAVAILABLE/NAVIGATION_UNAVAILABLE。沿用认证 401、角色 403。

task_revision 从 1 开始；修改目标、接受方案、自报取货、核验决策、人工改量、生命周期变化各递增一次。cart_revision 从 0 开始，同一 SQL 事务对多购物行可递增多次，客户端只比较相等，不能假设 +1。所有原购物入口修改 cart_items 时同样递增，商品价格/有效性变化也使相应购物车失效。layout_revision 为原地图整数版本；navigation_revision 为独立配置整数版本。catalog_fingerprint 为商品/供给/替代资料 SHA256 字符串。核对还绑定此指纹。

任务状态 active/awaiting_payment/completed/partial/cancelled/archived；支付后依据订单快照计算 completed/partial，支付不代表任务完整。取消未支付订单恢复 active，不恢复购物车。轮次 active/closed，close_reason 为字符串或 null。事件 pending/confirmed/ignored/expired；solver_status OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN。未证明最优不得标最优。

需求对象（数组最多 24 项，key 唯一）：
```json
{"key":"fruit","title":"水果","required_quantity":3,"unit_code":"piece","mandatory":true,"accepted_product_ids":[],"preferred_product_ids":[12],"locked_product_id":null}
```
accepted_product_ids 空表示所有经核实供给关系候选；非空缩小候选。preferred 仅软偏好；locked_product_id 非空限制此需求只能分配该 SKU。排除项 excluded_product_ids 为数组。默认 mandatory=true，其余数组默认 []，locked=null。quantity 1..10000；商品购买量也 1..10000。不推断营养/饱腹。人数建议仅草稿，可编辑。

任务完整对象：
```json
{"id":7,"user_id":4,"purpose":"三份水果","status":"active","budget_cents":1500,"excluded_product_ids":[],"task_revision":2,"cart_revision":0,"requirements":[{"key":"fruit","title":"水果","required_quantity":3,"unit_code":"piece","mandatory":true,"accepted_product_ids":[],"preferred_product_ids":[],"locked_product_id":null,"planned_quantity":3,"user_picked_quantity":0,"confirmed_allocated_quantity":0,"ordered_allocated_quantity":0,"paid_allocated_quantity":0}],"accepted_plan_id":21,"picked":{},"active_round":null,"order":null,"created_at":"2026-10-10T02:00:00+00:00","updated_at":"2026-10-10T02:00:00+00:00"}
```
budget_cents/accepted_plan_id/active_round/order 可 null。五类数量均为需求单位的覆盖量（封顶 required_quantity），不是五个布尔状态。confirmed_allocated 指当前共享购物车经规则分配的覆盖，包括手工目录入口，非声称所有实物被视觉验证；picked 是用户自报。planned 来源已接受方案，ordered/paid 来源订单快照。任务详情另含 activities 数组（最近 100 条）、plan 对象或 null、当前 catalog_fingerprint 字符串及 plan_stale 布尔值；已接受方案在车/商品资料变化后会失效，须重规划。

## 任务创建、恢复、生命周期

POST /api/shopping/tasks/preview，200，不持久化/不改车：
```json
{"purpose":"买3个水果","people":3}
```
```json
{"api_version":"1.0.2","draft":{"purpose":"买3个水果","budget_cents":null,"requirements":[],"excluded_product_ids":[]},"needs_confirmation":true,"warnings":["请添加并确认具体需求、单位与数量"],"source":"local_rules"}
```
只从已维护的 requirement_key/title/unit 和明确数字生成草稿；无法识别时 requirements=[]。people 可空，仅作可编辑数量建议，不能断言足够几人。输入也可带 requirements，原样校验生成草稿。无外部 AI 依赖。

POST /api/shopping/tasks，201（幂等重放 200）：
```json
{"purpose":"采购水果","budget_cents":1500,"requirements":[{"key":"fruit","title":"水果","required_quantity":3,"unit_code":"piece","mandatory":true}],"excluded_product_ids":[],"idempotency_key":"create-001"}
```
响应 {api_version,task}。key 1..128 字符，按用户+操作隔离；同 key 同规范请求重放，不同请求 409。每用户最多一个 active/awaiting_payment，复用现有共享车，不清空。GET /api/shopping/tasks/current 返回 {api_version,task:null|Task}。GET /api/shopping/tasks?cursor=0&limit=20 返回 {api_version,tasks:[],next_cursor:null|整数}；按 id 降序，cursor=0 首屏，后续 id<cursor，limit 1..100。GET /api/shopping/tasks/{id} 返回 {api_version,task}。

PATCH /api/shopping/tasks/{id}：{expected_task_revision:2,purpose?:string,budget_cents?:integer|null,requirements?:Requirement[],excluded_product_ids?:integer[]}；仅 active，可更改目标；旧方案失效。响应 {api_version,task}。POST /{id}/cancel 与 /{id}/archive：{expected_task_revision:2}；cancel 仅 active，awaiting_payment 先走原订单取消；archive 仅 completed/partial/cancelled；响应 {api_version,task}。

## 方案与取货

POST /api/shopping/tasks/{id}/plans 或 /replan：
```json
{"expected_task_revision":1,"objective":"save_money","reason":"库存变化"}
```
objective save_money/preference（默认 save_money）；replan 先最小化与已接受方案未锁定购买量的变化，再目标，保留当前车内确认量下界。reason 可空。响应：
```json
{"api_version":"1.0.2","plan":{"id":21,"task_id":7,"task_revision":1,"cart_revision":0,"catalog_fingerprint":"sha256...","solver_status":"OPTIMAL","objective":"save_money","total_cents":900,"items":[{"product_id":12,"name":"苹果","quantity":3,"price_cents":300}],"allocations":[{"requirement_key":"fruit","product_id":12,"sales_quantity":3,"supplied_quantity":3,"rule_id":5}],"explanations":[{"rule_id":5,"product_ids":[12],"outcome":"核实供给关系","source_revision":"sha256...","evidence_refs":["商家包装核对"]}],"diagnostics":[],"budget_counterfactual":null}}
```
无解 total_cents=null/items=[]，diagnostics 列出冲突；budget_counterfactual 可 {solver_status,required_budget_cents,verified_feasible:true}，仅去预算实际求解验证，OPTIMAL 才称最低。UNKNOWN 不伪称无解。方案还含 changes:[{product_id,before_quantity,after_quantity,quantity_delta}]（重规划差异，普通规划 []）、fixed_quantities:[{product_id,quantity}]（购物车保留下界）、objective_priority:string[]、objective_values:null|{total_cents,nonpreferred_sales_quantity,plan_change_quantity}；explanations 补充 input_refs:string[]、unit_code、units_supplied、sales_quantity、supplied_quantity、price_cents、stock_quantity 供客户端展开实际依据。GET /api/shopping/tasks/{id}/plans?cursor=0&limit=20 返回 plans/next_cursor 同任务分页。POST /api/shopping/tasks/{id}/plans/{plan_id}/accept：{expected_task_revision:1,expected_cart_revision:0}；检查方案任务/目录/车版本，接受只更新任务，不自动入车。响应 {api_version,task}。

POST /api/shopping/tasks/{id}/picked：{expected_task_revision:2,product_id:12,quantity:2}；quantity 为自报绝对销售数量，允许 0 撤销，不写购物车；响应 {api_version,task}。

POST /api/shopping/tasks/{id}/cart-items：{expected_task_revision:2,expected_cart_revision:0,product_id:12,quantity:2,reason:"人工数量修正",idempotency_key:"correct-1"}；absolute quantity，0 删除，事务记录活动并增版本，支持手动无硬件闭环。响应 {api_version,task,cart}；stock/active/exclusion 重新检查。

## 核验轮次与事件

POST /api/shopping/tasks/{id}/check-rounds：{expected_task_revision:2,mode:"device"}；mode device/manual，device 要求当前会话拥有绑定且设备 connected，manual 无硬件可用，只人工写量，无虚假视觉事件。响应 {api_version,round:{id:8,task_id:7,status:"active",mode:"device",started_at:ISO,closed_at:null,close_reason:null}}。每任务一个 active。开始提醒清空镜头由客户端实现，不假设系统检测到清空。

GET /api/shopping/check-rounds/{round_id}/events?cursor=0&limit=50：按内部 id 升序，id>cursor；返回 {api_version,round,events:[],next_cursor:最后id或原cursor}，每 1 秒轮询，关闭后可读历史，不要求 websocket。客户端通过完整 Task/round 判断版本与轮次状态。
```json
{"id":30,"round_id":8,"device_event_id":"uptime:3","class_label":"apple","source":"serial","received_at":"2026-10-10T02:00:00+00:00","status":"pending","candidates":[{"product_id":12,"name":"苹果","price_cents":300,"stock_quantity":10,"excluded":false}],"decision":null,"confidence":null,"image_alignment":"unavailable"}
```
id 是服务器事件 ID，URL 使用它；device_event_id 是原协议事件 ID，不能当实物身份。候选是接收时类别绑定快照，确认时重查；任务匹配仅解释排序，不是 SKU 身份证据。无逐次 confidence 时 null，不赋默认高分。最近画面沿用原 camera/video API，不能声称与事件对齐；不保存图片为视觉证据。

POST /api/shopping/check-events/{event_id}/decision：
```json
{"decision":"confirm","product_id":12,"quantity":1,"expected_task_revision":2,"expected_cart_revision":0,"idempotency_key":"decision-30"}
```
ignore 时 product_id=null、quantity=0；响应 {api_version,event,task,cart}。相同事件同规范请求重放原决策并返回最新 task/cart，不重复加购；不同 key/payload 决策冲突。确认与加车、活动和版本同一事务。不同原事件不会被当作同一实物自动去重。原同轮次 device_event_id 重复仅入队一次。POST /api/shopping/check-rounds/{round_id}/close：{reason:"用户结束"}，幂等返回 round，未决变 expired。释放/登出/会话失效/断线/uptime 回退/后端重启关闭旧轮次；旧事件不可确认，新轮次不会继承。

## 核对、下单与结果

POST /api/shopping/tasks/{id}/reconcile：{expected_task_revision:3,expected_cart_revision:1}。
```json
{"api_version":"1.0.2","reconciliation":{"token":"uuid","task_revision":3,"cart_revision":1,"catalog_fingerprint":"sha256...","solver_status":"OPTIMAL","complete":false,"total_cents":300,"over_budget":false,"requirements":[{"key":"fruit","required_quantity":3,"covered_quantity":1,"missing_quantity":2,"mandatory":true}],"allocations":[],"extras":[],"excluded_product_ids":[],"pending_event_count":0,"stock_conflicts":[]}}
```
最多保留覆盖，单个销售单位只分配一项消耗需求。token 无时间 TTL，绑定版本/目录；任何变更失效。pending_event_count>0 不允许下单，先确认/忽略/关闭。extras 为未分配销售数量的 product_id/quantity。

POST /api/shopping/tasks/{id}/checkout：{expected_task_revision:3,expected_cart_revision:1,reconcile_token:"uuid",allow_partial:true,checkout_token:"task-order-001"}。reconcile_token 必须字符串；checkout_token 沿用旧接口 [A-Za-z0-9][A-Za-z0-9._-]{0,127}。allow_partial 必须 JSON bool，缺少必需需求默认 false 409；超预算/排除/无库存必须修改条件或车再核对，不由 allow_partial 绕过。响应 201 {api_version,task,order}；重放同 token 200，不再创建，订单与任务版本/分配快照同事务。旧 /api/checkout 在活跃任务时返回 RECONCILE_REQUIRED，避免绕过快照。

支付/取消复用 POST /api/orders/{order_number}/pay {payment_method:"wechat_demo"} 和 /cancel（沿用既有枚举，演示支付；订单以 order_number 公开，不含内部数字 id）；GET /api/shopping/tasks/{id}/result 返回 {api_version,task,order,allocation_snapshot:null|object}。GET task/current/history/result 刷新订单衍生状态。取消订单不恢复车。五类覆盖量必须据订单快照而非当前车/当前单位规则推导。

## 可通行导航

POST /api/shopping/tasks/{id}/route：{expected_layout_revision:1,start:{floor_id:"floor-1",x:1,z:1},product_ids:[12]}。product_ids 可省略取已接受方案未自报取货项。起点来自用户，绝无 K230 自动定位。
```json
{"api_version":"1.0.2","route":{"status":"available","floor_id":"floor-1","start_source":"user","points":[{"floor_id":"floor-1","x":1.0,"z":1.0}],"pickup_points":[{"product_id":12,"floor_id":"floor-1","x":3.0,"z":1.0}],"distance_m":2.0,"distance_unit":"m","unreachable":[],"layout_revision":1,"navigation_revision":2,"warnings":[]}}
```
坐标为原地图 x/z（米），非像素。跨层返回多 floor_id 点及明确连接；无连接则 unreachable。status available/partial/unavailable；缺经核实通行配置/起点受阻/布局失效不能返回直线假路线。地图缺失或无法校验时 route 返回 unavailable、layout_revision=null（其余情况为整数）、distance_m=0、points=[] 并附原因；此降级不阻断任务/购物车/下单，商家保存导航在地图不可用时返回503 NAVIGATION_UNAVAILABLE。route 不承诺全局商品组合+路线联合最优。

## 商家维护（均 GET/PUT，PUT 后返回相同对象）

/api/admin/products/{id}/purchase-profile：
```json
{"profile":{"brand":null,"specification":null,"package_quantity":1,"unit_code":"piece","verification_source":"包装实查","verified":true}}
```
字段 brand/specification/package_quantity/unit_code/verification_source 可 null，verified=false 未核实；profile 不自动生成供给。GET 未维护返回 profile:null。

/api/admin/products/{id}/recognition-bindings：{bindings:[{class_label:"apple",active:true}]}；类别仅固件已有购物类别，否则400。GET 返回相同；允许多 SKU 绑定同类别。旧唯一 recognition_label 不变；新 SKU 在原商品创建使用唯一兼容标识，另设真实类别关系。

/api/admin/shopping/supply-rules：PUT {rules:[{product_id:12,requirement_key:"fruit",title:"水果",unit_code:"piece",units_supplied:1,verified:true,verification_source:"包装实查"}]}；整个集合替换，GET 带每项 id。未知/未核实关系不用于求解。unit_code 格式 [a-z][a-z0-9_]{0,31}；经核实具体单位、正整数换算由商家录入。首版无单位隐式换算。

/api/admin/shopping/substitution-rules：PUT {rules:[{source_product_id:12,target_product_id:13,requirement_key:"fruit",unit_code:"piece",units_supplied:1,verified:true,verification_source:"同需求供给核对"}]}；集合替换。替代仅为 accepted_product_ids 非空时扩展用户已授权候选关系；用户确认接受替代须将 target 加入 accepted_product_ids，求解前不会静默放宽硬条件。响应 GET 同结构，附 id。plans 返回 substitution_suggestions 数组但不会直接入车。units_supplied 表示目标 SKU 每个销售单位的经核实供给量；用户显式将 target 加入 accepted_product_ids 后，该规则可参与规划/核对，无需重复建目标供给。直接核实供给优先；替代解释 rule_type=substitution，rule_id 为负的替代规则 id（正数为 supply 规则），保留依据。accepted_product_ids=[] 不自动启用替代。

/api/admin/store-navigation：
```json
{"navigation":{"layout_revision":1,"verified":true,"verification_source":"门店人工检查","clearance_m":0.2,"grid_size_m":0.25,"fixture_rules":[{"id":"checkout","blocking":true}],"pickup_points":[{"product_id":12,"shelf_id":"shelf-1","floor_id":"floor-1","x":3.0,"z":1.0}],"connections":[]}}
```
GET 未维护 navigation:null；PUT 全量替换、navigation_revision 递增，响应 {api_version,navigation,navigation_revision}。walls/shelves 恒阻挡，fixtures 默认阻挡，可显式取消；pickup_points 必须货架外通行位置，服务核查。connections 每项 {id,from:{floor_id,x,z},to:{floor_id,x,z},distance_m:非负数} 双向，仅经维护连接可跨层，缺失不造路线。rotation 按原中心旋转几何，清距明确，4邻接路径不得斜向切角，连接及取货点验证失败 400。地图或 nav 未核实返回降级说明。

## 兼容及版本变更

无任务旧购物、设备、订单接口保持。核验 active 时 serial scan_event 持久化候选队列并且不自动加购；未 active 保留旧流程。串口线程只入队，不求解。同一商品不同 event_id 无身份去重保证；串口无协议重传也不承诺不丢事件。所有客户端不得按 task prior 自动确认 SKU。

后续契约变更先修改本文件/示例/后端测试并注明客户端影响；新增可选字段 patch，破坏字段/语义改 major。整合后的共享客户端明确接受已审核的1.0.0、1.0.1与1.0.2；未知补丁/次版本和主版本继续拒绝，后续发布须同步适配测试，不能默认兼容未审核版本。认证同时复用既有Web HttpOnly Cookie和X-Browser-Session，以及小程序用户令牌；真实临时后端已验证两种入口共享任务/购物车。

1.0.1 客户端影响（历史）：增加 task.catalog_fingerprint / plan_stale、plan.substitution_suggestions、explanation.rule_type 可选展示字段；沿用旧订单公开 order_number，支付枚举更正为 wechat_demo/alipay_demo；轮询游标不变。purchase profile / supply / substitution 均无隐式品牌识别与单位推断。偏好目标先减少非偏好分配销售单位再省钱；可选需求在主目标同分时尽量覆盖，省钱不会为可选项强制加购。重规划先最小化全方案未锁定数量改动，包含原方案额外项；已有购物车数量始终下界。


## 1.0.2 冻结补充（2026-10-10）

本节优先于上文旧示例。新客户端明确接受 1.0.0/1.0.1/1.0.2，其余拒绝。

GET `/api/shopping/task-catalog` 顾客认证，返回 `{api_version,catalog_fingerprint,inventory_snapshot_at,requirements,products,navigation_available,layout_revision,navigation_revision}`。requirements 每项 `{key,title,unit_code,supplies:[{product_id,rule_id,units_supplied,verification_source}]}`；仅经核实直接供给，按 key+unit 分组；products 仅上架商品，每项 `{product_id,name,price_cents,stock_quantity,purchase_profile,identity_notice}`。layout_revision为integer|null（地图无法校验时null），navigation_revision整数，navigation_available布尔。不返回商家账号、会话、导航原始配置或内部商品字段。profile 为 null 或 `{brand:string|null,specification:string|null,package_quantity:integer|null,unit_code:string|null,verified:boolean,verification_source:string|null}`，未知字段保持 null。目录没有可用规则时 requirements=[]，不得编造单位。

事件 candidates 原字段加 `purchase_profile`（上型）、`match_explanations:[{requirement_key:string,title:string,unit_code:string,units_supplied:integer,rule_id:integer,verification_source:string,preferred:boolean,locked:boolean,accepted:boolean}]`、`identity_notice:string`、`snapshot_at:ISO`。这些是事件接收时快照，展示须称“当时资料”；身份提示固定说明类别/业务匹配不能确证品牌规格，须人工核对。历史缺字段归一化为 null/[]/身份提示，snapshot_at 回落 received_at，绝不注入当前 profile。

GET `/api/shopping/tasks/{id}/check-rounds?cursor=0&limit=20` 返回 `{api_version,rounds:Round[],next_cursor:integer|null}`，按轮次 id 降序、所有权按任务用户检查，Round 稳定字段仍为 id/task_id/status/mode/started_at/closed_at/close_reason。

GET events 可加 `update_cursor=0`，返回 `{api_version,round,events,next_cursor,next_update_cursor:integer}`；此时 events 按持久化变化序号分页，每个事件有 `event_revision:integer`，新增、确认、忽略、关闭过期均进入增量，客户端按服务器事件 id 替换已有条目；next_update_cursor 保存变化序号，下次仅携带该游标，limit仍1..100。一页可多次出现同一事件（最新状态），应按 event_revision 去重。next_cursor 保留事件 id 游标兼容；不传 update_cursor 时仍为旧新增流。恢复轮次先 update_cursor=0 分页重放，不把事件 id 当变化序号。

`event_revision` 和 `next_update_cursor` **仅在明确请求 update_cursor 的增量响应中必填**。旧新增流不返回这两个字段；decision 的 `{api_version,event,task,cart}` 响应中 event 不含 event_revision。客户端确认/忽略应直接接受该事件当前状态，之后用增量流刷新变化版本，不能将成功的决策响应判为类型错误。关闭后恢复历史也应明确使用 update_cursor=0。

资料、供给、替代、导航中的 `verification_source` 为 string|null：verified=true 时必须有非空、至多500字符来源；verified=false 时可 null，表示尚无核实依据。未核实条目可以保存/重读，但不会参与供给求解或有效导航；保存草稿不等于完成核实。候选 match_explanations 与目录 supplies 只引用已核实规则，因此其中来源始终为非空字符串。客户端不能因草稿来源为空将成功保存或读取误报失败。

未核实供给的维护示例（请求使用刚读取的版本，响应版本仅为本例）：
```json
{"expected_configuration_revision":10,"rules":[{"product_id":12,"requirement_key":"fruit","title":"水果","unit_code":"piece","units_supplied":1,"verified":false,"verification_source":null}]}
```
```json
{"api_version":"1.0.2","configuration_revision":11,"rules":[{"id":5,"product_id":12,"requirement_key":"fruit","title":"水果","unit_code":"piece","units_supplied":1,"verified":false,"verification_source":null}]}
```

以上为1.0.2语义澄清，未增加必需请求字段或改变后端响应；客户端需按响应入口校验增量字段，并允许未核实草稿的空来源。

所有维护 GET/PUT 增加全局 `configuration_revision:integer`（初始0）；PUT **必须**带 `expected_configuration_revision:integer`，同一 SQLite BEGIN IMMEDIATE 事务比较并仅在整项成功时递增一次。缺字段400 INVALID_REQUEST，旧值409 STALE_CONFIGURATION；响应错误不改变任何配置/版本。旧无 revision 写调用须先 GET 再 PUT；旧 GET 与旧购物 CRUD 保持。

方案增加 `created_at:ISO|null,inventory_snapshot_at:ISO|null,stock_snapshot:[{product_id:integer,stock_quantity:integer,price_cents:integer,active:boolean}]`。新方案两时间为真实ISO，这些是求解输入快照，历史不得显示为当前库存；迁移前旧方案未记录时两时间null、stock_snapshot=[]、snapshot_notice:string说明未记录，绝不补当前资料。changes 每项原前后数量加 `reason:string`（用户原因及可核实的供给/库存/预算约束），不是臆测因果。task PATCH 保留 accepted_plan_id 及历史基准，`plan_stale` 也检查任务需求修订（接受方案本身递增版本、后续自报不使需求失效）；新增 `needs_replan:boolean` 与 `replan_basis_plan_id:integer|null`。改需求/恢复发现失效后客户端串行请求 replan；失败不回滚 PATCH，建议不自动接受/改车。

objective 增加 `less_walking`，请求必须包含用户确认 `start:{floor_id,x,z}` 和 `expected_layout_revision:integer`。缺导航/起点不可用时仍返回 plan，solver_status=UNKNOWN，items=[]，diagnostics 的 code=NAVIGATION_UNAVAILABLE，不返回伪路线。可行方案带 `walking_route:Route|null` 和 `walking_search:{candidate_product_ids:integer[],combination_limit:integer,evaluated_combinations:integer,feasible_combinations:integer,search_complete:boolean,global_optimality_proven:false,distance_model:string,time_limit_ms:integer,elapsed_ms:integer,termination_reason:string,seed_feasible:boolean}`，其它目标这两字段为 null。在约束内有界枚举数量组合，用共享分配核实预算/库存/锁定/排除/供给，再用当前维护 NavigationModel 实际路径比较（已确认车内数量不需重复取货）；数量范围从已有确认下界至当前库存/10000/此SKU相关需求销售量上界和历史方案量取适当上限，最多512组合且默认整体5000ms资源期限；先验证基础CP可行解路线保留可行seed，各组合分配最多150ms且不超过整体剩余时间，几何导航协作检查同一期限；范围内最佳也仅 FEASIBLE，截断无方案 UNKNOWN，仅实际 CP-SAT 证明采购不可行才 INFEASIBLE，导航不可达不是采购无解。重规划仍先最小改动，再路线距离、金额；声明路线网格/顺序求解限制，不声称联合全局最优。

稳定诊断为 `{code:string,requirement_key:string|null,detail:string}`；substitution_suggestions 为 `{id,source_product_id,target_product_id,requirement_key,unit_code,units_supplied,verified,verification_source}`（integer/string/bool 类型如规则）；核对 requirements 增加 title:string/unit_code:string，其它字段保持上文整数/bool；stock_conflicts 为 `{product_id:integer,reason:string}`；活动为 `{id:integer,kind:string,payload:object,revision_after:integer,created_at:ISO,summary:string}`，kind 为 patch/cancel/archive/accept_plan/picked/manual_quantity/event_confirm/event_ignore/checkout/order_active/order_completed/order_partial（历史未知 kind 保留并提供通用 summary）。payload 是各操作输入与结果审计，客户端不要假设所有 kind 具有同一结构。

示例增量：`{"api_version":"1.0.2","round":{"id":8,"task_id":7,"status":"closed","mode":"device","started_at":"2026-10-10T02:00:00+00:00","closed_at":"2026-10-10T02:01:00+00:00","close_reason":"用户结束"},"events":[{"id":30,"round_id":8,"device_event_id":"uptime:3","class_label":"apple","source":"serial","received_at":"2026-10-10T02:00:00+00:00","status":"expired","candidates":[],"decision":null,"confidence":null,"image_alignment":"unavailable","event_revision":2}],"next_cursor":30,"next_update_cursor":2}`。


1.0.2 核对稳定补充：`reconciliation.requirements[].surplus_quantity:integer` = max(0,该需求实际分配的 supplied_quantity 合计-required_quantity)，表示已核实销售包装供给过量，不是 extras、不是判定浪费。`reconciliation.budget_difference_cents:integer|null` = 实际购物车 total_cents - 当前已接受历史方案 total_cents；无方案或无方案金额为null，正数表示较原方案金额增加，不是预算余额。`reconciliation.plan_quantity_changes:[{product_id:integer,before_quantity:integer,after_quantity:integer,quantity_delta:integer}]` 比较已接受方案购买量与真实购物车销售量，只返回变化项；无基准[]。这表示SKU业务数量差异，不推断实际拿了哪个替代实物。核对示例（两件装需求3件）：`{"requirements":[{"key":"fruit","title":"水果","unit_code":"piece","required_quantity":3,"covered_quantity":3,"missing_quantity":0,"mandatory":true,"surplus_quantity":1}],"budget_difference_cents":300,"plan_quantity_changes":[{"product_id":12,"before_quantity":2,"after_quantity":3,"quantity_delta":1}],"extras":[{"product_id":12,"quantity":1}]}`，实际分配2包供给4件，另1包未分配，不自动称浪费。

walking_search.termination_reason 为 completed/combination_limit/time_limit/solver_limit/navigation_unavailable/procurement_infeasible；elapsed_ms为实际资源耗时、time_limit_ms为资源预算。search_complete只在枚举完成且无未知分配时true；枚举/时间截断保留已核实采购及路线的seed/best为FEASIBLE，没有可行结果则UNKNOWN。总体时间含构模/证据整理等固定开销，合作中断不保证操作系统实时硬截止。维护集合与地图revision在方案发布/接受/恢复失效判断时核对，防导航已改变后接受旧步行方案。

保留已接受历史方案时，planned_quantity只累加历史输入快照或历史解释明确记录且与当前需求一致的unit_code覆盖；同key单位未知/不一致时显示0并标plan_stale/needs_replan，不进行隐式换算。同单位数量修改按当前required_quantity封顶。ordered/paid覆盖按冻结订单requirements的key+unit读取，不用当前供给规则换算历史订单。
