# 智购视界省赛版商品视觉资产方案

制定日期：2026-09-02  
工作区：`E:\wulian_p\j-k`  
阶段：仅规划，不下载图片、不创建资源目录、不修改代码。

## 1. 本阶段结论

省赛第一优先级只制作 4 张核心商品图：

1. 笔记本电脑：数据库商品 ID `18`，SKU `1018`，识别标签 `laptop`，价格 `¥5,999.00`。
2. 鼠标：数据库商品 ID `19`，SKU `1019`，识别标签 `mouse`，价格 `¥59.00`。
3. 键盘：数据库商品 ID `20`，SKU `1020`，识别标签 `keyboard`，价格 `¥129.00`。
4. 瓶装饮料：数据库商品 ID `4`，SKU `1004`，识别标签 `bottle`，名称“矿泉水/瓶装饮料”，价格 `¥5.00`。

积分商城第二优先级制作 3 张礼品图：

- 礼品 ID `1`：定制保温杯，100 积分。
- 礼品 ID `2`：环保购物袋，60 积分。
- 礼品 ID `3`：品牌笔记本，40 积分。

苹果、香蕉、橙子、三明治、甜甜圈、袋装薯片等作为后续补充，不在本阶段扩张到几十张图片。测试商品不制作省赛视觉资产。

## 2. 统一视觉方向

目标是“商品展示图”，不是营销海报，也不是 AI 训练图：

- 画布比例统一 `1:1`，商品主体居中。
- 背景使用白色或极浅灰色，避免复杂桌面、人物和场景。
- 商品主体占画布约 `70%～82%`，四周保留安全边距。
- 使用正面或轻微三分之四视角，光照均匀，阴影自然且低对比。
- 不在图片内增加价格、积分、“热卖”“新品”等文字。
- 不使用复杂边框、渐变、装饰贴纸或营销角标。
- 四个核心商品尽量采用同一摄影/渲染模板：相同视角高度、主体比例、背景色和阴影方向。
- 图片只负责回答“这是什么”；商品名称、价格、库存和积分由小程序文本表达。

## 3. 核心商品图片建议

| 商品 | 资产键 | 推荐画面 | 必须避免 | 无品牌建议 |
|---|---|---|---|---|
| 笔记本电脑 | `product_laptop` | 薄型现代笔记本，屏幕与键盘完整可见，正面或约 15° 三分之四视角，合上或半开但轮廓清晰 | 办公桌场景、人物、屏幕营销文案、明显品牌 Logo、复杂 RGB 灯效 | 强烈建议无品牌或弱品牌设备 |
| 鼠标 | `product_mouse` | 简洁无线鼠标，约 30° 三分之四视角，轮廓和滚轮清楚，主体比例与键盘协调 | 手持场景、游戏宣传、灯光特效、品牌口号、过度反光 | 强烈建议无品牌 |
| 键盘 | `product_keyboard` | 完整键盘，轻微俯视或三分之四视角，长宽比例完整，和鼠标使用同一光照方向 | 裁掉边缘、复杂桌面、强烈 RGB、文字海报、人物 | 强烈建议无品牌或弱品牌 |
| 瓶装饮料 | `product_bottle_drink` | 单瓶完整展示，正面或约 10° 三分之四视角，瓶身居中，轮廓和液体颜色清楚 | 多瓶组合、品牌广告、价格文字、人物、复杂饮料场景、明显商标 | 首选无品牌通用饮料；品牌图必须有逐张授权证据 |

数码三件套的视角不要求完全相同，但应保持同一光照、背景、阴影和主体占比。瓶装饮料不应使用明显品牌包装来代替项目自有商品定义。

## 4. 推荐搜索关键词

搜索结果只用于寻找候选和研究构图，不能直接视为可使用素材。

### 笔记本电脑

- `minimal laptop product photo white background`
- `laptop isolated white background no logo`
- `generic laptop product render isolated`
- `简洁 笔记本电脑 白底 商品摄影 无品牌`

### 鼠标

- `wireless mouse product photo white background`
- `computer mouse isolated white background no logo`
- `minimal wireless mouse product render`
- `无线鼠标 白底 商品图 无品牌`

