let adminProducts = [];
let adminGifts = [];
let adminUsers = [];
let toastTimer;
let merchantAiLoaded = false;
let merchantAiBusy = false;
let deviceRefreshTimer;
let deviceLoadBusy = false;
let analyticsDays = 7;

const $ = (id) => document.getElementById(id);
const money = (cents) => `¥${(Number(cents || 0) / 100).toFixed(2)}`;
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[char]));

function centsToYuanInput(cents) {
  const value = Number(cents);
  return Number.isFinite(value) && value >= 0 ? (value / 100).toFixed(2) : "0.00";
}

function yuanToCents(value) {
  const normalized = String(value ?? "").trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) {
    throw new Error("售价请输入元，最多保留两位小数");
  }
  const [yuan, fraction = ""] = normalized.split(".");
  const cents = Number(yuan) * 100 + Number(fraction.padEnd(2, "0"));
  if (!Number.isSafeInteger(cents) || cents < 0) {
    throw new Error("售价超出有效范围");
  }
  return cents;
}

async function api(url, options = {}) {
  const response = await fetch(url, {headers: {"Content-Type": "application/json", ...(options.headers || {})}, ...options});
  const data = await response.json();
  if (response.status === 401) { location.assign('/login?next=/admin'); throw new Error('请重新登录'); }
  if (!response.ok) throw new Error(data.error || "请求失败");
  return data;
}

function toast(message) { const node = $("toast"); node.textContent = message; node.classList.add("show"); clearTimeout(toastTimer); toastTimer = setTimeout(() => node.classList.remove("show"), 2800); }
function empty(message) { return `<p class="empty-inline">${esc(message)}</p>`; }

function renderOverview(data) {
  const value = data.overview || {};
  const actions = Array.isArray(data.actions) ? data.actions : [];
  $("metric-sales").textContent = value.sales_display || "¥0.00";
  $("metric-orders").textContent = value.order_count || 0;
  $("metric-items").textContent = value.item_count || 0;
  $("metric-low-stock").textContent = value.low_stock_count || 0;
  $("metric-members").textContent = value.active_member_count || 0;
  $("metric-points").textContent = value.points_issued_today || 0;
  const meta = data.overview_meta || {};
  const generatedAt = meta.generated_at ? String(meta.generated_at).replace("T", " ") : "刚刚";
  $("overview-scope-note").textContent = `统计日期：${meta.date || value.date || "今日"}；口径：${meta.scope || "今日已支付订单"}；会员与积分为当前有效账号汇总，更新于 ${generatedAt}`;
  $("overview-data-sources").innerHTML = `<span>数据来源</span><strong>${(meta.data_sources || ["已支付订单", "库存流水", "会员账户", "终端心跳"]).map(esc).join(" · ")}</strong>`;
  $("overview-action-count").textContent = actions.length;
  $("overview-action-count").classList.toggle("has-alerts", actions.length > 0);
  $("overview-actions").innerHTML = actions.length ? actions.map((action) => `<button type="button" class="action-row is-${esc(action.level || "warning")}" data-go="${esc(action.target || "overview")}"><span class="action-mark">${action.level === "danger" ? "!" : "i"}</span><span class="action-copy"><strong>${esc(action.title)}</strong><small>${esc(action.detail)}</small></span><span class="action-arrow">›</span></button>`).join("") : `<div class="action-clear"><span>✓</span><strong>当前没有需要处理的事项</strong></div>`;
  $("overview-low-stock").innerHTML = (value.low_stock || []).length ? value.low_stock.map((item) => `<div class="compact-row"><span>${esc(item.name)}<small>预警线 ${item.stock_warning} 件</small></span><b class="low-number">${item.stock_quantity} 件</b></div>`).join("") : empty("当前没有库存预警");
  $("overview-ranking").innerHTML = (value.top_products || []).length ? value.top_products.map((item, index) => `<div class="rank-row"><div class="rank-main"><span class="rank-index">${index + 1}</span><span>${esc(item.name)}<small>销售额 ${esc(item.sales_display)}</small></span></div><b class="rank-value">${item.quantity} 件</b></div>`).join("") : empty("暂无成交数据");
}

function orderTable(orders) { return orders.length ? `<table class="data-table"><thead><tr><th>订单号</th><th>用户</th><th>商品</th><th>金额</th><th>状态</th><th>成交时间</th></tr></thead><tbody>${orders.map((order) => { const cancelled = order.order_status === "cancelled"; const status = cancelled ? "已取消" : order.payment_status_display; return `<tr><td><strong>${esc(order.order_number)}</strong><span class="muted">${order.item_count} 件</span></td><td><strong>${esc(order.user_nickname || "演示用户")}</strong><span class="muted">${esc(order.user_code || "")}</span></td><td>${order.items.map((item) => `${esc(item.name)} ×${item.quantity}`).join("、")}</td><td><strong>${esc(order.total_display)}</strong></td><td><span class="status-chip ${cancelled ? "off" : order.payment_status === "pending" ? "warning" : ""}">${esc(status)}</span></td><td class="muted">${esc(order.paid_at || order.created_at)}</td></tr>`; }).join("")}</tbody></table>` : empty("暂无订单"); }
async function loadOverview() { const data = await api("/api/admin/overview"); renderOverview(data); const orders = await api("/api/admin/orders?limit=5"); $("overview-orders").innerHTML = orderTable(orders.orders || []); }

