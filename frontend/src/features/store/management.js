const field = (key, label, type = "text", extra = {}) => ({
  key,
  label,
  type,
  ...extra,
});
const column = (key, label, money = false) => ({ key, label, money });
const imageColumn = (kind) => ({ key: `image-${kind}`, label: "图片", image: kind });
export const management = {
  products: {
    endpoint: "/admin/products",
    key: "products",
    label: "商品",
    columns: [
      column("name", "商品名称"),
      imageColumn("product"),
      column("sku", "SKU"),
      column("category", "分类"),
      column("price_cents", "价格", true),
      column("stock_quantity", "库存"),
      column("active", "状态"),
    ],
    fields: [
      field("name", "商品名称"),
      field("sku", "SKU 编码"),
      field("recognition_label", "识别标签"),
      field("recognition_mode", "识别方式", "select", {
        options: [
          ["vision", "视觉识别"],
          ["qr", "二维码"],
        ],
      }),
      field("price_cents", "价格（分）", "number", { min: 1 }),
      field("stock_quantity", "初始库存", "number", {
        min: 0,
        createOnly: true,
      }),
      field("stock_warning", "库存预警值", "number", { min: 0 }),
      field("category", "商品分类"),
      field("unit", "销售单位"),
      field("purpose_tags", "用途标签"),
      field("description", "商品描述", "textarea"),
      field("shelf_id", "地图货架", "shelf"),
      field("level", "层数（如第1层）"),
    ],
  },
  gifts: {
    endpoint: "/admin/gifts",
    key: "gifts",
    label: "礼品",
    columns: [
      column("name", "礼品名称"),
      imageColumn("reward"),
      column("points_cost", "所需积分"),
      column("stock_quantity", "库存"),
      column("active", "状态"),
    ],
    fields: [
      field("gift_code", "礼品编码"),
      field("name", "礼品名称"),
      field("description", "礼品介绍", "textarea"),
      field("points_cost", "所需积分", "number", { min: 1 }),
      field("stock_quantity", "初始库存", "number", {
        min: 0,
        createOnly: true,
      }),
    ],
  },
  inventory: {
    endpoint: "/admin/inventory",
    key: "products",
    label: "库存",
    columns: [
      column("name", "商品名称"),
      column("stock_quantity", "当前库存"),
      column("stock_warning", "预警值"),
      column("stock_status", "库存状态"),
    ],
    hint: "商品库存调整后立即生效。礼品库存请到「积分礼品」调整。",
  },
  logs: {
    endpoint: "/admin/inventory/logs",
    key: "logs",
    label: "流水",
    columns: [
      column("product_name", "商品 / 礼品"),
      column("change_quantity", "数量变动"),
      column("reason", "原因"),
      column("source", "来源"),
      column("created_at", "时间"),
    ],
  },
  knowledge: {
    endpoint: "/admin/knowledge",
    key: "documents",
    label: "知识资料",
    columns: [
      column("title", "资料标题"),
      column("source", "资料来源"),
      column("updated_at", "更新时间"),
    ],
    fields: [
      field("title", "资料标题"),
      field("source", "资料来源"),
      field("content", "资料正文", "textarea"),
    ],
  },
  members: {
    endpoint: "/admin/members/overview",
    key: "users",
    label: "会员",
    columns: [
      column("nickname", "昵称"),
      column("points", "积分"),
      column("active", "状态"),
    ],
    hint: "商家查看会员汇总；会员账号资料和权限由管理员在「账号与角色」中管理。",
  },
  users: {
    endpoint: "/admin/users",
    key: "users",
    label: "账号",
    columns: [
      column("username", "账号"),
      column("nickname", "昵称"),
      column("roleLabel", "角色"),
      column("points", "积分"),
      column("active", "状态"),
    ],
    fields: [
      field("username", "登录账号"),
      field("nickname", "昵称"),
      field("password", "初始密码", "password", { minlength: 6 }),
      field("phone", "手机号"),
      field("role", "账号角色", "select", {
        options: [
          ["user", "普通用户"],
          ["merchant", "商家"],
          ["admin", "管理员"],
        ],
      }),
    ],
  },
};
