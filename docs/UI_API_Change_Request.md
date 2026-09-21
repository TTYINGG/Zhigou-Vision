# UI API Change Request

## 目的

商家后台需要管理积分礼品：新增、编辑、停用/启用，以及入库和出库。现有接口仅能读取礼品，无法完成这些后台操作。

## 当前缺口

- `/api/admin/members/overview` 只能返回礼品列表。
- 没有礼品新增、编辑、上下架接口。
- 没有礼品库存调整接口。

## 本次新增

- `POST /api/admin/gifts`
- `PUT /api/admin/gifts/<gift_id>`
- `POST /api/admin/gifts/<gift_id>/disable`
- `POST /api/admin/gifts/<gift_id>/enable`
- `POST /api/admin/gifts/<gift_id>/stock`

接口仅面向商家后台，复用现有 `gifts` 表字段，不改变兑换接口、兑换规则或数据库结构。

## 页面

- 商品管理：积分礼品新增、编辑、停用/启用。
- 库存管理：积分礼品入库、出库。

## 兼容性

现有 `/api/gifts`、`/api/member/redeem` 和用户端积分商城保持不变。