function productImageUrl(id) { const value = Number(id); return Number.isInteger(value) && value >= 1 && value <= 32 ? `/static/images/products/product_${value}.webp` : "/static/images/product-placeholder.webp"; }
function rewardImageUrl(id) { const value = Number(id); const names = {1: "reward_1_thermal_cup.webp", 2: "reward_2_shopping_bag.webp", 3: "reward_3_notebook.webp"}; return names[value] ? `/static/images/rewards/${names[value]}` : "/static/images/product-placeholder.webp"; }
function productRows() { const query = $("product-search").value.trim().toLowerCase(); const showInactive = $("show-inactive").checked; const rows = adminProducts.filter((item) => (showInactive || item.active) && [item.name,item.sku,item.recognition_label].some((value) => String(value).toLowerCase().includes(query))); return rows.length ? `<table class="data-table"><thead><tr><th>商品</th><th>SKU / 识别标签</th><th>售价</th><th>库存</th><th>状态</th><th>操作</th></tr></thead><tbody>${rows.map((item) => `<tr><td class="product-cell"><img class="product-thumb" src="${productImageUrl(item.id)}" alt="${esc(item.name)}"><span><strong>${esc(item.name)}</strong><small class="muted">视觉识别</small></span></td><td>${esc(item.sku)}<span class="muted">${esc(item.recognition_label)}</span></td><td>${esc(item.price_display)}</td><td><strong>${item.stock_quantity}</strong><span class="muted">预警线 ${item.stock_warning}</span></td><td><span class="status-chip ${item.stock_status === "low" ? "warning" : ""} ${!item.active ? "off" : ""}">${item.active ? (item.stock_status === "low" ? "库存预警" : "启用") : "已停用"}</span></td><td><button class="table-action" data-edit="${item.id}">编辑</button><button class="table-action ${item.active ? "danger" : ""}" data-toggle="${item.id}" data-active="${item.active}">${item.active ? "停用" : "启用"}</button></td></tr>`).join("")}</tbody></table>` : empty("没有符合条件的商品"); }
async function loadProducts() {
  const [data, memberData] = await Promise.all([
    api("/api/admin/products?include_inactive=1"),
    api(`/api/admin/members/overview?t=${Date.now()}`),
  ]);
  adminProducts = (data.products || []).filter((item) => item.recognition_mode === "vision");
  adminGifts = dataGifts(memberData.gifts);
  $("products-table").innerHTML = productRows();
  const rewards = $("products-rewards");
  if (rewards) rewards.innerHTML = giftRows(adminGifts, true);
}

function renderInventory(products, logs) {
  $("inventory-cards").innerHTML = products.map((item) => `<article class="inventory-card ${item.stock_status === "low" ? "low" : ""}"><div class="inventory-card-head"><div class="inventory-product"><img class="inventory-product-thumb" src="${productImageUrl(item.id)}" alt="${esc(item.name)}"><h3>${esc(item.name)}</h3></div><span class="status-chip ${item.stock_status === "low" ? "warning" : ""}">${item.stock_status === "low" ? "需补货" : "正常"}</span></div><div class="inventory-count">${item.stock_quantity}<small> 件</small></div><div class="inventory-controls"><input type="number" min="1" data-stock-input="${item.id}" value="1"><button data-stock="${item.id}" data-change="plus">入库 +</button><button data-stock="${item.id}" data-change="minus">出库 -</button></div></article>`).join("") || empty("暂无启用商品");
  $("inventory-logs").innerHTML = logs.length ? `<table class="data-table inventory-log-table"><thead><tr><th>时间</th><th>商品</th><th>类型</th><th>变动</th><th>变动后库存</th><th>关联单号 / 说明</th></tr></thead><tbody>${logs.map((log) => { const isGift = log.item_type === "gift"; const image = isGift ? rewardImageUrl(log.gift_id) : productImageUrl(log.product_id); return `<tr><td class="muted">${esc(log.created_at)}</td><td class="product-cell inventory-log-product"><img class="product-thumb" src="${image}" alt="${esc(log.name)}"><strong>${esc(log.name)}</strong></td><td><span class="status-chip ${log.source === "sale" || log.source === "manual_out" || log.source === "gift_redeem" ? "warning" : ""}">${esc(log.source_display || log.reason)}</span></td><td class="inventory-change ${log.change_quantity < 0 ? "is-out" : "is-in"}">${log.change_quantity > 0 ? "+" : ""}${log.change_quantity}</td><td>${log.stock_after}</td><td>${log.reference_id ? `<strong>${esc(log.reference_id)}</strong>` : ""}<span class="muted">${esc(log.reason)}</span></td></tr>`; }).join("")}</tbody></table>` : empty("没有符合条件的库存变动记录");
}

function renderInventoryRewards(gifts) {
  const container = $("inventory-rewards");
  if (!container) return;
  adminGifts = dataGifts(gifts);
  const activeGifts = adminGifts.filter((gift) => gift.active !== false);
  container.innerHTML = activeGifts.length
    ? activeGifts.map((gift) => `<article class="inventory-reward-card ${gift.stock_quantity <= 0 ? "is-empty" : ""}"><img class="inventory-reward-thumb" src="${rewardImageUrl(gift.id)}" alt="${esc(gift.name)}"><div class="inventory-reward-copy"><h3>${esc(gift.name)}</h3><p>${esc(gift.description || "积分商城兑换礼品")}</p><div class="inventory-reward-meta"><strong>${gift.stock_quantity} 件</strong><span>${gift.points_cost} 积分兑换</span></div></div><div class="inventory-reward-actions"><input type="number" min="1" value="1" data-gift-stock-input="${gift.id}" aria-label="礼品库存变动数量"><button type="button" data-gift-stock="${gift.id}" data-change="plus">入库 +</button><button type="button" data-gift-stock="${gift.id}" data-change="minus">出库 -</button><span class="status-chip ${gift.stock_quantity <= 0 ? "warning" : ""}">${esc(gift.stock_status)}</span></div></article>`).join("")
    : empty("暂无积分礼品");
}

function dataGifts(gifts) { return Array.isArray(gifts) ? gifts : []; }

function updateInventoryProductFilter(products) {
  const filter = $("inventory-product-filter");
  const selected = filter.value;
  filter.innerHTML = `<option value="">全部商品</option>${products.map((item) => `<option value="${item.id}">${esc(item.name)}</option>`).join("")}`;
  if ([...filter.options].some((option) => option.value === selected)) filter.value = selected;
}

async function loadInventory() {
  const productId = $("inventory-product-filter").value;
  const source = $("inventory-source-filter").value;
  const query = new URLSearchParams({limit: "100"});
  if (productId) query.set("product_id", productId);
  if (source) query.set("source", source);
  const [data, memberData] = await Promise.all([
    api(`/api/admin/inventory?${query.toString()}`),
    api(`/api/admin/members/overview?t=${Date.now()}`),
  ]);
  const products = (data.products || []).filter((item) => item.recognition_mode === "vision");
  updateInventoryProductFilter(products);
  renderInventory(products, data.logs || []);
  renderInventoryRewards(memberData.gifts || []);
}
async function loadOrders() { const status = $("order-filter").value; const data = await api(`/api/admin/orders?limit=100${status ? `&status=${status}` : ""}`); $("orders-table").innerHTML = orderTable(data.orders || []); }

