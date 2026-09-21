# 智购视界商品视觉素材来源记录

记录日期：2026-09-02  
用途：省赛现场展示、项目 Demo、微信小程序 UI 展示。  
素材性质：统一处理的真实商品摄影/产品渲染展示视觉，不是 AI 训练数据。

## 统一生成方式

- 处理工具：Python 3 + Pillow。
- 处理脚本：`work/prepare_retail_assets.py`。
- 处理方式：基于真实商品摄影/透明产品渲染候选，统一中心裁切、浅灰背景、主体比例、柔和接触阴影和 WebP 压缩；不将结果描述为原始摄影。
- 统一画布：`640 × 640 px`、1:1、sRGB、RGB WebP，背景为 `#F8FAF9`。
- 统一处理：主体居中、主体约 70%～82% 视觉占比、极浅灰白背景、底部低对比软阴影、WebP 无损编码、无价格/积分/促销角标。
- 礼品品牌字样：仅在礼品主体上使用“智购视界”，不包含兑换积分、价格、立即兑换等 UI 信息。
- 生成日期：2026-09-02。
- 后处理：Pillow 生成后直接以 WebP 编码；未叠加营销文案、未使用品牌官网图片、未混用电商平台图片。

## 资产明细

| 文件 | 对应 ID | 商品名称 | 来源类型 | 原始来源 | 作者/生成方式 | 使用依据 | 可修改 | 项目展示 | 打包到小程序 |
|---|---:|---|---|---|---|---|---|---|---|
| `wxapp/assets/products/product_18_laptop.webp` | 18 | 笔记本电脑 | Wikimedia Commons 候选 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:Laptop_der_Marke_exone_go_20240203_HOF06886_RAW-Export_000276.png | PantheraLeo1359531；CC BY 4.0 候选，去除透明黑底并统一裁切 | 可修改 | 项目展示 | 打包前需遵循原许可 |
| `wxapp/assets/products/product_19_mouse.webp` | 19 | 鼠标 | Wikimedia Commons 候选 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:A_black_wireless_computer_mouse.jpg | Pixloom；CC BY-SA 4.0 候选，统一裁切并去除品牌区域风险 | 可修改 | 项目展示 | 打包前需遵循原许可 |
| `wxapp/assets/products/product_20_keyboard.webp` | 20 | 键盘 | Wikimedia 候选透明产品图 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:Computer_keyboard_US.svg | 公共资料候选，统一浅灰背景和比例 | 可修改 | 项目展示 | 需复核原许可 |
| `wxapp/assets/products/product_4_bottle_drink.webp` | 4 | 矿泉水/瓶装饮料 | Wikimedia Commons CC0 候选 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:A_bottle_of_cold_water_with_droplets.jpg | Philsacor；CC0 候选，中心裁切、背景统一 | 是 | 是 | 是 |
| `wxapp/assets/rewards/reward_1_thermal_cup.webp` | 1 | 定制保温杯 | Wikimedia Commons 候选 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:16oz_travel_mug.jpg | 真实保温杯摄影候选，裁切背景；第三方字样不作为品牌声明 | 可修改 | 项目展示 | 需复核原许可 |
| `wxapp/assets/rewards/reward_2_shopping_bag.webp` | 2 | 环保购物袋 | Wikimedia Commons 候选 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:30x-Shopping-Bag.png | 购物袋产品图候选，统一背景和比例 | 可修改 | 项目展示 | 需复核原许可 |
| `wxapp/assets/rewards/reward_3_notebook.webp` | 3 | 品牌笔记本 | Wikimedia Commons 候选 + 本地统一处理 | https://commons.wikimedia.org/wiki/File:Blank_Notebook.jpg | 空白笔记本候选，统一背景和比例；未添加品牌文字 | 可修改 | 项目展示 | 需复核原许可 |
| `wxapp/assets/products/product_29.webp` | 29 | 剪刀 | 用户提供图片 + 本地统一处理 | `wxapp/assets/picture/product_29_scissors.png` | 用户于 2026-09-03 提供；Pillow 等比缩放、居中排版和 WebP 压缩 | 项目内使用 | 项目展示 | 是 |

## 占位资产明细

| 文件 | 用途 | 来源/生成方式 | 可修改 | 项目展示 | 打包到小程序 |
|---|---|---|---|---|---|
| `wxapp/assets/placeholders/product-placeholder.webp` | 普通商品缺图、路径不存在或加载失败的统一回退 | 本地程序化生成，青绿色标识 | 是 | 是 | 是 |
| `wxapp/assets/placeholders/reward-placeholder.webp` | 积分礼品缺图、路径不存在或加载失败的统一回退 | 本地程序化生成，橙色标识 | 是 | 是 | 是 |

## 生成提示词摘要

本批不是 AI 生成，因此没有模型提示词。对应的视觉规格摘要为：

> 640×640 square Studio catalog product render, #F8FAF9 light gray-white background, centered unbranded object, approximately 75% canvas occupancy, soft diffused studio light, subtle low-contrast bottom contact shadow, clean Apple/Logitech-inspired modern retail UI asset, no people, no scene, no price, no promotional text, no watermark.

数码商品分别绘制无品牌笔记本电脑、无线鼠标、完整键盘；饮料绘制单瓶无品牌瓶装饮料；礼品绘制带“智购视界”字样的保温杯、购物袋和笔记本。

## 授权与使用说明

本批图片没有下载外部图片，不依赖百度、淘宝、京东、拼多多、小红书或品牌官网图片。因为是项目内自行生成的程序化展示素材，不存在外部摄影作者或外部许可证需要登记；后续若替换为互联网素材，必须重新记录单张来源、作者和许可。

“可修改/可展示/可打包”表示本项目对自行生成文件的工程使用意图，不代表任何第三方素材授权。图片不能被描述为真实商品摄影，也不能被当作 AI 识别训练样本。
