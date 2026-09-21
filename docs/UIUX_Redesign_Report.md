# 智购视界 UI/UX Redesign Report

## 范围与冻结声明

本轮为展示层 redesign。登录、注册、Token、商品识别、YOLO、Tracker、EventDetector、CanMV、IoT 通信、Flask API、数据库、商品 ID/价格/库存、购物车、订单、支付、积分和商家规则均冻结。

## BEFORE -> AFTER

| Before | After |
| --- | --- |
| 消费者端存在技术字段和装饰性状态并列 | 主流程优先，技术信息只在设置/后台出现 |
| 页面 token 分散、阴影和圆角不一致 | 统一 `DESIGN.md` 的色彩、间距、圆角和阴影 |
| 商品资源为程序化扁平图，视觉不满足电商目录要求 | 资源目录与映射保留，待接入真实摄影/产品渲染素材 |
| 空态和错误态层级不稳定 | 统一“当前状态 + 下一步动作 + 可重试”表达 |
| 后台偏展示大屏 | 以商品、订单、会员、库存和识别状态为核心的高密度工作台 |

## 设计方向

最终采用 Minimal Smart Retail，完整规则见 [`DESIGN.md`](DESIGN.md)，方向比较见 [`DesignDirectionDecision.md`](DesignDirectionDecision.md)。

## 页面与组件改动

本轮已完成展示层升级：`wxapp/app.wxss` 统一浅灰绿画布、轻玻璃表面、按钮和输入控件；首页、智能购物、商品目录、购物车、订单、我的和积分商城分别收束了层级、圆角、阴影和状态表面。商家后台通过 `static/admin.css` 统一侧栏、指标卡、工作表面、筛选控件、表格行高、状态标签和弹窗视觉。

商品目录继续复用 `/api/products`、`/api/state` 和既有购物车接口；本轮未新增业务组件或修改数据结构。

## 视觉、动效与响应式

白色商品媒体 + `#F2F6F6` 画布 + 青绿色主行动 + 橙色积分语义；160-220ms 的轻量过渡；窄屏商品网格两列；固定底部操作区保留安全距离；状态始终有文字，不依赖颜色。

## Accessibility

所有操作目标至少 88rpx；图片使用统一比例和失败回退；错误、加载、禁用和成功状态保持稳定布局并提供文字反馈。

## 验证状态

- Skills：`ui-ux-pro-max`、`impeccable`、`design-consultation`、`design-shotgun`、`design-review`、`web-design-guidelines`、`react-bits`、Karpathy style 在当前环境未发现；官方技能列表因网络 TLS 错误无法拉取，故标记 `unavailable`，不阻塞本地实施。
- 技术栈：原生微信小程序 + Flask/Jinja，无 `package.json`，React Bits 不适用。
- 小程序全部页面 JavaScript 语法检查通过：`Get-ChildItem wxapp -Recurse -Filter *.js | ... node --check`。
- 小程序定向测试：`python -m pytest tests/test_wxapp.py -q`，`37 passed`。
- 全量测试：`python -m pytest tests -q`，`485 passed`。
- 微信开发者工具真机视觉验收：`NOT VERIFIED`。
- 后台管理页浏览器回归：`node tests/browser_admin.cjs`（Chrome，`1440x900` 和 `390x844`）通过。
- Dashboard 浏览器回归：`NOT VERIFIED`；`tests/browser_dashboard.cjs` 在当前运行态长时间无响应后中止，未据此声称通过。
- 本轮未修改后端、数据库、API、AI、IoT、购物车/订单/积分业务规则。