const rolePermissions = {
  user: '智能导购、购物结算、个人订单、会员积分与礼品兑换',
  merchant: '购物服务、商品与库存、销售订单、礼品、知识库及设备管理',
  admin: '全部经营权限，以及用户创建、角色授权、账号停用与系统设置',
};

function userRows() {
  const query = $("user-search").value.trim().toLowerCase();
  const role = $("user-role-filter").value;
  const status = $("user-status-filter").value;
  const rows = adminUsers.filter((item) => (!role || item.role === role) && (!status || (status === "active") === item.active) && [item.username, item.nickname, item.user_code, item.phone].some((value) => String(value || "").toLowerCase().includes(query)));
  $("user-result-count").textContent = `显示 ${rows.length} / ${adminUsers.length} 个账号（最多载入最近 500 个）`;

  return rows.length ? `<table class="data-table"><thead><tr><th>用户</th><th>联系方式</th><th>角色 / 权限</th><th>会员 / 积分</th><th>注册时间</th><th>最近登录</th><th>状态 / 操作</th></tr></thead><tbody>${rows.map((user) => `<tr><td><strong>${esc(user.nickname)}</strong><span class="muted">${esc(user.username || user.user_code)} · ${esc(user.user_code)}</span></td><td>${esc(user.phone || "未填写")}</td><td><span class="status-chip">${esc(user.role_display || "用户")}</span><small class="permission-cell">${esc(rolePermissions[user.role] || "")}</small></td><td><span class="muted">${esc(user.membership_level_display)}</span><strong class="points-number">${user.points}</strong></td><td class="muted">${esc(user.created_at || "")}</td><td class="muted">${esc(user.last_login_at || "暂无")}</td><td><span class="status-chip ${user.active ? "" : "off"}">${user.active ? "正常" : "已停用"}</span><button class="table-action" data-user-detail="${user.id}">资料与订单</button>${user.id === 1 || user.id === Number(document.body.dataset.userId) ? "" : `<select aria-label="授予 ${esc(user.nickname)} 的角色" data-role-select="${user.id}">${[["user","用户"],["merchant","商户"],["admin","管理员"]].map(([role,label])=>`<option value="${role}" ${user.role===role?"selected":""}>${label}</option>`).join("")}</select><button class="table-action" data-user-role="${user.id}">授予权限</button><button class="table-action ${user.active ? "danger" : ""}" data-user-toggle="${user.id}" data-active="${user.active}">${user.active ? "停用账号" : "恢复账号"}</button>`}</td></tr>`).join("")}</tbody></table>` : empty("暂无符合条件的用户");
}

async function toggleUser(userId, active) {
  const message = active ? "停用账号后，该账号将无法登录，但历史订单和积分记录会保留。确定继续吗？" : "确定恢复该账号的登录权限吗？";
  if (!window.confirm(message)) return;
  try {
    await api(`/api/admin/users/${userId}/${active ? "deactivate" : "activate"}`, {method: "POST", body: "{}"});
    toast(active ? "账号已停用" : "账号已恢复");
    await loadUsers();
  } catch (error) {
    toast(error.message);
  }
}

function giftRows(gifts, manage = false) {
  const actions = manage ? "<th>操作</th>" : "";
  return gifts.length ? `<table class="data-table"><thead><tr><th>礼品</th><th>兑换所需积分</th><th>剩余库存</th><th>状态</th>${actions}</tr></thead><tbody>${gifts.map((gift) => `<tr><td class="product-cell"><img class="product-thumb" src="${rewardImageUrl(gift.id)}" alt="${esc(gift.name)}"><span><strong>${esc(gift.name)}</strong><small class="muted">${esc(gift.description || "积分商城兑换礼品")}</small></span></td><td><strong>${gift.points_cost} 分</strong></td><td>${gift.stock_quantity}</td><td><span class="status-chip ${gift.stock_quantity <= 0 ? "warning" : ""} ${!gift.active ? "off" : ""}">${gift.active ? esc(gift.stock_status) : "已停用"}</span></td>${manage ? `<td><button type="button" class="table-action" data-gift-edit="${gift.id}">编辑</button><button type="button" class="table-action ${gift.active ? "danger" : ""}" data-gift-toggle="${gift.id}" data-active="${gift.active}">${gift.active ? "下架" : "上架"}</button></td>` : ""}</tr>`).join("")}</tbody></table>` : empty("暂无积分礼品");
}

async function loadUsers() {
  const data = await api(`/api/admin/members/overview?t=${Date.now()}`);
  const summary = data.summary || {};
  adminUsers = data.users || [];
  $("member-user-total").textContent = summary.user_count || 0;
  $("member-active-total").textContent = summary.member_count || 0;
  $("member-points-total").textContent = summary.points_total || 0;
  $("users-table").innerHTML = userRows();

}

