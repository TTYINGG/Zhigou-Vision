<script setup>
import { ref, onMounted, computed } from "vue";
import { api, money } from "@/shared/api";
import DataTable from "@/shared/components/DataTable.vue";
const data = ref(null),
  ranking = ref([]),
  days = ref(7),
  error = ref(""),
  loading = ref(false);
const sales = computed(() => data.value?.sales || []),
  maximum = computed(() =>
    Math.max(1, ...sales.value.map((d) => d.sales_cents)),
  );
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [a, b] = await Promise.all([
      api(`/admin/analytics/sales?days=${days.value}`),
      api(`/admin/analytics/ranking?days=${days.value}`),
    ]);
    data.value = a;
    ranking.value = b.ranking;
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
    <select v-model="days" @change="load" aria-label="统计周期">
      <option :value="1">今日</option>
      <option :value="7">近7天</option>
      <option :value="30">近30天</option></select
    ><button @click="load" :disabled="loading">刷新</button
    ><span class="muted">按已支付订单统计，使用北京时间</span>
  </div>
  <p v-if="error" class="error-message">{{ error }}</p>
  <p v-if="loading" class="hint">加载统计数据…</p>
  <template v-if="data"
    ><div class="metrics">
      <article>
        <span>累计销售额</span
        ><strong>{{
          money(sales.reduce((n, d) => n + d.sales_cents, 0))
        }}</strong>
      </article>
      <article>
        <span>已支付订单</span
        ><strong>{{ sales.reduce((n, d) => n + d.order_count, 0) }}</strong>
      </article>
      <article>
        <span>售出件数</span
        ><strong>{{ sales.reduce((n, d) => n + d.item_count, 0) }}</strong>
      </article>
    </div>
    <section class="panel">
      <h2>每日销售趋势</h2>
      <div class="bar-chart" role="img" aria-label="每日销售额柱状图">
        <div v-for="day in sales" :key="day.date" class="bar-column">
          <span>{{ money(day.sales_cents) }}</span>
          <div class="bar-track">
            <div :style="{ height: `${(day.sales_cents / maximum) * 100}%` }" />
          </div>
          <small>{{ day.date.slice(5) }}</small>
        </div>
      </div>
    </section>
    <section class="panel">
      <h2>畅销商品排行</h2>
      <DataTable
        :rows="ranking"
        :columns="[
          { key: 'name', label: '商品' },
          { key: 'quantity', label: '售出数量' },
          { key: 'sales_cents', label: '销售额', money: true },
        ]"
      /></section
  ></template>
</template>
