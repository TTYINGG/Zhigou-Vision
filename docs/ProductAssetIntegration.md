# 商品图片整理结果

整理日期：2026-09-03

## 已完成

- 来源目录：`wxapp/assets/picture/`
- 共整理 32 张普通商品图片，覆盖当前数据库商品 ID `1–32`。
- 每张输出为 `640 × 640`、RGB、WebP，浅灰白背景，居中留白。
- 小程序资源：`wxapp/assets/products/product_<id>.webp`
- 商家后台资源：`static/images/products/product_<id>.webp`
- 小程序通过 `wxapp/utils/assets.js` 和 `wxapp/assets/asset-map.json` 映射；商家后台商品管理表使用同一 ID 路径显示缩略图。
- 历史兼容 ID `1001–1031` 仍保留；当前 ID `1–32` 优先使用同名资源。
- 核心商品 ID `18/19/20/4` 分别使用笔记本电脑、鼠标、键盘和矿泉水图片。

## 缺少的图片

积分礼品专用图片尚未提供，继续使用原有回退图：

- `reward_1_thermal_cup.webp`：定制保温杯（当前为回退视觉资源）
- `reward_2_shopping_bag.webp`：环保购物袋
- `reward_3_notebook.webp`：品牌笔记本

旧 QR 商品（平板电脑、盒装牛奶、纸巾、袋装薯片、中性笔）也没有对应上传图，继续使用占位图。

## 验证

- 32 张普通商品图片均可正常解码，尺寸均为 `640 × 640`。
- `tests/test_wxapp.py tests/test_admin_backend.py`：`57 passed`。
- 小程序页面 JS 与商家后台 `static/admin.js` 语法检查通过。