function renderUserDetail(data) {
  const user = data.user || {};
  const orders = Array.isArray(data.orders) ? data.orders : [];
  const redemptions = Array.isArray(data.redemptions) ? data.redemptions : [];
  const ledger = Array.isArray(data.points_ledger) ? data.points_ledger : [];
  const orderHtml = orders.length
    ? orders.map((order) => `<div class="detail-list-row"><span><strong>${esc(order.order_number)}</strong><small>${esc(order.created_at)} · ${order.item_count} 件 · ${esc(order.order_status === "cancelled" ? "已取消" : order.payment_status_display)}</small><small>${(order.items || []).map(item => `${esc(item.name)} ×${item.quantity}`).join("、")}</small></span><b>${esc(order.total_display)}</b></div>`).join("")
    : `<p class="muted">暂无订单记录</p>`;
  const redemptionHtml = redemptions.length
    ? redemptions.map((item) => `<div class="detail-list-row"><span><strong>${esc(item.gift_name)}</strong><small>${esc(item.created_at)} · ${esc(item.status_display)}</small></span><b class="points-spent">-${item.points_cost} 分</b></div>`).join("")
    : `<p class="muted">暂无兑换记录</p>`;
  const ledgerHtml = ledger.length
    ? ledger.map((item) => `<div class="detail-list-row"><span><strong>${esc(item.reason)}</strong><small>${esc(item.created_at)} · 余额 ${item.balance_after} 分</small></span><b class="${item.direction === "earned" ? "points-earned" : "points-spent"}">${esc(item.change_display)} 分</b></div>`).join("")
    : `<p class="muted">暂无积分流水</p>`;
  $("user-detail-content").innerHTML = `<div class="user-profile-summary"><div class="user-profile-avatar">${esc((user.nickname || "会").charAt(0))}</div><div><h3>${esc(user.nickname || "未命名用户")}</h3><p>${esc(user.username || user.user_code || "")} · ${esc(user.user_code || "")}</p></div><span class="status-chip ${user.active ? "" : "off"}">${user.active ? "正常" : "已停用"}</span></div><section class="permission-note"><strong>${esc(user.role_display)}权限</strong><p>${esc(rolePermissions[user.role] || "")}</p></section><dl class="user-detail-facts"><div><dt>手机号</dt><dd>${esc(user.phone || "未绑定")}</dd></div><div><dt>会员等级</dt><dd>${esc(user.membership_level_display || "普通会员")}</dd></div><div><dt>当前积分</dt><dd class="points-number">${user.points || 0} 分</dd></div><div><dt>注册时间</dt><dd>${esc(user.created_at || "暂无")}</dd></div><div><dt>最近登录</dt><dd>${esc(user.last_login_at || "暂无")}</dd></div></dl><section class="user-detail-section"><h3>最近订单（最多 20 笔）</h3><div class="detail-list">${orderHtml}</div></section><section class="user-detail-section"><h3>积分流水</h3><div class="detail-list">${ledgerHtml}</div></section><section class="user-detail-section"><h3>兑换记录（最多 20 笔）</h3><div class="detail-list">${redemptionHtml}</div></section>`;
}

async function openUserDetail(userId) {
  try {
    $("user-detail-content").innerHTML = `<p class="muted">正在读取用户资料...</p>`;
    $("user-detail-dialog").showModal();
    renderUserDetail(await api(`/api/admin/users/${userId}`));
  } catch (error) {
    closeUserDetail();
    toast(error.message);
  }
}

function closeUserDetail() {
  const dialog = $("user-detail-dialog");
  if (dialog && dialog.open) dialog.close();
}

function renderTimeDistribution(rows) {
  const values = Array.isArray(rows) ? rows : [];
  const max = Math.max(...values.map((row) => Number(row.sales_cents || 0)), 1);
  $("analytics-time-chart").innerHTML = values.length
    ? values.map((row) => {
      const salesCents = Number(row.sales_cents || 0);
      const height = Math.max(4, salesCents / max * 150);
      return `<div class="time-column" title="${esc(row.label)}：${esc(row.sales_display || money(salesCents))}，${row.order_count || 0} 笔"><b>${esc(row.sales_display || money(salesCents))}</b><span class="time-bar" style="height:${height}px"></span><small>${esc(row.label)}</small><em>${row.order_count || 0} 笔</em></div>`;
    }).join("")
    : empty("当前时间范围暂无已支付订单");
}

async function loadAnalytics() {
  const [sales, ranking] = await Promise.all([
    api(`/api/admin/analytics/sales?days=${analyticsDays}`),
    api(`/api/admin/analytics/ranking?days=${analyticsDays}&limit=10`),
  ]);
  const rows = sales.sales || [];
  const summary = sales.summary || {};
  const max = Math.max(...rows.map((row) => row.sales_cents), 1);
  $("analytics-sales-total").textContent = summary.sales_display || "¥0.00";
  $("analytics-order-total").textContent = summary.order_count || 0;
  $("analytics-item-total").textContent = summary.item_count || 0;
  const period = sales.period || {};
  const periodText = period.start && period.end
    ? `${period.start} 至 ${period.end}`
    : (analyticsDays === 1 ? "今日" : `近 ${analyticsDays} 天`);
  const generatedAt = sales.generated_at ? String(sales.generated_at).replace("T", " ") : "刚刚";
  $("analytics-period-note").textContent = `统计范围：${periodText}，仅统计已支付订单；更新于 ${generatedAt}`;
  renderTimeDistribution(sales.time_distribution);
  const insights = Array.isArray(sales.insights) ? sales.insights : [];
  $("analytics-insights").innerHTML = insights.length
    ? insights.map((item) => `<article class="insight-row is-${esc(item.level || "info")}" ><span class="insight-mark">${item.level === "warning" ? "!" : item.level === "positive" ? "✓" : "i"}</span><div><strong>${esc(item.title)}</strong><p>${esc(item.detail)}</p></div></article>`).join("")
    : empty("当前没有可解释的经营提示");
  $("sales-chart").classList.toggle("is-dense", rows.length > 14);
  $("sales-chart").innerHTML = rows.map((row) => `<div class="bar-column" title="${esc(row.date)}：${esc(row.sales_display)}，${row.order_count} 笔"><b>${esc(row.sales_display)}</b><span class="bar-fill" style="height:${Math.max(4, row.sales_cents / max * 175)}px"></span><small>${esc(analyticsDays === 1 ? "今日" : row.date.slice(5))}</small></div>`).join("");
  $("analytics-ranking").innerHTML = (ranking.ranking || []).map((item, index) => `<div class="rank-row"><div class="rank-main"><span class="rank-index">${index + 1}</span><span>${esc(item.name)}<small>${esc(item.sales_display)}</small></span></div><b>${item.quantity} 件</b></div>`).join("") || empty("所选时间范围暂无商品销量");
}

function formatUptime(milliseconds) {
  const totalSeconds = Math.max(0, Math.floor(Number(milliseconds || 0) / 1000));
  const days = Math.floor(totalSeconds / 86400);
  const hours = Math.floor(totalSeconds % 86400 / 3600);
  const minutes = Math.floor(totalSeconds % 3600 / 60);
  const seconds = totalSeconds % 60;
  if (days) return `${days}天 ${hours}小时 ${minutes}分钟`;
  if (hours) return `${hours}小时 ${minutes}分钟`;
  if (minutes) return `${minutes}分钟 ${seconds}秒`;
  return `${seconds}秒`;
}

function deviceStateLine(label, good, goodText = "正常", badText = "异常") {
  return `<div class="device-state-line"><span class="device-state-dot ${good ? "is-good" : "is-bad"}"></span><div><small>${esc(label)}</small><strong class="${good ? "health-ok" : "health-bad"}">${good ? esc(goodText) : esc(badText)}</strong></div></div>`;
}

