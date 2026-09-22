<script setup>
import { ref, onMounted, onUnmounted } from "vue";
import { useRouter } from "vue-router";
import { api, post, act, money } from "../api";
import DataTable from "../components/DataTable.vue";
import ShoppingAssistant from "../components/ShoppingAssistant.vue";
const state = ref(null),
  error = ref(""),
  busy = ref(false),
  router = useRouter();
let timer,
  alive = true;
const columns = [
  { key: "name", label: "商品" },
  { key: "unit_price_cents", label: "单价", money: true },
  { key: "quantity", label: "数量" },
  { key: "subtotal_cents", label: "小计", money: true },
];
async function load() {
  try {
    const data = await api("/state");
    if (alive) {
      state.value = data;
      error.value = "";
    }
  } catch (e) {
    error.value = e.message;
  }
}
async function change(path, confirmation) {
  if (confirmation && !confirm(confirmation)) return;
  busy.value = true;
  const data = await act(() => post(path));
  if (data) await load();
  busy.value = false;
}
let checkoutToken = null;
async function checkout() {
  if (!confirm("确认以当前购物车创建待支付订单？")) return;
  busy.value = true;
  checkoutToken ||= crypto.randomUUID();
  const result = await act(
    () => post("/checkout", { checkout_token: checkoutToken }),
    "订单已创建",
  );
  if (result) {
    checkoutToken = null;
    router.push(`/shop/orders/${result.order.order_number}`);
  }
  busy.value = false;
}
async function poll() {
  await load();
  if (alive) timer = setTimeout(poll, 3000);
}
onMounted(poll);
onUnmounted(() => {
  alive = false;
  clearTimeout(timer);
});
</script>
<template>
  <div class="toolbar">
    <RouterLink to="/shop/catalog" class="secondary">← 继续选购</RouterLink
    ><button :disabled="busy" @click="change('/cart/device/bind')">
      连接识别购物车</button
    ><button :disabled="busy" @click="change('/cart/device/release')">
      释放设备
    </button>
  </div>
  <p class="hint">
    连接真实设备后，稳定识别的商品自动加入当前账号。无硬件时可从商品目录加购。
  </p>
  <p v-if="error" class="error-message">
    {{ error }} <button @click="load">重试</button>
  </p>
  <section v-if="state" class="panel">
    <DataTable
      :rows="state.cart?.items || []"
      :columns="columns"
      empty="购物车还是空的，前往商品目录选购吧"
      ><template #actions="{ row }"
        ><button
          :disabled="busy"
          @click="change(`/cart/items/${row.product_id}/add`)"
        >
          ＋</button
        ><button
          :disabled="busy"
          @click="change(`/cart/items/${row.product_id}/decrement`)"
        >
          －</button
        ><button
          class="danger-text"
          :disabled="busy"
          @click="
            change(`/cart/items/${row.product_id}/remove`, '确认移除此商品？')
          "
        >
          移除
        </button></template
      ></DataTable
    >
    <div class="checkout-bar">
      <button
        :disabled="busy || !state.cart?.items?.length"
        @click="change('/cart/clear', '确认清空当前购物车？')"
      >
        清空购物车
      </button>
      <div>
        <span>共 {{ state.cart?.item_count || 0 }} 件，合计 </span
        ><strong>{{ money(state.cart?.total_cents) }}</strong>
      </div>
      <button
        class="primary"
        :disabled="busy || !state.cart?.items?.length"
        @click="checkout"
      >
        {{ busy ? "处理中…" : "确认结算 →" }}
      </button>
    </div>
  </section>
  <p v-else-if="!error" class="empty">正在读取购物车…</p>
  <ShoppingAssistant @changed="load" />
</template>
