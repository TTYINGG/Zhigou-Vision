# 省赛升级前备份记录

> 日期：2026-09-01
> 目的：记录升级前的代码和数据边界，防止页面优化误伤核心链路。

## 1. Git 状态

- 当前分支：`codex/smart-cart-intelligence-upgrade`
- 升级前 HEAD：`07f0347 docs: design demo payment flow`
- 工作区：存在此前形成的未提交修改和新增文件。
- 处理原则：不使用 `git reset --hard`、`git checkout --` 或其他破坏性命令；此前改动视为项目当前基线的一部分。
- 本记录不创建新的 Git tag，因为当前工作区不是干净状态，创建 tag 不能完整代表所有未提交文件。

## 2. 核心文件 SHA-256

以下哈希用于后续判断核心文件是否被意外覆盖。升级过程若有必要修改，应在实施报告中记录新哈希。

| 文件 | SHA-256 |
| --- | --- |
| `app.py` | `3D68B7EC270FBF8CF339D22EBD20955B621D13D27CDCC72585D0B60ADEFDB17F` |
| `database.py` | `7F34C5BA992F0BB7A75C69F72041F11B92BA07E636E7A8154166C616BC8C2ACF` |
| `deepseek_service.py` | `9271EDA7FCC8C8219C629BFA7438075692333476D062E07F800783185A50FF7B` |
| `device/main.py` | `119917311BB90297F46A7D8F2A0CF82E07133065ED808C693BE4B036C5379015` |
| `templates/index.html` | `49E6082B4822319DC8CD00371E055ED704B7E0404B153EED8B929253ED0D608B` |
| `templates/admin.html` | `60FD06F1EE1A1E01AB3F6FED43CC1BC9F930EF75EE15A7FCEFAC12C54D0E5A4B` |
| `static/app.js` | `366D89039014CEC223EE9667E90159209DCFC9BF214C93211D49B272B80F3C23` |
| `static/admin.js` | `EFA8EED654F0015EEC4A53398271456A16B9B15E34293D88B6C842C2922AB301` |
| `static/style.css` | `9F0FF961D5334BA30C66037E300E6D3BC1EB8E5B63E47F7DD9D8316E797F1BFB` |
| `static/admin.css` | `B44830502DC67A445A7A4DA7041B30BCF1C94364D3B2767F473A141A889CEA6B` |
| `wxapp/app.json` | `74A72D6ACA2A171E6C0919929EFA41748ABD6BAF5C9BEAA1A8C3E756F8B9CF14` |
| `wxapp/pages/cart/index.js` | `D4772412AF140483F1435B263A9168A70B7780B462A2A50CB6DFD494A081F68F` |
| `wxapp/pages/member/index.js` | `9C53BE3330BCBEF5023F8A523A8D8A0B0FA8C1A37FA8CB8A9260EA425093BC85` |
| `wxapp/pages/points-mall/index.js` | `122C7396D27F4AE4C1763AC857335FC06B4D97EA2A280AC9A2BF19AFC5067A9E` |

## 3. 不得破坏的接口边界

- CanMV 设备识别、稳定帧、scan-event 和串口/WiFi 视频协议。
- `CartRuntime` 的设备事件、购物车、结算和支付调用方式。
- 用户端认证令牌和用户隔离规则。
- `/api/state`、`/api/cart/*`、`/api/checkout`、`/api/orders/*`、`/api/member/*`。
- 商家后台现有 `/api/admin/*` 数据接口，除非后续明确确认增量修改。

## 4. 数据保护

- `smart_cart.db` 是当前运行数据库，不在升级前删除。
- 测试必须使用 `work/` 下临时数据库，避免污染真实演示订单。
- 不在文档、前端或提交中写入 DeepSeek API Key。
- 任何数据库迁移都必须先备份数据库文件，并增加迁移测试。

## 5. 本阶段实际变更

本阶段仅新增产品分析和规划文档，不修改核心 Python、设备端、HTML、CSS、JavaScript 或数据库文件。