function renderDevice(data) {
  const terminal = data.terminal || {};
  const device = data.device || {};
  const performance = data.performance || {};
  const controls = data.controls || {};
  const alerts = data.alerts || [];
  const online = Boolean(terminal.online);
  const status = $("device-page-status");
  status.textContent = online ? "终端在线" : "终端离线";
  status.className = `status-chip ${online ? "" : "off"}`;
  const alertHtml = alerts.length ? alerts.map((alert) => `<div class="device-alert is-${esc(alert.level)}"><span class="device-alert-mark">${alert.level === "critical" ? "!" : "i"}</span><div><strong>${esc(alert.title)}</strong><p>${esc(alert.detail)}</p></div></div>`).join("") : `<div class="device-all-clear"><span>✓</span><div><strong>当前运行正常</strong><p>没有检测到需要处理的终端异常。</p></div></div>`;
  const fpsOptions = (controls.target_fps_values || [10,11,12,15,20]).map((value) => `<option value="${value}" ${Number(value) === Number(performance.target_fps) ? "selected" : ""}>${value} FPS</option>`).join("");
  $("device-health-content").innerHTML = `<section class="device-terminal-band"><div class="device-terminal-mark">K230</div><div class="device-terminal-copy"><p class="eyebrow">EDGE TERMINAL</p><h2>${esc(terminal.device_id || "K230-001")}</h2><p>${esc(terminal.model || "Kendryte K230 / CanMV")}</p></div><div class="device-terminal-state ${online ? "is-online" : "is-offline"}"><span></span>${online ? "在线运行" : "连接中断"}</div></section><div class="device-monitor-grid"><section class="surface device-panel"><div class="section-title"><div><p class="eyebrow">TERMINAL INFO</p><h2>终端信息</h2></div></div><dl class="device-info-list"><div><dt>设备编号</dt><dd>${esc(terminal.device_id || "K230-001")}</dd></div><div><dt>设备型号</dt><dd>${esc(terminal.model || "Kendryte K230 / CanMV")}</dd></div><div><dt>串口连接</dt><dd>${esc(terminal.port || "未连接")}</dd></div><div><dt>WiFi 地址</dt><dd>${esc(terminal.wifi_ip || "未获取")}</dd></div></dl></section><section class="surface device-panel"><div class="section-title"><div><p class="eyebrow">LIVE STATUS</p><h2>运行状态</h2></div></div><div class="device-state-list">${deviceStateLine("终端心跳", online, "响应正常", "失去响应")}${deviceStateLine("摄像头", Boolean(device.camera_enabled), "已启用", "未启用")}${deviceStateLine("视觉推理", Boolean(device.inference_ok), "运行正常", "推理异常")}${deviceStateLine("WiFi 网络", Boolean(device.wifi_connected), "已连接", "未连接")}</div></section><section class="surface device-panel device-performance"><div class="section-title"><div><p class="eyebrow">PERFORMANCE</p><h2>性能监控</h2></div></div><div class="device-metric-row"><div><span>当前帧率</span><strong>${Number(performance.active_fps || 0)}<small> FPS</small></strong></div><div><span>推理耗时</span><strong>${Number(performance.inference_ms || 0)}<small> ms</small></strong></div></div><dl class="device-info-list compact"><div><dt>目标帧率</dt><dd>${Number(performance.target_fps || 0)} FPS</dd></div><div><dt>本次运行</dt><dd>${esc(formatUptime(performance.uptime_ms))}</dd></div><div><dt>最近心跳</dt><dd>${esc(performance.last_heartbeat_at || "暂无")}</dd></div></dl><div class="device-fps-control"><label for="device-target-fps">远程调整视频帧率</label><div><select id="device-target-fps" class="select-input" ${controls.video_connected ? "" : "disabled"}>${fpsOptions}</select><button id="device-fps-apply" class="primary-button" type="button" ${controls.video_connected ? "" : "disabled"}>应用</button></div><small>${controls.video_connected ? "参数将通过现有 WiFi 控制通道发送到终端" : "WiFi 视频通道连接后可调整"}</small></div></section><section class="surface device-panel"><div class="section-title"><div><p class="eyebrow">CURRENT ALERTS</p><h2>当前异常</h2></div><span class="alert-count ${alerts.length ? "has-alerts" : ""}">${alerts.length}</span></div><div class="device-alert-list">${alertHtml}</div><p class="device-threshold-note">监测规则：FPS 低于 ${Number(data.thresholds?.low_fps || 8)}，或推理耗时高于 ${Number(data.thresholds?.high_inference_ms || 80)} ms 时提示异常。</p></section></div>`;
}

async function loadDevice() {
  if (deviceLoadBusy) return;
  deviceLoadBusy = true;
  try {
    renderDevice(await api("/api/admin/device"));
  } finally {
    deviceLoadBusy = false;
  }
}

function updateDeviceAutoRefresh(active) {
  clearInterval(deviceRefreshTimer);
  deviceRefreshTimer = undefined;
  if (active) deviceRefreshTimer = setInterval(() => loadDevice().catch((error) => toast(error.message)), 3000);
}

async function applyDeviceTargetFps() {
  const button = $("device-fps-apply");
  if (!button || button.disabled) return;
  const targetFps = Number($("device-target-fps").value);
  button.disabled = true;
  button.textContent = "发送中";
  try {
    await api("/api/video/control", {method: "POST", body: JSON.stringify({command: "TARGET_FPS", target_fps: targetFps})});
    toast(`目标帧率已调整为 ${targetFps} FPS`);
    await loadDevice();
  } catch (error) {
    toast(error.message);
  } finally {
    if ($("device-fps-apply")) {
      $("device-fps-apply").disabled = false;
      $("device-fps-apply").textContent = "应用";
    }
  }
}

function setMerchantAiBusy(busy, statusText) {
  merchantAiBusy = busy;
  document.querySelectorAll("[data-ai-prompt]").forEach((node) => { node.disabled = busy; });
  $("merchant-ai-input").disabled = busy;
  $("merchant-ai-send").disabled = busy;
  $("merchant-ai-send").querySelector("span").textContent = busy ? "分析中" : "发送分析";
  $("ai-status-text").textContent = statusText || (busy ? "正在整理经营数据和建议" : "已完成本次经营分析");
  $("ai-thinking-bars").classList.toggle("is-idle", !busy);
}