### 键盘

- `keyboard isolated white background no logo`
- `minimal computer keyboard product photo`
- `generic keyboard product render white background`
- `电脑键盘 白底 商品摄影 无品牌`

### 瓶装饮料

- `bottled drink product photo white background`
- `bottled beverage isolated white background generic`
- `generic bottled drink product render no logo`
- `无品牌 瓶装饮料 白底 商品图`

### 积分礼品

- `minimal thermal mug product photo white background`
- `reusable shopping bag isolated white background`
- `blank notebook product photo white background`
- `无品牌 保温杯 / 环保购物袋 / 笔记本 白底 商品图`

## 5. 互联网调研提炼的通用规律

本次调研关注的是图片如何服务移动端商品卡片，而不是复制某个品牌：

- Material 3 Cards 强调卡片内部的媒体、标题和辅助信息应有明确层级；因此图片不应塞入价格或促销文案。
- Apple HIG Images 强调图像应服务内容识别，适配容器并保持清晰一致；因此同一商品在首页、购物车、订单和商城应复用同一主视觉。
- Shopify 商品摄影资料普遍强调统一背景、光照、裁切和视角有助于比较商品；这适合本项目的 1:1 商品卡片。
- 移动端零售页面通常先让用户识别商品，再阅读名称、价格和状态；图片主体应足够大，但不能挤压价格和操作按钮。
- 数码产品适合无场景、轻微三分之四视角；饮料适合单瓶、完整轮廓、低反光白底图。两类商品都不应使用广告海报。

参考页面：

