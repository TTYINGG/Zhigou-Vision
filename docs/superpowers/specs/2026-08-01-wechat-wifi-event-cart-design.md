# 微信小程序、WiFi 视频与扫描事件购物车设计

## 目标

在不破坏现有 K230 USB 串口购物车链路的前提下，增加微信小程序前端、板载 WiFi 视频入口和“扫描一次加入、离开画面不删除、前端手动减少”的购物车语义。

## 当前边界

- K230 仍负责摄像头、YOLO 识别和 LCD 显示。
- USB 串口仍用于识别结果、设备心跳和兼容的 Base64 快照。
- 板载 WiFi 目前只验证到已连接热点并获得 IP，尚未验证 CanMV 版本中的视频服务 API。
- 未经 CanMV IDE 实机验证的 WiFi、HTTP、MJPEG 或 RTSP 代码不得写入 `/sdcard/main.py`。
- WiFi 密码不进入仓库、代码或测试数据。

## 架构

```text
K230
  ├── USB CDC serial: heartbeat, scan events, legacy snapshots
  └── onboard WiFi: optional MJPEG/RTSP video stream
          ↓
Windows host
  ├── Flask + SQLite: cart, products, orders, voice, APIs
  └── optional video gateway: converts or proxies the verified stream
          ↓
Browser dashboard / WeChat Mini Program
```

网络视频和购物车识别结果是两个独立通道。网络视频不可用时，网页继续使用已有低频串口快照；扫描事件和订单接口不依赖视频播放成功。

## 购物车语义

### 扫描事件

设备端在同一个商品连续稳定出现时发送一次事件：

```json
{
  "type": "scan_event",
  "label": "apple",
  "event_id": "device-sequence-001",
  "confidence": 0.91
}
```

主机端校验 `label`、`event_id` 和数量规则。相同 `event_id` 只处理一次；事件成功后增加对应视觉商品数量。商品从镜头中移开不会触发删除。

设备端在下一次“稳定识别”前解除本地锁定，因此同类商品再次进入扫描区时可以产生新的事件。旧的 `snapshot` 消息仍保留兼容；旧快照模式继续使用原来的同步删除语义，便于回退和模拟测试。

### 手动修改

主机端提供按商品减少和删除接口。减少只影响购物车中视觉识别来源的数量，数量变为零时删除购物车行；二维码来源的历史兼容逻辑保持不变。结算、清空和订单生成继续由现有数据库事务负责。

## 微信小程序

新增 `wxapp/` 独立前端，不把微信运行时代码混入 Flask 模板。页面包括：

- `pages/cart`: 视频区域、设备状态、商品数量、总价、加减和结算；
- `pages/orders`: 最近订单和订单详情；
- `pages/settings`: 主机 API 地址和视频地址配置、连接测试。

小程序通过现有及新增 Flask JSON API 获取状态。局域网开发允许在开发工具中关闭合法域名校验；正式真机或发布版本需要 HTTPS 请求域名，不能依赖 `127.0.0.1`。

视频组件使用可配置地址：验证过的 HTTP/MJPEG 地址可直接作为图片流或视频入口；RTSP 地址不直接交给小程序，而由电脑端网关转换为小程序能访问的 HTTPS 视频地址。视频失败只显示视频错误，不影响购物车状态。

## API 约定

新增或扩展以下接口：

```text
POST /api/scan-event
POST /api/cart/items/<product_id>/decrement
POST /api/cart/items/<product_id>/remove
GET  /api/video/config
```

接口响应统一包含当前状态或明确的错误信息。`/api/state` 继续是网页和小程序的主状态接口。

## 错误处理

- 未知识别标签不会计价，进入 `unknown_labels`。
- 重复 `event_id` 返回当前状态并标记 `ignored: true`，不重复加购。
- 视频流断开只更新视频状态，不把正常 USB 设备标记为离线。
- WiFi 尚未验证时，视频配置返回 disabled/fallback 状态，不伪造在线视频。
- 小程序请求失败显示“电脑端服务未连接”等具体状态，保留重试入口。

## 测试与验收

主机端需要覆盖：

1. 合法扫描事件增加一次商品；
2. 重复事件不重复增加；
3. 商品离开画面不会减少数量；
4. 手动减少和删除正确更新总价；
5. 未知标签、缺失标签、非法事件被拒绝；
6. 旧快照接口行为不回归；
7. 视频配置缺失时前端回退到串口快照。

微信小程序需要用开发者工具验证首页、订单页、手动减少和 API 失败提示。真实 K230 验收单独执行：在 CanMV IDE 中验证 WiFi 视频示例、用 VLC 或浏览器确认连续播放，再决定是否合并进 `/sdcard/main.py`。