function merchantAiList(items, emptyText) {
  const values = Array.isArray(items) ? items.filter((item) => String(item || "").trim()) : [];
  return values.length ? `<ul>${values.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>` : `<p class="muted">${esc(emptyText)}</p>`;
}

function appendMerchantQuestion(text) {
  const transcript = $("ai-transcript");
  transcript.innerHTML = `<div class="ai-question"><p>${esc(text)}</p></div><div class="ai-welcome"><strong>小智正在分析</strong><p>正在核对订单、库存与设备数据，请稍候。</p></div>`;
  transcript.scrollTop = transcript.scrollHeight;
}

function renderMerchantAnalysis(payload, question = "") {
  const analysis = payload.analysis || {};
  const responseType = analysis.response_type || "business_analysis";
  const isBusinessAnalysis = responseType === "business_analysis";
  const source = payload.source === "deepseek" ? "deepseek" : "local";
  const sourceText = source === "deepseek" ? (isBusinessAnalysis ? "DeepSeek 分析" : "DeepSeek 回答") : (isBusinessAnalysis ? "本地实时分析" : "本地回答");
  const generatedAt = payload.generated_at ? String(payload.generated_at).replace("T", " ") : "刚刚";
  const fallback = payload.fallback_reason ? `<p class="ai-fallback-note">${esc(payload.fallback_reason)}</p>` : "";
  const evidence = Array.isArray(analysis.evidence) ? analysis.evidence.filter((item) => String(item || "").trim()) : [];
  const evidenceHtml = `<div class="ai-evidence"><strong>分析依据</strong>${evidence.length ? evidence.map((item) => `<span>${esc(item)}</span>`).join("") : `<span>当前没有可引用的成交或库存记录</span>`}</div>`;
  const questionHtml = question ? `<div class="ai-question"><p>${esc(question)}</p></div>` : "";
  const detailHtml = isBusinessAnalysis ? `<div class="ai-answer-columns"><section class="ai-answer-section"><h4>经营发现</h4>${merchantAiList(analysis.findings, "当前没有足够数据形成经营发现")}</section><section class="ai-answer-section recommendations"><h4>行动建议</h4>${merchantAiList(analysis.recommendations, "当前没有需要立即处理的建议")}</section></div>` : `<div class="ai-info-response"><strong>${responseType === "out_of_scope" ? "能力边界" : "助手说明"}</strong><span>${responseType === "out_of_scope" ? "我专注于商家经营、库存、订单和设备分析。" : "身份与能力问题不会触发无关的经营数据复述。"}</span></div>`;
  $("ai-source-badge").textContent = sourceText;
  $("ai-source-badge").className = `ai-source-badge is-${source}`;
  $("ai-transcript").innerHTML = `${questionHtml}<article class="ai-answer ${isBusinessAnalysis ? "" : "is-conversation"}"><header class="ai-answer-head"><div class="ai-answer-title"><span class="ai-answer-mark">智</span><div><strong>${esc(analysis.headline || "经营分析完成")}</strong><small>${esc(sourceText)} · ${esc(generatedAt)}</small></div></div></header><p class="ai-answer-reply">${esc(analysis.reply || "已根据当前经营数据完成分析。")}</p>${detailHtml}${evidenceHtml}${fallback}</article>`;
  $("ai-transcript").scrollTop = 0;
  $("ai-status-text").textContent = source === "deepseek" ? (isBusinessAnalysis ? "DeepSeek 已完成经营分析" : "DeepSeek 已回答你的问题") : (isBusinessAnalysis ? "本地数据简报已生成" : "已使用本地规则回答");
}

async function loadMerchantAi(force = false) {
  if (merchantAiBusy || (merchantAiLoaded && !force)) return;
  setMerchantAiBusy(true, "正在读取今日经营数据");
  try {
    const data = await api("/api/admin/ai/brief");
    renderMerchantAnalysis(data);
    merchantAiLoaded = true;
  } catch (error) {
    $("ai-transcript").innerHTML = `<div class="ai-welcome"><strong>暂时无法读取经营数据</strong><p>${esc(error.message)}</p></div>`;
    $("ai-status-text").textContent = "经营数据读取失败";
    toast(error.message);
  } finally {
    setMerchantAiBusy(false, $("ai-status-text").textContent);
  }
}

async function submitMerchantAi(text) {
  const question = String(text ?? $("merchant-ai-input").value).trim();
  if (!question || merchantAiBusy) return;
  $("merchant-ai-input").value = "";
  appendMerchantQuestion(question);
  setMerchantAiBusy(true, "正在理解问题并核对经营数据");
  try {
    const data = await api("/api/admin/ai/query", {method: "POST", body: JSON.stringify({text: question})});
    renderMerchantAnalysis(data, question);
    merchantAiLoaded = true;
  } catch (error) {
    $("ai-transcript").innerHTML += `<p class="ai-fallback-note">${esc(error.message)}</p>`;
    $("ai-status-text").textContent = "本次分析未完成";
    toast(error.message);
  } finally {
    setMerchantAiBusy(false, $("ai-status-text").textContent);
  }
}

async function loadPage(name, force = false) { try { if (name === "overview") await loadOverview(); if (name === "products" || name === "rewards") await loadProducts(); if (name === "inventory") await loadInventory(); if (name === "orders") await loadOrders(); if (name === "users") await loadUsers(); if (name === "analytics") await loadAnalytics(); if (name === "assistant") await loadMerchantAi(force); if (name === "device") await loadDevice(); $("last-refresh").textContent = `最后同步 ${new Date().toLocaleTimeString("zh-CN", {hour12:false})}`; } catch (error) { toast(error.message); } }
function showPage(name) { if(document.body.dataset.role !== "admin" && ["users","settings"].includes(name)){toast("当前账号没有此权限");return;} const activeNav = document.querySelector(`.nav-item[data-module="${name}"]`); document.querySelectorAll(".nav-item").forEach((node) => node.classList.toggle("is-active", node.dataset.module === name)); document.querySelectorAll(".module").forEach((node) => node.classList.toggle("is-visible", node.dataset.page === name)); $("page-title").textContent = activeNav.lastChild.textContent.trim(); updateDeviceAutoRefresh(name === "device"); loadPage(name); }
function openProduct(product) {
  $("product-id").value = product ? product.id : "";
  $("dialog-title").textContent = product ? "编辑商品" : "新增商品";
  $("field-name").value = product?.name || "";
  $("field-sku").value = product?.sku || "";
  $("field-label").value = product?.recognition_label || "";
  $("field-mode").value = product?.recognition_mode || "vision";
  $("field-price").value = centsToYuanInput(product?.price_cents ?? 0);
  $("field-warning").value = product?.stock_warning ?? 10;
  $("field-stock").value = product?.stock_quantity ?? 0;
  $("field-stock").disabled = Boolean(product);
  $("initial-stock-label").style.display = product ? "none" : "block";
  $("field-category").value = product?.category || "";
  $("field-unit").value = product?.unit || "";
  $("field-purpose_tags").value = product?.purpose_tags || "";
  $("field-description").value = product?.description || "";
  $("field-zone").value = product?.zone || "";
  $("field-shelf").value = product?.shelf || "";
  $("field-level").value = product?.level || "";
  $("product-dialog").showModal();
  loadMapShelfOptions(product);
}

