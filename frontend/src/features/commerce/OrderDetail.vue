<script setup>
import { useConfirm } from "@/shared/confirmation";
import { ref, onMounted } from "vue";
import { useRoute } from "vue-router";
import { api, post, act, money } from "@/shared/api";
import DataTable from "@/shared/components/DataTable.vue";
const confirmAction = useConfirm();
const route = useRoute(),
  staff = route.path.startsWith("/manage"),
  order = ref(null),
  error = ref(""),
  busy = ref(false),
  method = ref("wechat_demo");
const columns = [
  { key: "name", label: "商品" },
  { key: "quantity", label: "数量" },
  { key: "unit_price_cents", label: "单价", money: true },
  { key: "subtotal_cents", label: "小计", money: true },
];
async function load() {
  try {
    order.value = (
      await api(
        `${staff ? "/admin" : ""}/orders/${encodeURIComponent(route.params.number)}`,
      )
    ).order;
    error.value = "";
  } catch (e) {
    error.value = e.message;
  }
}
async function update(action) {
  if (
    !await confirmAction(
      action === "pay"
        ? "确认模拟支付？不会产生真实扣款。"
        : "确认取消此待支付订单？",
      { title: action === "pay" ? "模拟支付" : "取消订单", confirmText: action === "pay" ? "确认支付" : "确认取消订单", danger: action !== "pay" },
    )
  )
    return;
  busy.value = true;
  const result = await act(
    () =>
      post(`/orders/${encodeURIComponent(route.params.number)}/${action}`, {
        payment_method: method.value,
      }),
    action === "pay" ? "模拟支付成功" : "订单已取消",
  );
  if (result) await load();
  busy.value = false;
}
onMounted(load);
</script>
<template>
  <RouterLink :to="route.meta.parent" class="back-link"
    >← 返回{{ route.meta.parentTitle }}</RouterLink
  >
  <p v-if="error" class="error-message">
    {{ error }} <button @click="load">重试</button>
  </p>
  <section v-if="order" class="panel">
    <div class="section-heading">
      <div>
        <h2>
          {{
            order.order_status === "cancelled"
              ? "订单已取消"
              : order.payment_status === "paid"
                ? "支付已完成"
                : "等待支付"
          }}
        </h2>
        <p class="muted">{{ order.order_number }} · {{ order.created_at }}</p>
      </div>
      <strong class="big-price">{{ money(order.total_cents) }}</strong>
    </div>
    <DataTable :rows="order.items" :columns="columns" />
    <div
      class="checkout-bar"
      v-if="
        !staff &&
        order.payment_status === 'pending' &&
        order.order_status !== 'cancelled'
      "
    >
      <span>本项目使用模拟支付，不会真实扣款。</span
      ><select v-model="method" aria-label="支付方式">
        <option value="wechat_demo">微信模拟支付</option>
        <option value="alipay_demo">支付宝模拟支付</option></select
      ><button :disabled="busy" @click="update('cancel')">取消订单</button
      ><button class="primary" :disabled="busy" @click="update('pay')">
        模拟支付
      </button>
    </div>
    <div v-if="order.payment_status === 'paid'" class="hint">
      支付方式：{{ order.payment_method }} · 获得积分：{{ order.points_awarded
      }}<RouterLink v-if="!staff" to="/shop/member"> 前往积分商城 →</RouterLink>
    </div>
  </section>
  <p v-else-if="!error" class="empty">加载订单详情…</p>
</template>