- [Material 3 Cards](https://m3.material.io/components/cards/overview)
- [Apple Human Interface Guidelines: Images](https://developer.apple.com/design/human-interface-guidelines/images)
- [Shopify: Product Photography](https://www.shopify.com/blog/product-photography)

## 6. 推荐图片来源与授权风险

| 来源 | 适合作用 | 授权风险判断 | 采用门槛 |
|---|---|---|---|
| Openverse | 寻找带许可元数据的候选图 | 聚合站不等于统一授权；每张图片许可可能不同 | 保存单张作品 URL、作者、原始许可证和下载日期 |
| Wikimedia Commons | 查询公共领域/CC 授权作品 | 需遵守单张作品的署名、相同方式共享或商标限制 | 确认文件页许可，保留许可证截图或文本记录 |
| Creative Commons 明确授权作品 | 可作为开放素材候选 | CC BY/SA/NC 等条款影响署名、改作和商业使用；比赛展示是否商业化应按最严格情况判断 | 优先 CC0/Public Domain；其他许可逐张法务确认 |
| Unsplash、Pexels、Pixabay | 视觉参考或候选图库 | 站点许可不替代单张图片、品牌、人物和商标审查；部分页面需要登录/有访问限制 | 仅在保存单张许可证据并确认可打包分发后采用 |
| 电商平台、搜索引擎、品牌官网 | 构图参考 | 图片版权和包装商标通常不属于项目方，不能因“能搜到”就使用 | 不作为最终素材 |
| 统一生成的无品牌商品图 | 无合适开放素材时的替代方案 | 需记录生成工具、模型条款和人工后处理；不能宣称是真实商品照片 | 统一生成 4+3 张，并在答辩中标注为展示素材 |

已核对的许可说明页面：

- [Creative Commons Licenses](https://creativecommons.org/share-your-work/cclicenses/)
- [Wikimedia Commons Licensing](https://commons.wikimedia.org/wiki/Commons:Licensing)
- [Wikimedia Commons: Reusing content](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia)

本项目不采用百度图片、淘宝、京东、拼多多、小红书或品牌官网图片作为最终素材，除非取得图片权利人明确的项目展示和再分发许可，并完成逐张记录。

## 7. 图片规格与性能预算

| 项目 | 计划值 |
|---|---|
| 比例 | `1:1` |
| 导出尺寸 | `640 × 640 px` |
| 格式 | 优先 `WebP`；只有确实需要透明背景时才用 PNG |
| 色彩 | sRGB |
| 单张大小 | 目标 `<150 KB`，尽量不超过 `200 KB` |
| 首批总量 | 7 张核心/礼品图目标 `<1.4 MB`；含占位图建议控制在 `<2 MB` |
| 裁切 | 统一中心裁切，主体不贴边 |
| 阴影 | 轻微接触阴影，避免黑色硬阴影 |
| 图片内文字 | 禁止价格、积分、营销标签和大段说明 |

进入仓库前需要检查：实际像素、文件字节数、WebP 解码、重复图片、透明边缘和移动端缩略清晰度。

## 8. 命名规范与稳定映射

逻辑资产键沿用项目语义，运行时映射仍以数据库 ID 为唯一主键：

| 业务 ID | 逻辑资产键 | 建议文件名 |
|---:|---|---|
| 18 | `product_laptop` | `product_18_laptop.webp` |
| 19 | `product_mouse` | `product_19_mouse.webp` |
| 20 | `product_keyboard` | `product_20_keyboard.webp` |
| 4 | `product_bottle_drink` | `product_4_bottle_drink.webp` |
| 1 | `reward_thermal_cup` | `reward_1_thermal_cup.webp` |
| 2 | `reward_shopping_bag` | `reward_2_shopping_bag.webp` |
| 3 | `reward_notebook` | `reward_3_notebook.webp` |

建议目录（确认后再创建）：

```text
wxapp/
  assets/
    products/
      product_18_laptop.webp
      product_19_mouse.webp
      product_20_keyboard.webp
      product_4_bottle_drink.webp
    rewards/
      reward_1_thermal_cup.webp
      reward_2_shopping_bag.webp
      reward_3_notebook.webp
    placeholders/
      product-placeholder.webp
      reward-placeholder.webp
```

禁止使用 `final.png`、`new.png`、`test.png`、`image1.png` 等不可维护名称。若未来商品名称或展示文案变化，ID 映射和文件名不应跟着改变。

## 9. 无品牌素材与统一生成方案

### 首选：互联网开放授权无品牌素材

适用于能找到 4 个核心商品且许可证据完整的情况。四张图必须经过同一套裁切、缩放、背景和阴影处理；不能把不同网站、不同风格的图片直接拼在一起。

### 备选：统一生成商品视觉

当开放素材无法同时满足风格统一和授权证明时，建议统一生成，而不是混用来源不明图片。生成约束：

- 同一画布、背景色、镜头高度和光照提示词。
- 只生成无品牌、无文字、无人物的商品主体。
- 对四个核心商品和三个礼品统一后处理与压缩。
- 保存生成记录、工具/模型条款、原始输出、后处理步骤和最终文件哈希。
- 在省赛材料中称为“统一商品展示视觉素材”，不称为真实商品摄影或 AI 训练数据。

## 10. 后续落地范围（本计划不执行）

用户确认方案并提供候选素材后，才进入落地阶段：

1. 建立本地 `wxapp/assets/products`、`rewards`、`placeholders` 目录。
2. 增加仅属于展示层的 ID 到本地资源映射，不修改数据库表和 API 契约。
3. 统一首页、智能购物当前商品、购物车、订单、订单详情和积分商城的图片组件/失败占位。
4. 为图片加载失败、文件不存在和空字段保留统一占位，不显示 broken image、`undefined` 或 `null`。
5. 检查同一商品跨页面是否始终使用同一张主视觉。
6. 运行小程序语法和回归测试，并在微信开发者工具完成视觉验收。

本阶段明确不修改 YOLO、训练数据、识别标签、Tracker、EventDetector、IoT 通信、购物车/订单/积分业务、价格、库存、数据库结构或 Flask API。

## 11. 待确认事项

进入素材落地前请确认：

1. 是否采用“开放授权无品牌素材优先，统一生成作为兜底”的方案。
2. 是否确认首批为 4 张核心商品图 + 3 张积分礼品图。
3. 是否接受 `product_<id>_<slug>.webp` 与 `reward_<id>_<slug>.webp` 的命名方式。
4. 若采用品牌饮料图，是否能提供明确的项目展示/再分发授权；否则默认使用无品牌瓶装饮料图。

确认前不下载图片、不修改代码、不增加 `image_url` 字段、不改变商品数据。
