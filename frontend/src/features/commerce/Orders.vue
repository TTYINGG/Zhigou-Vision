<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import { useRoute } from "vue-router";
import { api, money } from "@/shared/api";
import DataTable from "@/shared/components/DataTable.vue";
const route = useRoute(),
  orders = ref([]),
  filter = ref(""),
  search = ref(""),
  error = ref(""),
  loading = ref(true),
  page = ref(1),
  total = ref(0),
  updatedAt = ref("");
const pageSize = 10;
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)));
let requestGeneration = 0, controller, debounceTimer, alive = true;
const staff = route.path.startsWith("/manage"),
  columns = [
    { key: "order_number", label: "订单编号" },
    { key: "created_at", label: "创建时间" },
    { key: "item_count", label: "件数" },
    { key: "total_cents", label: "金额", money: true },
    { key: "displayStatus", label: "订单状态" },
  ];
const rows = computed(() =>
  orders.value
    .map((o) => ({
      ...o,
      displayStatus:
        o.order_status === "cancelled"
          ? "已取消"
          : o.payment_status === "paid"
            ? "已支付"
            : "待支付",
    })),
);
async function load() {
  clearTimeout(debounceTimer);
  const generation = ++requestGeneration;
  controller?.abort();
  controller = new AbortController();
  const current = () => alive && generation === requestGeneration;
  const query = new URLSearchParams({ page: String(page.value), page_size: String(pageSize) });
  if (filter.value) query.set("status", filter.value);
  if (search.value.trim()) query.set("search", search.value.trim());
  loading.value = true;
  error.value = "";
  try {
    const payload = await api(`${staff ? "/admin/orders" : "/orders"}?${query}`, { signal: controller.signal });
    if (!current()) return;
    if (!Array.isArray(payload?.orders)) throw new Error("订单数据格式异常，请刷新重试");
    total.value = Number(payload.total ?? payload.orders.length);
    if (page.value > 1 && !payload.orders.length) {
      page.value = Math.max(1, Math.ceil(total.value / pageSize));
      return await load();
    }
    orders.value = payload.orders;
    updatedAt.value = new Date().toLocaleTimeString();
  } catch (e) {
    if (!current() || e.code === "STALE_SESSION" || e.name === "AbortError") return;
    error.value = e.message;
  } finally {
    if (current()) loading.value = false;
  }
}
function scheduleLoad(delay) {
  clearTimeout(debounceTimer);
  requestGeneration += 1;
  controller?.abort();
  page.value = 1;
  orders.value = [];
  error.value = "";
  loading.value = true;
  debounceTimer = setTimeout(load, delay);
}
function changePage(delta) {
  if (loading.value) return;
  page.value = Math.max(1, Math.min(pageCount.value, page.value + delta));
  return load();
}
watch(filter, () => scheduleLoad(0));
watch(search, () => scheduleLoad(250));
onMounted(load);
onUnmounted(() => {
  alive = false;
  clearTimeout(debounceTimer);
  controller?.abort();
});
</script>
<template>
  <div class="toolbar">
    <input
      v-model="search"
      placeholder="搜索订单编号"
      aria-label="搜索订单"
      maxlength="80"
    /><select v-model="filter" aria-label="订单状态">
      <option value="">全部状态</option>
      <option value="pending">待支付</option>
      <option value="paid">已支付</option>
      <option value="cancelled">已取消</option></select
    ><button @click="load" :disabled="loading">刷新</button>
  </div>
  <p v-if="error" class="error-message">{{ error }}</p>
  <p v-if="loading" class="empty">加载中…</p>
  <section v-else class="panel">
    <div class="mobile-orders">
      <article
        v-for="order in rows"
        :key="order.order_number"
        class="mobile-order"
      >
        <div class="section-heading">
          <span class="muted small">{{ order.created_at }}</span
          ><span class="role-badge">{{ order.displayStatus }}</span>
        </div>
        <p class="small">订单号：{{ order.order_number }}</p>
        <div class="section-heading">
          <span
            >{{ order.item_count }} 件商品 ·
            <b>{{ money(order.total_cents) }}</b></span
          ><RouterLink
            :to="`${route.path}/${order.order_number}`"
            class="secondary"
            >查看详情 →</RouterLink
          >
        </div>
      </article>
      <p v-if="!rows.length" class="empty">暂无订单记录</p>
    </div>
    <div class="desktop-orders">
      <DataTable :rows="rows" :columns="columns" empty="暂无订单记录"
        ><template #actions="{ row }"
          ><RouterLink :to="`${route.path}/${row.order_number}`"
            >查看详情 →</RouterLink
          ></template
        ></DataTable
      >
    </div>
  </section>
  <nav v-if="!loading && !error" class="order-pagination" aria-label="订单分页">
    <span class="muted small">共 {{ total }} 笔 · 第 {{ page }} / {{ pageCount }} 页<span v-if="updatedAt"> · 更新于 {{ updatedAt }}</span></span>
    <div>
      <button :disabled="page <= 1" @click="changePage(-1)">上一页</button>
      <button :disabled="page >= pageCount" @click="changePage(1)">下一页</button>
    </div>
  </nav>
</template>
<style scoped>
.mobile-orders {
  display: none;
}
.order-pagination { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; padding-top: 18px; }
.order-pagination div { display: flex; gap: 8px; }
@media (max-width: 760px) {
  .desktop-orders {
    display: none;
  }
  .mobile-orders {
    display: block;
  }
  .mobile-order {
    padding: 10px 0;
    border-bottom: 1px solid var(--border);
  }
  .mobile-order:last-child {
    border-bottom: 0;
  }
  .mobile-order .section-heading {
    margin-bottom: 12px;
  }
  .mobile-order p {
    overflow-wrap: anywhere;
  }
  .mobile-order .secondary {
    font-size: 11px;
    padding: 6px 9px;
  }
  .mobile-order b {
    white-space: nowrap;
  }
}
</style>
