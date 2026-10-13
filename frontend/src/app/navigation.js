export const roles = { user: "普通用户", merchant: "商家", admin: "管理员" };
export const homeFor = (role) =>
  role === "user"
    ? "/shop/home"
    : role === "merchant"
      ? "/manage/home"
      : "/system/home";
const staff = ["merchant", "admin"];
const all = ["user", ...staff];
// A single source for routes, navigation, breadcrumbs, home shortcuts and search.
export const pages = [
  ["shop/home", "购物首页", "购物服务", "Home", ["user"], "Home"],
  ["shop/catalog", "商品目录", "购物服务", "ShoppingBag", ["user"], "Catalog"],
  ["shop/guide", "智能导购", "购物服务", "Sparkles", ["user"], "Guide"],
  ["shop/task-draft", "采购需求确认", "购物服务", "List", ["user"], "KnowledgeDraft"],
  ["shop/task", "智购任务助手", "购物服务", "List", ["user"], "TaskAssistant"],
  ["shop/map", "门店地图", "购物服务", "Map", ["user"], "Map"],
  ["shop/cart", "我的购物车", "购物服务", "ShoppingCart", ["user"], "Cart"],
  ["shop/orders", "我的订单", "我的账户", "Receipt", ["user"], "Orders"],
  ["shop/member", "积分与兑换", "我的账户", "Gift", ["user"], "Member"],
  ["manage/home", "经营概览", "门店经营", "LayoutDashboard", staff, "Home"],
  ["manage/products", "商品管理", "商品与库存", "Package", staff, "Manage"],
  ["manage/inventory", "库存管理", "商品与库存", "Warehouse", staff, "Manage"],
  ["manage/logs", "库存流水", "商品与库存", "List", staff, "Manage"],
  ["manage/gifts", "积分礼品", "商品与库存", "Gift", staff, "Manage"],
  ["manage/orders", "销售订单", "门店经营", "Receipt", staff, "Orders"],
  [
    "manage/analytics",
    "销售分析",
    "门店经营",
    "ChartColumn",
    staff,
    "Analytics",
  ],
  ["manage/members", "会员概览", "门店经营", "Users", staff, "Manage"],
  ["manage/assistant", "经营助手", "门店经营", "Sparkles", staff, "Guide"],
  ["manage/map", "地图与货架", "门店配置", "Map", staff, "Map"],
  ["manage/scenarios", "采购场景模板", "门店配置", "BookOpen", staff, "KnowledgeScenarios"],
  ["manage/knowledge", "知识库管理", "门店配置", "BookOpen", staff, "Manage"],
  ["manage/rag", "导购检索演示", "门店配置", "Search", staff, "Guide"],
  ["manage/device", "设备监控", "门店配置", "Camera", staff, "Device"],
  ["manage/task-data", "任务业务资料", "门店配置", "List", staff, "TaskManage"],
  ["system/home", "管理首页", "系统管理", "Shield", ["admin"], "Home"],
  ["system/users", "账号与角色", "系统管理", "UserCog", ["admin"], "Manage"],
  ["account/profile", "个人设置", "我的账户", "Settings", all, "Profile"],
].map(([path, title, group, icon, roles, view]) => ({
  path: `/${path}`,
  title,
  group,
  icon,
  roles,
  view,
}));
export const pagesFor = (role) =>
  pages.filter((page) => page.roles.includes(role));
export function safeNext(next, role) {
  if (
    typeof next !== "string" ||
    !next.startsWith("/") ||
    next.startsWith("//")
  )
    return homeFor(role);
  const path = next.split("?")[0];
  return pagesFor(role).some(
    (p) =>
      path === p.path || (p.view === "Orders" && path.startsWith(`${p.path}/`)),
  )
    ? next
    : homeFor(role);
}
