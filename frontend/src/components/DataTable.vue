<script setup>
import { money } from "../api";
defineProps({
  rows: { type: Array, default: () => [] },
  columns: { type: Array, default: () => [] },
  empty: { type: String, default: "暂无记录" },
});
function display(row, col) {
  const v = row[col.key];
  if (col.key === "stock_status")
    return v === "low" ? "库存偏低" : v === "normal" ? "库存充足" : "—";
  return col.money
    ? money(v)
    : typeof v === "boolean"
      ? v
        ? "已启用"
        : "已停用"
      : (v ?? "—");
}
</script>
<template>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th v-for="col in columns" :key="col.key">{{ col.label }}</th>
          <th v-if="$slots.actions">操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="(row, index) in rows"
          :key="row.id || row.order_number || index"
        >
          <td v-for="col in columns" :key="col.key">{{ display(row, col) }}</td>
          <td v-if="$slots.actions">
            <div class="row-actions"><slot name="actions" :row="row" /></div>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="columns.length + 1" class="empty">{{ empty }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