let mapShelfOptions = [];
let mapOptionsSequence = 0;
async function loadMapShelfOptions(product) {
  const sequence = ++mapOptionsSequence;
  const select = $("field-map-shelf");
  select.replaceChildren(new Option("手动填写 / 未关联模型", ""));
  mapShelfOptions = [];
  try {
    const data = await api("/api/store-map");
    if (sequence !== mapOptionsSequence) return;
    mapShelfOptions = data.layout.shelves;
    mapShelfOptions.forEach(shelf => select.add(new Option(`${shelf.zone} · ${shelf.name}（${shelf.levels}层）`, shelf.id)));
    const current = mapShelfOptions.find(shelf => shelf.zone === product?.zone && shelf.name === product?.shelf);
    select.value = current ? current.id : "";
    $("field-map-message").textContent = data.layout.is_demo ? "当前模型为演示布局。选择后自动填写区域和货架；层数从下往上。" : "选择后自动填写区域和货架；层数从下往上。";
  } catch (error) {
    $("field-map-message").textContent = "地图暂不可用，可以先手动填写位置资料。";
  }
}
$("field-map-shelf").addEventListener("change", event => {
  const shelf = mapShelfOptions.find(item => item.id === event.target.value);
  if (!shelf) return;
  $("field-zone").value = shelf.zone;
  $("field-shelf").value = shelf.name;
  $("field-level").value = "第1层";
  $("field-map-message").textContent = `已关联 ${shelf.name}，请选择第1至${shelf.levels}层（从下往上）。`;
});
["field-zone", "field-shelf"].forEach(id => $(id).addEventListener("input", () => {
  const match = mapShelfOptions.find(shelf => shelf.zone === $("field-zone").value.trim() && shelf.name === $("field-shelf").value.trim());
  $("field-map-shelf").value = match ? match.id : "";
}));

function closeProductDialog() {
  $("product-dialog").close();
}

async function saveProduct(event) {
  event.preventDefault();
  const id = $("product-id").value;
  try {
    const body = {
      name: $("field-name").value.trim(),
      sku: $("field-sku").value.trim(),
      recognition_label: $("field-label").value.trim(),
      recognition_mode: $("field-mode").value,
      price_cents: yuanToCents($("field-price").value),
      stock_warning: Number($("field-warning").value),
      category: $("field-category").value.trim(),
      unit: $("field-unit").value.trim(),
      purpose_tags: $("field-purpose_tags").value.trim(),
      description: $("field-description").value.trim(),
      zone: $("field-zone").value.trim(),
      shelf: $("field-shelf").value.trim(),
      level: $("field-level").value.trim(),

    };
    await api(id ? `/api/admin/products/${id}` : "/api/admin/products", {
      method: id ? "PUT" : "POST",
      body: JSON.stringify(id ? body : {
        ...body,
        stock_quantity: Number($("field-stock").value),
      }),
    });
    $("product-dialog").close();
    toast("商品已保存");
    await loadProducts();
  } catch (error) {
    toast(error.message);
  }
}
async function toggleProduct(id, active) { try { await api(`/api/admin/products/${id}/${active ? "disable" : "enable"}`, {method:"POST", body:"{}"}); toast(active ? "商品已停用" : "商品已启用"); await loadProducts(); } catch (error) { toast(error.message); } }
async function adjustStock(id, direction) { const input = document.querySelector(`[data-stock-input="${id}"]`); const quantity = Math.max(1, Math.abs(Number(input?.value || 1))); try { await api(`/api/admin/inventory/${id}/adjust`, {method:"POST", body:JSON.stringify({change_quantity: direction === "plus" ? quantity : -quantity, reason: direction === "plus" ? "手动入库" : "手动出库"})}); toast("库存已更新"); await loadInventory(); } catch (error) { toast(error.message); } }
async function adjustGiftStock(id, direction) { const input = document.querySelector(`[data-gift-stock-input="${id}"]`); const quantity = Math.max(1, Math.abs(Number(input?.value || 1))); try { await api(`/api/admin/gifts/${id}/stock`, {method:"POST", body:JSON.stringify({change_quantity: direction === "plus" ? quantity : -quantity})}); toast("礼品库存已更新"); await loadInventory(); } catch (error) { toast(error.message); } }

function openGift(gift) {
  $("gift-id").value = gift ? gift.id : "";
  $("gift-dialog-title").textContent = gift ? "编辑积分礼品" : "新增积分礼品";
  $("gift-code").value = gift?.gift_code || "";
  $("gift-name").value = gift?.name || "";
  $("gift-description").value = gift?.description || "";
  $("gift-points").value = gift?.points_cost ?? 1;
  $("gift-stock").value = gift?.stock_quantity ?? 0;
  $("gift-stock").disabled = Boolean(gift);
  $("gift-dialog").showModal();
}
function closeGiftDialog() { const dialog = $("gift-dialog"); if (dialog && dialog.open) dialog.close(); }
async function saveGift(event) { event.preventDefault(); const id = $("gift-id").value; const body = {gift_code: $("gift-code").value.trim(), name: $("gift-name").value.trim(), description: $("gift-description").value.trim(), points_cost: Number($("gift-points").value)}; if (!id) body.stock_quantity = Number($("gift-stock").value); try { await api(id ? `/api/admin/gifts/${id}` : "/api/admin/gifts", {method: id ? "PUT" : "POST", body: JSON.stringify(body)}); closeGiftDialog(); toast("礼品已保存"); await loadProducts(); } catch (error) { toast(error.message); } }
async function toggleGift(id, active) { try { await api(`/api/admin/gifts/${id}/${active ? "disable" : "enable"}`, {method:"POST", body:"{}"}); toast(active ? "礼品已停用" : "礼品已启用"); await loadProducts(); } catch (error) { toast(error.message); } }

