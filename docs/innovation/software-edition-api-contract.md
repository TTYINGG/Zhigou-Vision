# 纯软件版接口调整

2026-10-14，软件版本 3.0.0，`build_id=zhigou-software-v3`。任务与知识的保留字段沿用 `api_version=1.0.2`、`bridge_version=1.1.0`；下列退役能力属于有意的不兼容调整，后端、Web 与小程序应同步更新。原契约中的设备部分作为历史记录保留，以本文为准。

## 服务与目录

- GET `/api/health`：`{ok:true,edition:"software",server:{build_id,started_at}}`。不返回设备、串口或画面状态，不连接任何外设。
- GET `/api/state`：保留 `cart`、`orders`、`user`、`message`、`mode:"shopping"`、服务标识；移除 device/camera/video/qr/unknown_labels/ignored。
- POST `/api/admin/products`：正常录入 SKU、名称、价格、库存、销售单位等即可，不要求 recognition_label/recognition_mode。历史数据库的识别列作为兼容存储保留，新商品内部生成索引，不代表识别功能。
- POST `/api/cart/items/{product_id}/add`：按精确商品 ID 加一个销售单位，与历史商品录入模式无关；校验商品在售及剩余库存。不会因共同类别或名称写入另一个 SKU。减量、移除、清空、下单、订单、积分接口继续使用原有形式。

金额仍为整数分，数量仍为整数销售单位；入车不代表库存已经预留，任务结算和创建订单会重新检查。普通购物入口存在当前任务时，仍需从任务入口核对下单，不能绕过差异核验。

## 商品核对

- POST `/api/shopping/tasks/{id}/check-rounds`：只支持 `mode:"manual"`，省略时同样为 manual；需要有效会话及 expected_task_revision。device 模式返回 HTTP 410 FEATURE_RETIRED。
- 同账号双端共用人工核对轮次，另一端可读取并结束，不再有设备绑定/占用要求。不同账号仍无法访问他人的轮次。
- POST `/api/shopping/tasks/{id}/cart-items`：复用原绝对数量写入、任务/购物车 revision、幂等键、原因和活动记录。0 表示移除，需要用户主动确认。用户自报已取、入车数量、已下单与已支付覆盖量继续分开。
- 核对历史及 GET `/api/shopping/check-rounds/{id}/events` 保留只读，以展示旧已确认来源；不再产生新视觉类别事件。最新核对、过期 token、未买齐确认、完整/部分结果和演示支付语义保持。

## 退役输入

以下历史接口返回 HTTP 410：`{api_version:"1.0.2",error_code:"FEATURE_RETIRED",error:中文说明}`，不读画面、不写购物车、不生成事件：

- `/api/snapshot`、`/api/scan-event`
- `/api/cart/device/*`、`/api/admin/device*`
- `/api/camera/*`、`/api/video/*`
- `/api/admin/products/{id}/recognition-bindings`
- `/api/shopping/check-events/{id}/decision`

新版共享客户端也会在类别映射/事件决策调用时直接提示退役，不发送写请求。历史未知结果的重试收到410会清理本地待重试写意图；正常任务、确认草稿与订单的幂等键不变。

旧串口、视频环境变量不再参与启动；CLI 删除 `--hardware` 和串口选项。不得使用模拟识别代替正式目录选购。旧模拟页面、固件、收帧模块及专用依赖从软件发行中移除。

## 数据迁移

初始化结束旧活动轮次，未决旧设备事件标为 expired；历史已确认事件、活动、商品 ID、订单、知识快照、供给与地图规则保留。不会把未决输入转成购物车数量，也不删除已有购物车。历史列/表保留用于兼容与追溯，不重新生成识别关系。

知识库的一次性版本4只替换完全未修改的旧模拟器操作说明，商家编辑和已删除资料保持；其他知识及已确认任务来源不会重写。升级前备份业务数据库，升级后在真实手机验证新页面与跨端恢复。
