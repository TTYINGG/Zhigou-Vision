# 智购视界商品视觉素材落地记录

实施日期：2026-09-02  
阶段状态：商品展示资源已落地，小程序与商家后台展示层已接入。

## 已完成

- 创建统一目录：`wxapp/assets/products/`、`wxapp/assets/rewards/`、`wxapp/assets/placeholders/`。
- 完成 4 张核心商品展示图：笔记本电脑、鼠标、键盘、瓶装饮料。
- 完成 3 张积分商城礼品展示图：定制保温杯、环保购物袋、品牌笔记本。
- 完成 2 张统一失败/缺图占位图：普通商品、积分礼品。
- 所有图片均为 `640 × 640`、1:1、WebP、RGB、`#F8FAF9` 极浅灰白背景。
- 建立展示层映射：`wxapp/assets/asset-map.json`。普通商品使用数据库 `product_id`，礼品使用数据库 `gift_id`，不按名称模糊匹配。

## 当前映射

| 数据类型 | ID | 当前资源 |
|---|---:|---|
| product | 18 | `assets/products/product_18_laptop.webp` |
| product | 19 | `assets/products/product_19_mouse.webp` |
| product | 20 | `assets/products/product_20_keyboard.webp` |
| product | 4 | `assets/products/product_4_bottle_drink.webp` |
| reward | 1 | `assets/rewards/reward_1_thermal_cup.webp` |
| reward | 2 | `assets/rewards/reward_2_shopping_bag.webp` |
| reward | 3 | `assets/rewards/reward_3_notebook.webp` |

缺图回退：`assets/placeholders/product-placeholder.webp`、`assets/placeholders/reward-placeholder.webp`。

## 质量检查结果

检查项目：

- 实际尺寸：全部 `640 × 640`。
- 文件格式：全部由 Pillow 成功以 WebP 编码并可重新解码。
- 背景：统一 `#F8FAF9` 极浅灰白，无透明边缘。
- 构图：商品主体居中，未裁切；核心商品和礼品均保留安全边距。
- 内容：无人物、无价格、无积分、无“热卖/新品/立即兑换”等营销文案；礼品仅保留允许的“智购视界”品牌字样。
- 风格：同一画布、背景、光照方向、阴影方向和低对比色调。
- 性能：单张均远低于 150 KB，首批总资源远低于 2 MB。
- 编码：使用 WebP 无损编码，确保 `#F8FAF9` 背景和商品边缘不因有损压缩发生偏色。

## 尚未执行

- 小程序商品展示已通过 `wxapp/utils/assets.js` 接入；商家后台商品表和库存卡片已接入缩略图。
- 未修改首页、智能购物、购物车、订单、订单详情或积分商城的业务逻辑。
- 未修改数据库、商品价格、库存、商品 ID、识别标签或 API 契约。
- 未修改 YOLO、Tracker、EventDetector、设备通信、购物车、订单或积分逻辑。
- 尚未在微信开发者工具中完成真机视觉验收；图片与页面资源路径已通过本地检查。

## 下一阶段前端接入建议

确认进入前端接入阶段后，只在展示层读取 `asset-map.json`：

1. 首页推荐、智能购物当前商品、购物车、订单和订单详情按 `product_id` 使用同一张普通商品图。
2. 积分商城按 `gift_id` 使用同一张礼品图。
3. 图片为空、路径不存在或加载失败时回退对应 placeholder。
4. 图片资源不写回数据库，不新增业务字段，不改变 API 返回结构。
5. 先接入 4 个核心商品和 3 个礼品，其他商品继续使用统一占位图。

本记录完成后停止在素材阶段，等待前端接入确认。