document.addEventListener("DOMContentLoaded", () => {
  const createForm = $('create-account-form');
  const updateRoleDescription = () => { $('create-role-description').textContent = rolePermissions[createForm.elements.role.value]; };
  $('add-user-button').onclick = () => { $('create-user-error').textContent = ''; updateRoleDescription(); $('create-user-dialog').showModal(); };
  $('close-create-user').onclick = () => $('create-user-dialog').close();
  $('create-user-dialog').addEventListener('close', () => createForm.reset());
  createForm.elements.role.addEventListener('change', updateRoleDescription);
  createForm.onsubmit = async event => {
    event.preventDefault();
    const button = createForm.querySelector('[type="submit"]');
    button.disabled = true;
    $('create-user-error').textContent = '';
    try {
      const payload = Object.fromEntries(new FormData(createForm));
      if (!payload.phone.trim()) delete payload.phone;
      await api('/api/admin/users', {method: 'POST', body: JSON.stringify(payload)});
      $('create-user-dialog').close();
      $('user-search').value = payload.username;
      $('user-role-filter').value = '';
      $('user-status-filter').value = '';
      toast('账号已创建，可使用初始密码登录');
      await loadUsers();
    } catch (error) { $('create-user-error').textContent = error.message; }
    finally { button.disabled = false; }
  };
  const rewardPanel = document.querySelector('.products-rewards-section');
  if (rewardPanel) $('rewards-panel').append(rewardPanel);
  if (document.body.dataset.role !== 'admin') document.querySelectorAll('[data-admin-only]').forEach(node=>node.hidden=true);
  document.addEventListener('click', async event=>{
    const button=event.target.closest('[data-user-role]');if(!button)return;
    const id=Number(button.dataset.userRole),select=document.querySelector(`[data-role-select="${id}"]`);
    if(!confirm(`将授予「${select.selectedOptions[0].textContent}」权限：${rolePermissions[select.value]}。该账号需要重新登录。确定保存？`))return;
    try{await api(`/api/admin/users/${id}/role`,{method:'PUT',body:JSON.stringify({role:select.value})});toast('角色已更新');await loadUsers();}catch(error){toast(error.message);}
  });
  document.querySelectorAll(".nav-item").forEach((node) => node.addEventListener("click", () => showPage(node.dataset.module)));
  document.querySelectorAll("[data-close-product-dialog]").forEach((node) => node.addEventListener("click", closeProductDialog));
  document.querySelectorAll("[data-close-user-dialog]").forEach((node) => node.addEventListener("click", closeUserDetail));
  document.querySelectorAll("[data-ai-prompt]").forEach((node) => node.addEventListener("click", () => submitMerchantAi(node.dataset.aiPrompt)));
  $("merchant-ai-form").addEventListener("submit", (event) => { event.preventDefault(); submitMerchantAi(); });
  $("refresh-button").addEventListener("click", () => loadPage(document.querySelector(".module.is-visible").dataset.page, true));
  $("product-search").addEventListener("input", () => { $("products-table").innerHTML = productRows(); });
  $("show-inactive").addEventListener("change", () => { $("products-table").innerHTML = productRows(); });
  $("add-product-button").addEventListener("click", () => openProduct());
  $("add-gift-button").addEventListener("click", () => openGift());
  $("product-form").addEventListener("submit", saveProduct);
  $("gift-form").addEventListener("submit", saveGift);
  document.querySelectorAll("[data-close-gift-dialog]").forEach((node) => node.addEventListener("click", closeGiftDialog));
  $("order-filter").addEventListener("change", loadOrders);
  $("user-search").addEventListener("input", () => { $("users-table").innerHTML = userRows(); });
  ["user-role-filter", "user-status-filter"].forEach(id => $(id).addEventListener("change", () => { $("users-table").innerHTML = userRows(); }));
  $("refresh-users").addEventListener("click", () => loadUsers().catch((error) => toast(error.message)));
  $("inventory-product-filter").addEventListener("change", loadInventory);
  $("inventory-source-filter").addEventListener("change", loadInventory);
  $("analytics-days").addEventListener("click", (event) => {
    const button = event.target.closest("[data-days]");
    if (!button) return;
    analyticsDays = Number(button.dataset.days);
    $("analytics-days").querySelectorAll("[data-days]").forEach((item) => item.classList.toggle("is-active", item === button));
    loadAnalytics().catch((error) => toast(error.message));
  });
  document.addEventListener("click", (event) => {
    const go = event.target.closest("[data-go]");
    if (go) showPage(go.dataset.go);
    const edit = event.target.closest("[data-edit]");
    if (edit) openProduct(adminProducts.find((item) => item.id === Number(edit.dataset.edit)));
    const toggle = event.target.closest("[data-toggle]");
    if (toggle) toggleProduct(Number(toggle.dataset.toggle), toggle.dataset.active === "true");
    const userToggle = event.target.closest("[data-user-toggle]");
    if (userToggle) toggleUser(Number(userToggle.dataset.userToggle), userToggle.dataset.active === "true");
    const userDetail = event.target.closest("[data-user-detail]");
    if (userDetail) openUserDetail(Number(userDetail.dataset.userDetail));
    const stock = event.target.closest("[data-stock]");
    if (stock) adjustStock(Number(stock.dataset.stock), stock.dataset.change);
    const giftStock = event.target.closest("[data-gift-stock]");
    if (giftStock) adjustGiftStock(Number(giftStock.dataset.giftStock), giftStock.dataset.change);
    const giftEdit = event.target.closest("[data-gift-edit]");
    if (giftEdit) openGift(adminGifts.find((gift) => gift.id === Number(giftEdit.dataset.giftEdit)));
    const giftToggle = event.target.closest("[data-gift-toggle]");
    if (giftToggle) toggleGift(Number(giftToggle.dataset.giftToggle), giftToggle.dataset.active === "true");
    if (event.target.closest("#device-fps-apply")) applyDeviceTargetFps();
  });
  showPage(document.body.dataset.role === "admin" ? "users" : "overview");
});
