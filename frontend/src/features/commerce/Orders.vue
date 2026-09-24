<script setup>
import { ref, computed, onMounted } from "vue";
import { useRoute } from "vue-router";
import { api, money } from "@/shared/api";
import DataTable from "@/shared/components/DataTable.vue";
const route = useRoute(),
  orders = ref([]),
  filter = ref(""),
  search = ref(""),
  error = ref(""),
  loading = ref(true);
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
    }))
    .filter(
      (o) =>
        (!filter.value || o.displayStatus === filter.value) &&
        o.order_number.includes(search.value),
    ),
);
async function load() {
  loading.value = true;
  error.value = "";
  try {
    orders.value = (await api(staff ? "/admin/orders" : "/orders")).orders;
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
</script>
<template>
  <div class="toolbar">
    <input
      v-model="search"
      placeholder="搜索订单编号"
      aria-label="搜索订单"
    /><select v-model="filter" aria-label="订单状态">
      <option value="">全部状态</option>
      <option>待支付</option>
      <option>已支付</option>
      <option>已取消</option></select
    ><button @click="load">刷新</button>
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
</template>
<style scoped>
.mobile-orders {
  display: none;
}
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
